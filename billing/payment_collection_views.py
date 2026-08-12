"""Collect a payment against a document that is not an invoice.

The reference ERP's "Make Payment" button, reproduced. One view serves every
supported document rather than five near-identical copies, because the only
thing that varies is which record the payment points at.

The reference gates the button two ways (docStateCheck + draftPayCheck) and both
are enforced here:

  * the document must be SUBMITTED -- a draft is not a commitment to pay
  * no payment may already be pending against it -- otherwise the same money
    gets collected twice while the first receipt is still unbanked

SUPPORTED is a whitelist, deliberately. The document type arrives in the URL,
and resolving an arbitrary caller-supplied string to a model would let anyone
point this view at any table in the database.
"""
from decimal import Decimal

from django import forms
from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.audit import log_action
from accounts.permissions import require_module_action

from .models import Payment

# doctype -> the URL name of that document's detail page, for the return trip.
#
# service.InspayCreation carries the mixin and would work at the model level,
# but it is deliberately absent here: it has no views and no URLs anywhere in
# the application, so there is no detail page to collect against or return to.
# Linking it would mean inventing a screen for a document nobody can reach.
# Recorded in DEVIATIONS.md rather than papered over.
SUPPORTED = {
    'sales.VehicleDelivery':             'sales:delivery_detail',
    'sales.ExchangeDealerPayment':       'sales:exchange_dealer_payment_detail',
    'rto.RegpayCreation':                'rto:regpay_creation_detail',
    'rto.NumberReceiptEntryCreation':    'rto:number_receipt_entry_detail',
    # Added once their balance became derived rather than typed -- until then
    # the outstanding figure a collection screen showed would have been whatever
    # an operator last entered.
    'used_vehicles.UsedVehicleDelivery': 'used_vehicles:delivery_detail',
    'used_vehicles.UsedVehicleInvoice':  'used_vehicles:invoice_detail',
}


class CollectPaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ('amount', 'payment_method', 'pay_mode', 'bank_name',
                  'transaction_reference', 'payment_date')
        widgets = {'payment_date': forms.DateTimeInput(attrs={'type': 'datetime-local'})}

    def __init__(self, *args, outstanding=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._outstanding = outstanding
        self.fields['pay_mode'].required = True
        self.fields['bank_name'].required = False
        self.fields['transaction_reference'].required = False
        if outstanding is not None:
            self.fields['amount'].initial = outstanding
            self.fields['amount'].help_text = f'Outstanding on this document: {outstanding}'

    def clean_amount(self):
        amount = self.cleaned_data.get('amount') or Decimal('0')
        if amount <= 0:
            raise forms.ValidationError('Enter an amount greater than zero.')
        if self._outstanding is not None and amount > self._outstanding:
            # Refused rather than clamped: taking more than is owed is either a
            # typo or a decision the operator should make explicitly elsewhere.
            raise forms.ValidationError(
                f'That is more than the {self._outstanding} outstanding on this document.')
        return amount


def _resolve(doctype, pk):
    if doctype not in SUPPORTED:
        return None, None
    app_label, model_name = doctype.split('.')
    model = apps.get_model(app_label, model_name)
    return model, get_object_or_404(model, pk=pk)


@login_required
@require_module_action('finance', 'create')
def collect_payment(request, doctype, pk):
    model, document = _resolve(doctype, pk)
    if model is None:
        messages.error(request, 'Payments cannot be collected against that document type.')
        return redirect('accounts:dashboard')

    # Reference gate 1: the document must be submitted.
    if getattr(document, 'docstatus', None) != model.DocStatus.SUBMITTED:
        messages.error(
            request, 'Submit this document before collecting payment against it.')
        return redirect(SUPPORTED[doctype], pk=pk)

    # Reference gate 2: no payment already awaiting banking.
    already_pending = document.payments().filter(
        payment_status=Payment.PaymentStatus.PENDING).exists()
    if already_pending:
        messages.error(
            request,
            'A payment against this document is still pending. Complete or cancel '
            'it before collecting another.')
        return redirect(SUPPORTED[doctype], pk=pk)

    outstanding = document.recalculate_pending(save=False)
    doc_type, doc_name = document.payment_reference
    # The attachment is bound to the instance BEFORE validation runs. A
    # ModelForm calls the model's clean() during is_valid(), so setting these
    # afterwards would validate a payment attached to nothing.
    form = CollectPaymentForm(
        request.POST or None, outstanding=outstanding,
        instance=Payment(reference_doctype=doc_type, reference_docname=doc_name))

    if request.method == 'POST' and form.is_valid():
        # One transaction: the payment and the balance it changes must land
        # together, or a failure leaves money recorded against a stale figure.
        with transaction.atomic():
            payment = form.save(commit=False)
            payment.invoice = None
            payment.reference_doctype = doc_type
            payment.reference_docname = doc_name
            payment.payment_status = Payment.PaymentStatus.COMPLETED
            if not payment.payment_date:
                payment.payment_date = timezone.now()
            payment.save()          # posts the GL entry via Payment.save()
            document.recalculate_pending()
        log_action(request, 'Payment', 'create', payment.pk)
        messages.success(
            request,
            f'{payment.payment_number} collected. Outstanding is now '
            f'{document.recalculate_pending(save=False)}.')
        return redirect(SUPPORTED[doctype], pk=pk)

    return render(request, 'billing/collect_payment.html', {
        'form': form,
        'document': document,
        'doctype': doctype,
        'outstanding': outstanding,
        'received': document.amount_received,
        'total': document.collectable_total,
        'back_url_name': SUPPORTED[doctype],
        'title': f'Collect Payment — {document}',
    })
