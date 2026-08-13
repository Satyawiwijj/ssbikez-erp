from django import forms
from accounts.forms import AccessibleFormMixin
from django.forms import inlineformset_factory

from .models import FinanceLoan, InsurancePolicy, Invoice, InvoiceItem, Payment


class InvoiceForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = Invoice
        fields = (
            'sales_order', 'invoice_number', 'subtotal',
            'gst_amount', 'gst_category', 'discount_amount', 'final_amount', 'invoice_date',
            'payment_type', 'payment_due_date',
            'md_approval_requested', 'md_approved',
            'total_quantity', 'finance_amount', 'actual_refund_amount', 'customer_refund_amount',
            'delivery_discount', 'sales_order_discount_amount', 'refund_from_account',
            'exchange_vehicle_amount', 'number_plate_amount', 'advance_amount',
            'balance_payment', 'status',
        )
        widgets = {
            'invoice_date':     forms.DateInput(attrs={'type': 'date'}),
            'payment_due_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # gst_amount and final_amount are always derived in clean() below —
        # don't force the user to pre-fill them before we've had a chance to compute them.
        self.fields['gst_amount'].required = False
        self.fields['final_amount'].required = False

    def clean(self):
        from decimal import Decimal
        cleaned = super().clean()
        subtotal        = cleaned.get('subtotal') or Decimal('0')
        gst_amount      = cleaned.get('gst_amount') or Decimal('0')
        discount_amount = cleaned.get('discount_amount') or Decimal('0')
        sales_order     = cleaned.get('sales_order')

        if subtotal < Decimal('0'):
            self.add_error('subtotal', 'Subtotal cannot be negative.')

        # Auto-calculate GST at 18% if not supplied
        if gst_amount == Decimal('0') and subtotal > Decimal('0'):
            try:
                from accounts.models import CompanySettings
                rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
            except Exception:
                rate = Decimal('18')
            gst_amount = (subtotal * rate / Decimal('100')).quantize(Decimal('0.01'))
            cleaned['gst_amount'] = gst_amount

        # Always derive final_amount from components
        expected_final = subtotal + gst_amount - discount_amount
        if expected_final < Decimal('0'):
            self.add_error('discount_amount', 'Discount cannot exceed subtotal + GST.')
        else:
            cleaned['final_amount'] = expected_final

        if sales_order is not None:
            # Sanity-check the invoice against its Sales Order: subtotal should
            # be in the same ballpark as the order total (subtotal is
            # pre-tax, order total_amount is on-road/incl. extras, so this is
            # a generous tolerance, not an exact match) — catches the "wildly
            # different amount" case, not legitimate GST/discount variance.
            order_total = sales_order.total_amount or Decimal('0')
            if order_total > 0 and subtotal > 0:
                variance = abs(subtotal - order_total) / order_total
                if variance > Decimal('0.5'):
                    self.add_error(
                        'subtotal',
                        f'Subtotal (₹{subtotal}) looks very different from the linked '
                        f'Sales Order total (₹{order_total}). Please verify the amount.'
                    )

            # One active (non-cancelled) invoice per order at a time — a
            # legitimate re-invoice after cancel+amend is still possible
            # since current_invoice/this query only counts non-cancelled ones.
            existing_active = sales_order.invoices.exclude(
                docstatus=Invoice.DocStatus.CANCELLED
            )
            if self.instance and self.instance.pk:
                existing_active = existing_active.exclude(pk=self.instance.pk)
            if existing_active.exists():
                self.add_error(
                    'sales_order',
                    f'{sales_order.order_number or sales_order.pk} already has an active '
                    'invoice. Cancel it before creating a new one.'
                )

        return cleaned


class PaymentForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = Payment
        # pay_mode is mandatory (Payment.clean, mirroring the reference's
        # Customer Payment.before_save) -- it has to be on the form or the
        # gate is unsatisfiable.
        fields = ('invoice', 'payment_method', 'pay_mode', 'transaction_reference',
                  'amount', 'payment_status', 'payment_date')
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        self._invoice = kwargs.pop('invoice', None)
        super().__init__(*args, **kwargs)
        if self._invoice:
            self.fields['invoice'].initial = self._invoice
        # <input type="date"> submits "YYYY-MM-DD"; ensure DateTimeField accepts
        # it regardless of USE_L10N locale format settings.
        self.fields['payment_date'].input_formats = [
            '%Y-%m-%d', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S',
        ]

    def clean_amount(self):
        from decimal import Decimal
        amount = self.cleaned_data.get('amount')
        if amount is None:
            raise forms.ValidationError('Payment amount is required.')
        if amount <= Decimal('0'):
            raise forms.ValidationError('Payment amount must be greater than zero.')
        return amount

    def clean_payment_date(self):
        from django.utils import timezone
        import datetime
        date = self.cleaned_data.get('payment_date')
        if date:
            now = timezone.now()
            cmp = date.date() if isinstance(date, datetime.datetime) else date
            # Use local timezone date (not UTC) so IST users don't get a false
            # "in the future" error when the UTC date is still the previous day.
            local_today = timezone.localtime(now).date()
            if cmp > local_today:
                raise forms.ValidationError('Payment date cannot be in the future.')
        return date

    def clean(self):
        from decimal import Decimal
        from django.db.models import Sum
        cleaned_data = super().clean()
        amount  = cleaned_data.get('amount')
        invoice = cleaned_data.get('invoice')
        if amount is not None and invoice is not None:
            existing_paid = invoice.payments.exclude(
                payment_status=Payment.PaymentStatus.FAILED,
            )
            if self.instance and self.instance.pk:
                existing_paid = existing_paid.exclude(pk=self.instance.pk)
            existing_paid = existing_paid.aggregate(
                total=Sum('amount')
            )['total'] or Decimal('0')
            outstanding = invoice.final_amount - existing_paid
            if amount > outstanding:
                self.add_error('amount',
                               f'Payment amount (₹{amount}) exceeds the outstanding balance '
                               f'(₹{outstanding}) on this invoice.')
        return cleaned_data


class InsurancePolicyForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = InsurancePolicy
        fields = ('sales_order', 'provider_name', 'policy_number',
                  'premium_amount', 'start_date', 'end_date')
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date':   forms.DateInput(attrs={'type': 'date'}),
        }


class FinanceLoanForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = FinanceLoan
        fields = ('sales_order', 'bank_name', 'sanctioned_date', 'loan_amount',
                  'interest_rate', 'tenure_months', 'emi_amount',
                  'first_emi_date', 'loan_status',
                  # GAP 29 - HP workflow
                  'hp_status', 'hp_bank_name', 'hp_submission_date',
                  'hp_endorsement_date', 'hp_release_date')
        widgets = {
            'sanctioned_date':     forms.DateInput(attrs={'type': 'date'}),
            'first_emi_date':      forms.DateInput(attrs={'type': 'date'}),
            'hp_submission_date':  forms.DateInput(attrs={'type': 'date'}),
            'hp_endorsement_date': forms.DateInput(attrs={'type': 'date'}),
            'hp_release_date':     forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['bank_name'].help_text      = 'Name of the financing bank or NBFC.'
        self.fields['loan_amount'].help_text    = 'Sanctioned loan principal amount in ₹.'
        self.fields['interest_rate'].help_text  = 'Annual interest rate (5% – 25%).'
        self.fields['tenure_months'].help_text  = 'Loan duration in months (6 – 84).'
        self.fields['emi_amount'].help_text     = 'Monthly EMI amount. Use the calculator below to auto-fill.'
        self.fields['sanctioned_date'].help_text = 'Date the loan was sanctioned by the bank.'
        self.fields['first_emi_date'].help_text  = 'Date the first EMI payment is due.'

    def clean_loan_amount(self):
        from decimal import Decimal
        amount = self.cleaned_data.get('loan_amount')
        if amount is None:
            raise forms.ValidationError('Loan amount is required.')
        if amount <= Decimal('0'):
            raise forms.ValidationError('Loan amount must be greater than zero.')
        return amount

    def clean_interest_rate(self):
        from decimal import Decimal
        rate = self.cleaned_data.get('interest_rate')
        if rate is not None:
            if rate < Decimal('5') or rate > Decimal('25'):
                raise forms.ValidationError('Interest rate must be between 5% and 25%.')
        return rate

    def clean_tenure_months(self):
        tenure = self.cleaned_data.get('tenure_months')
        if tenure is not None:
            if tenure < 6 or tenure > 84:
                raise forms.ValidationError('Tenure must be between 6 and 84 months.')
        return tenure

    def clean_emi_amount(self):
        from decimal import Decimal
        emi = self.cleaned_data.get('emi_amount')
        if emi is not None and emi <= Decimal('0'):
            raise forms.ValidationError('EMI amount must be greater than zero.')
        return emi

    def clean(self):
        from decimal import Decimal
        cleaned_data  = super().clean()
        loan_amount   = cleaned_data.get('loan_amount')
        sales_order   = cleaned_data.get('sales_order')
        tenure_months = cleaned_data.get('tenure_months')
        emi_amount    = cleaned_data.get('emi_amount')

        # Loan cannot exceed order total
        if loan_amount and sales_order:
            try:
                order_total = sales_order.total_amount
                if order_total and loan_amount > order_total:
                    self.add_error('loan_amount',
                                   f'Loan amount (₹{loan_amount}) cannot exceed the '
                                   f'order total (₹{order_total}).')
            except Exception:
                pass

        # EMI sanity check (non-blocking warning if suspiciously low)
        if loan_amount and tenure_months and emi_amount and tenure_months > 0:
            expected_emi = loan_amount / Decimal(str(tenure_months))
            if emi_amount < expected_emi * Decimal('0.60'):
                self.add_error(
                    'emi_amount',
                    f'EMI seems very low. Expected roughly ₹{expected_emi:.0f}/month '
                    f'for a ₹{loan_amount} loan over {tenure_months} months.'
                )
        return cleaned_data


# ===========================================================================
# GAP 18, 25 forms
# ===========================================================================

from .models import JournalEntry, JournalEntryLine, RefundAdvance


class RefundAdvanceForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = RefundAdvance
        fields = ('customer', 'transaction_type', 'amount', 'reference_invoice',
                  'reason', 'payment_method', 'status')
        widgets = {'reason': forms.Textarea(attrs={'rows': 3})}


class JournalEntryForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = JournalEntry
        fields = ('entry_date', 'description', 'approve', 'is_vehicle_purchase', 'company_gstin',
                  'reference_doctype', 'reference_docname', 'reference_number',
                  'reference_date', 'number_plate_amount', 'multi_currency', 'reference')
        widgets = {
            'approve':             forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'entry_date':          forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'description':         forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
            'is_vehicle_purchase': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'company_gstin':       forms.TextInput(attrs={'class': 'form-control'}),
            'reference_doctype':   forms.TextInput(attrs={'class': 'form-control'}),
            'reference_docname':   forms.TextInput(attrs={'class': 'form-control'}),
            'reference_number':    forms.TextInput(attrs={'class': 'form-control'}),
            'reference_date':      forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'number_plate_amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'multi_currency':      forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'reference':           forms.TextInput(attrs={'class': 'form-control'}),
        }

    def clean_entry_date(self):
        from datetime import date, timedelta
        from accounts.models import CompanySettings
        entry_date = self.cleaned_data['entry_date']
        window_days = CompanySettings.get_instance().gl_backdating_days
        earliest_allowed = date.today() - timedelta(days=window_days)
        if entry_date < earliest_allowed:
            raise forms.ValidationError(
                f'Entry date cannot be more than {window_days} days in the past.'
            )
        return entry_date


class JournalEntryLineForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = JournalEntryLine
        fields = ('account', 'party_type', 'party', 'debit', 'credit')
        widgets = {
            'account':    forms.Select(attrs={'class': 'form-select'}),
            'party_type': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Customer, Supplier'}),
            'party':      forms.TextInput(attrs={'class': 'form-control'}),
            'debit':      forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'credit':     forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from masters.models import Account
        self.fields['account'].queryset = Account.objects.filter(is_active=True)


JournalEntryLineFormSet = inlineformset_factory(
    JournalEntry, JournalEntryLine,
    form=JournalEntryLineForm, extra=2, can_delete=True,
)


class InvoiceItemLineForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = InvoiceItem
        fields = ('item_code', 'rate', 'discount')
        widgets = {
            'item_code': forms.TextInput(attrs={'class': 'form-control'}),
            'rate':      forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'discount':  forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }

    def clean_rate(self):
        from decimal import Decimal
        rate = self.cleaned_data.get('rate')
        return rate if rate is not None else Decimal('0')

    def clean_discount(self):
        from decimal import Decimal
        discount = self.cleaned_data.get('discount')
        return discount if discount is not None else Decimal('0')


InvoiceItemFormSet = inlineformset_factory(
    Invoice, InvoiceItem,
    form=InvoiceItemLineForm, extra=1, can_delete=True,
)


# ===========================================================================
# Supplier Payment / Accounts Payable (DEVIATIONS.md 2026-07-29)
# ===========================================================================

from .models import SupplierPayment, SupplierPaymentAllocation


class SupplierPaymentForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = SupplierPayment
        # payment_type is mandatory (SupplierPayment.clean, mirroring the
        # reference's Supplier Payment.before_save).
        fields = ('supplier', 'payment_date', 'account', 'payment_type', 'amount', 'remarks')
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'remarks':      forms.Textarea(attrs={'rows': 2, 'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from masters.models import Account
        self.fields['account'].queryset = Account.objects.filter(is_active=True)


class SupplierPaymentAllocationForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = SupplierPaymentAllocation
        fields = ('purchase_invoice', 'allocated_amount')


SupplierPaymentAllocationFormSet = inlineformset_factory(
    SupplierPayment, SupplierPaymentAllocation,
    form=SupplierPaymentAllocationForm, extra=1, can_delete=True,
)


# ===========================================================================
# Payment multi-invoice allocation (DEVIATIONS.md 2026-07-29)
# ===========================================================================

from .models import PaymentAllocation


class PaymentAllocationForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = PaymentAllocation
        fields = ('invoice', 'allocated_amount')


# ---------------------------------------------------------------------------
# Sales Invoice Return (credit note) and Sales Finance Entry
#
# Both models carried complete business logic and neither had a way in. See
# billing/test_sales_invoice_return.py and billing/test_sales_finance_screens.py.
# ---------------------------------------------------------------------------

from accounts.forms import RemapUnknownFieldErrorsMixin  # noqa: E402

from .models import (SalesFinanceEntry, SalesFinanceEntryItem,  # noqa: E402
                     SalesInvoiceReturn, SalesInvoiceReturnItem)


def _bootstrap(form):
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault('class', 'form-check-input')
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault('class', 'form-select')
        else:
            widget.attrs.setdefault('class', 'form-control')


class SalesInvoiceReturnForm(RemapUnknownFieldErrorsMixin, AccessibleFormMixin,
                             forms.ModelForm):
    class Meta:
        model = SalesInvoiceReturn
        fields = ['invoice', 'return_date', 'reason']
        widgets = {
            'return_date': forms.DateInput(attrs={'type': 'date'}),
            'reason': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _bootstrap(self)
        # Only a submitted invoice has recognised revenue to credit back. The
        # model enforces this too; narrowing the queryset means the operator is
        # never offered a choice that will be refused.
        self.fields['invoice'].queryset = Invoice.objects.filter(
            docstatus=Invoice.DocStatus.SUBMITTED).order_by('-invoice_date')


class SalesInvoiceReturnItemForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = SalesInvoiceReturnItem
        fields = ['invoice_item', 'item_code', 'quantity', 'rate']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _bootstrap(self)


# min_num/validate_min so the SCREEN refuses a return with no lines, rather than
# accepting a draft that submit() will later reject. A credit note crediting
# nothing is never what anyone meant, and finding that out at submit time means
# the operator has already filled in a header for nothing.
# extra=0 because min_num already supplies the first row.
SalesInvoiceReturnItemFormSet = inlineformset_factory(
    SalesInvoiceReturn, SalesInvoiceReturnItem,
    form=SalesInvoiceReturnItemForm, extra=0, min_num=1, validate_min=True,
    can_delete=True,
)


class SalesFinanceEntryForm(RemapUnknownFieldErrorsMixin, AccessibleFormMixin,
                            forms.ModelForm):
    class Meta:
        model = SalesFinanceEntry
        fields = ['entry_date', 'finance', 'bank_name', 'payment_type',
                  'reference_no', 'reference_date', 'payment_status']
        widgets = {
            'entry_date': forms.DateInput(attrs={'type': 'date'}),
            'reference_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _bootstrap(self)


class SalesFinanceEntryItemForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = SalesFinanceEntryItem
        fields = ['finance_loan', 'order_form', 'customer', 'finance_name',
                  'amount', 'actual_amount', 'disbursement_amount', 'dc_amount']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _bootstrap(self)


SalesFinanceEntryItemFormSet = inlineformset_factory(
    SalesFinanceEntry, SalesFinanceEntryItem,
    form=SalesFinanceEntryItemForm, extra=1, can_delete=True,
)
