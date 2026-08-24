"""GAP 14-31 billing views."""
from datetime import datetime, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import require_module_action

from .forms import (JournalEntryForm, JournalEntryLineFormSet, RefundAdvanceForm,
                    SupplierPaymentForm, SupplierPaymentAllocationFormSet)
from .models import Invoice, JournalEntry, JournalEntryLine, Payment, RefundAdvance, SupplierPayment


# --- GAP 16: Payment Reconciliation ----------------------------------------

@login_required
@require_module_action('finance', 'view')
def payment_reconciliation(request):
    today = timezone.now().date()
    start_str = request.GET.get('start') or (today - timedelta(days=7)).isoformat()
    end_str = request.GET.get('end') or today.isoformat()
    try:
        start = datetime.strptime(start_str, '%Y-%m-%d').date()
        end = datetime.strptime(end_str, '%Y-%m-%d').date()
    except ValueError:
        start, end = today - timedelta(days=7), today

    payments = Payment.objects.select_related(
        'invoice__sales_order__customer'
    ).filter(payment_date__date__gte=start, payment_date__date__lte=end)

    method_totals = {}
    for m, label in Payment.Method.choices:
        qs = payments.filter(payment_method=m)
        method_totals[m] = {
            'label': label,
            'total': qs.aggregate(t=Sum('amount'))['t'] or Decimal('0'),
            'count': qs.count(),
        }
    grand_total = payments.aggregate(t=Sum('amount'))['t'] or Decimal('0')
    unreconciled = payments.filter(payment_status=Payment.PaymentStatus.PENDING)

    if request.method == 'POST' and request.POST.get('reconcile'):
        ids = request.POST.getlist('payment_ids')
        # Only reconcile payments that are actually pending AND within the
        # date range/queryset shown on this page — never trust posted ids alone.
        # Saved one-by-one (not a bulk QuerySet.update()) so each Payment's
        # save() hook fires and auto-posts its GL JournalEntry — a bulk
        # .update() bypasses save() entirely and previously left reconciled
        # payments with no General Ledger entry (see billing/tests.py
        # PaymentReconciliationPostsJournalEntryTests).
        n = 0
        for payment in unreconciled.filter(pk__in=ids):
            payment.payment_status = Payment.PaymentStatus.COMPLETED
            payment.save()
            n += 1
        messages.success(request, f'{n} payment(s) marked as completed.')
        return redirect(request.path + f'?start={start_str}&end={end_str}')

    return render(request, 'billing/payment_reconciliation.html', {
        'start': start, 'end': end,
        'payments': payments,
        'method_totals': method_totals,
        'grand_total': grand_total,
        'unreconciled': unreconciled,
    })


# --- GAP 17: Invoice Search ------------------------------------------------

@login_required
@require_module_action('finance', 'view')
def invoice_search(request):
    invoices = Invoice.objects.select_related('sales_order__customer').all()
    q = request.GET.get('q', '').strip()
    start = request.GET.get('start', '').strip()
    end = request.GET.get('end', '').strip()
    amount_min = request.GET.get('amount_min', '').strip()
    amount_max = request.GET.get('amount_max', '').strip()

    if q:
        invoices = invoices.filter(
            Q(invoice_number__icontains=q) |
            Q(sales_order__customer__full_name__icontains=q)
        )
    if start:
        try:
            invoices = invoices.filter(invoice_date__gte=datetime.strptime(start, '%Y-%m-%d').date())
        except ValueError:
            pass
    if end:
        try:
            invoices = invoices.filter(invoice_date__lte=datetime.strptime(end, '%Y-%m-%d').date())
        except ValueError:
            pass
    if amount_min:
        try:
            invoices = invoices.filter(final_amount__gte=Decimal(amount_min))
        except Exception:
            pass
    if amount_max:
        try:
            invoices = invoices.filter(final_amount__lte=Decimal(amount_max))
        except Exception:
            pass

    invoices = invoices[:200]
    return render(request, 'billing/invoice_search.html', {
        'invoices': invoices, 'q': q, 'start': start, 'end': end,
        'amount_min': amount_min, 'amount_max': amount_max,
    })


# --- GAP 18: Refunds & Advances --------------------------------------------

@login_required
@require_module_action('finance', 'view')
def refund_advance_list(request):
    items = RefundAdvance.objects.select_related('customer').all()[:300]
    return render(request, 'billing/refund_advance_list.html', {'items': items})


@login_required
@require_module_action('finance', 'create')
def refund_advance_create(request):
    form = RefundAdvanceForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.processed_by = request.user
        obj.save()
        messages.success(request, 'Refund/Advance recorded.')
        return redirect('billing:refund_advance_list')
    # The template prints {{ title }} as the page heading; without it the page
    # rendered with a blank heading.
    return render(request, 'billing/refund_advance_form.html',
                  {'form': form, 'title': 'New Refund / Advance'})


@login_required
@require_module_action('finance', 'view')
def refund_advance_detail(request, pk):
    obj = get_object_or_404(RefundAdvance.objects.select_related('customer'), pk=pk)
    return render(request, 'billing/refund_advance_detail.html', {'obj': obj})


# --- GAP 25: Journal & General Ledger --------------------------------------

@login_required
@require_module_action('finance', 'view')
def journal_entry_list(request):
    entries = JournalEntry.objects.prefetch_related('lines')
    start = request.GET.get('start', '').strip()
    end = request.GET.get('end', '').strip()
    if start:
        try:
            entries = entries.filter(entry_date__gte=datetime.strptime(start, '%Y-%m-%d').date())
        except ValueError:
            pass
    if end:
        try:
            entries = entries.filter(entry_date__lte=datetime.strptime(end, '%Y-%m-%d').date())
        except ValueError:
            pass
    entries = entries[:300]
    return render(request, 'billing/journal_entry_list.html',
                  {'entries': entries, 'start': start, 'end': end})


@login_required
@require_module_action('finance', 'view')
def journal_entry_detail(request, pk):
    entry = get_object_or_404(JournalEntry.objects.prefetch_related('lines'), pk=pk)
    return render(request, 'billing/journal_entry_detail.html', {'entry': entry})


@login_required
@require_module_action('finance', 'create')
def journal_entry_create(request):
    from django.db import transaction
    form = JournalEntryForm(request.POST or None)
    formset = JournalEntryLineFormSet(request.POST or None, prefix='lines')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        total_debit  = sum((f.cleaned_data.get('debit') or Decimal('0'))
                            for f in formset.forms if not f.cleaned_data.get('DELETE'))
        total_credit = sum((f.cleaned_data.get('credit') or Decimal('0'))
                            for f in formset.forms if not f.cleaned_data.get('DELETE'))
        if total_debit != total_credit:
            messages.error(
                request,
                f'Journal entry is not balanced — total debit (₹{total_debit}) '
                f'must equal total credit (₹{total_credit}).'
            )
        elif total_debit == 0:
            messages.error(request, 'Add at least one debit and one credit line.')
        else:
            with transaction.atomic():
                obj = form.save(commit=False)
                obj.created_by = request.user
                obj.save()
                formset.instance = obj
                formset.save()
            messages.success(request, 'Journal entry created as Draft. Check Approve, then Submit to post it to the ledger.')
            return redirect('billing:journal_entry_detail', pk=obj.pk)
    return render(request, 'billing/journal_entry_form.html', {'form': form, 'formset': formset})


@login_required
@require_POST
@require_module_action('finance', 'edit')
def journal_entry_submit(request, pk):
    entry = get_object_or_404(JournalEntry, pk=pk)
    try:
        entry.submit(request.user)
        messages.success(request, f'JE-{entry.pk} submitted and posted to the ledger.')
    except ValueError as e:
        messages.error(request, str(e))
    return redirect('billing:journal_entry_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def journal_entry_cancel(request, pk):
    entry = get_object_or_404(JournalEntry, pk=pk)
    try:
        entry.cancel(request.user)
        messages.success(request, f'JE-{entry.pk} cancelled.')
    except ValueError as e:
        messages.error(request, str(e))
    return redirect('billing:journal_entry_detail', pk=pk)


@login_required
@require_module_action('finance', 'view')
def general_ledger(request):
    # Only Submitted entries affect the ledger -- an unapproved Draft
    # manual voucher (DEVIATIONS.md approval gate) must not distort
    # reported balances just because it exists in the database.
    lines = JournalEntryLine.objects.filter(
        entry__docstatus=JournalEntry.DocStatus.SUBMITTED
    ).select_related(
        'entry', 'account', 'entry__customer', 'entry__supplier'
    ).order_by('account__name', 'entry__entry_date')

    from_date = request.GET.get('from_date')
    to_date = request.GET.get('to_date')
    account_filter = request.GET.get('account', '').strip()
    # Corrections report: "add the required filters to the General Ledger
    # report". Date and account were already here; a ledger is normally read
    # per party, per voucher type, or to chase one voucher number, so those
    # three are what was missing.
    party_type = request.GET.get('party_type', '').strip()
    party = request.GET.get('party', '').strip()
    voucher_type = request.GET.get('voucher_type', '').strip()
    voucher_no = request.GET.get('voucher_no', '').strip()

    if from_date:
        lines = lines.filter(entry__entry_date__gte=from_date)
    if to_date:
        lines = lines.filter(entry__entry_date__lte=to_date)
    if account_filter:
        lines = lines.filter(account_id=account_filter)
    if party_type == 'customer' and party:
        lines = lines.filter(entry__customer_id=party)
    elif party_type == 'supplier' and party:
        lines = lines.filter(entry__supplier_id=party)
    if voucher_type:
        lines = lines.filter(entry__voucher_type_id=voucher_type)
    if voucher_no:
        # Matches whichever identifier the user has to hand: the voucher's own
        # reference, the bank/cheque reference, or the source document number.
        lines = lines.filter(
            Q(entry__reference__icontains=voucher_no)
            | Q(entry__reference_number__icontains=voucher_no)
            | Q(entry__reference_docname__icontains=voucher_no)
        )

    accounts = {}
    for line in lines:
        a = accounts.setdefault(line.account_id, {
            'name': line.account.name, 'debit': Decimal('0'),
            'credit': Decimal('0'), 'entries': [],
        })
        a['debit']  += line.debit
        a['credit'] += line.credit
        a['entries'].append(line)
    for a in accounts.values():
        a['balance'] = a['debit'] - a['credit']
    accounts_list = sorted(accounts.values(), key=lambda x: x['name'])

    from masters.models import Account, Supplier, VoucherTypeMaster
    from customers.models import Customer
    all_accounts = list(Account.objects.filter(is_active=True).order_by('name'))

    # Only the party list the user is actually filtering by is loaded -- a
    # dealership has far more customers than suppliers, and sending both lists
    # into every ledger page load would be the slowest query on the report.
    parties = []
    if party_type == 'customer':
        parties = list(Customer.objects.order_by('full_name')[:500])
    elif party_type == 'supplier':
        parties = list(Supplier.objects.order_by('supplier_name')[:500])

    return render(request, 'billing/general_ledger.html', {
        'accounts': accounts_list,
        'all_accounts': all_accounts,
        'from_date': from_date or '',
        'to_date': to_date or '',
        'selected_account': account_filter,
        'voucher_types': list(VoucherTypeMaster.objects.order_by('type_name')),
        'party_type': party_type,
        'parties': parties,
        'selected_party': party,
        'selected_voucher_type': voucher_type,
        'voucher_no': voucher_no,
    })


# ---------------------------------------------------------------------------
# Supplier Payment / Accounts Payable
# ---------------------------------------------------------------------------

@login_required
@require_module_action('finance', 'view')
def supplier_payment_list(request):
    payments = SupplierPayment.objects.select_related('supplier', 'account').order_by('-payment_date')[:300]
    return render(request, 'billing/supplier_payment_list.html', {'payments': payments})


@login_required
@require_module_action('finance', 'view')
def supplier_payment_detail(request, pk):
    payment = get_object_or_404(
        SupplierPayment.objects.select_related('supplier', 'account').prefetch_related('allocations__purchase_invoice'),
        pk=pk,
    )
    return render(request, 'billing/supplier_payment_detail.html', {'payment': payment})


@login_required
@require_module_action('finance', 'create')
def supplier_payment_create(request):
    form = SupplierPaymentForm(request.POST or None)
    formset = SupplierPaymentAllocationFormSet(request.POST or None, prefix='allocations')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        from django.db import transaction
        with transaction.atomic():
            obj = form.save(commit=False)
            obj.created_by = request.user
            obj.save()
            formset.instance = obj
            formset.save()
        messages.success(request, f'{obj.payment_number} created as Draft.')
        return redirect('billing:supplier_payment_detail', pk=obj.pk)
    return render(request, 'billing/supplier_payment_form.html', {
        'form': form, 'formset': formset, 'title': 'New Supplier Payment',
    })


@login_required
@require_POST
@require_module_action('finance', 'edit')
def supplier_payment_submit(request, pk):
    payment = get_object_or_404(SupplierPayment, pk=pk)
    try:
        payment.submit(request.user)
        messages.success(request, f'{payment.payment_number} submitted and posted to the ledger.')
    except ValueError as e:
        messages.error(request, str(e))
    return redirect('billing:supplier_payment_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def supplier_payment_cancel(request, pk):
    payment = get_object_or_404(SupplierPayment, pk=pk)
    try:
        payment.cancel(request.user)
        messages.success(request, f'{payment.payment_number} cancelled.')
    except ValueError as e:
        messages.error(request, str(e))
    return redirect('billing:supplier_payment_detail', pk=pk)
