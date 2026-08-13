from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.forms import UserCreationForm as BaseUserCreationForm
from django.forms.utils import pretty_name
from django.utils.text import capfirst

from django.forms import inlineformset_factory

from .models import (Branch, CompanySettings, DiscountPercentageMaster, FuelExpense,
                     FuelSlip, FuelSupplierPayment, FuelSupplierPaymentVoucherDetail,
                     FuelSupplierPaymentVoucherItem, FuelVoucherMaster,
                     LedgerCreationDateMaster, Role, User)


class AccessibleFormMixin:
    """
    Gives every field an accessible name via aria-label, derived from the field's
    own label (falling back to a prettified field name, same as Django's own
    BoundField.label logic) -- a backstop for templates that render a field with
    no associated <label for="..."> at all (e.g. formset table rows that rely
    only on a <th> column header).
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.setdefault('aria-label', field.label or capfirst(pretty_name(name)))


class CompanySettingsForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = CompanySettings
        fields = ('company_name', 'tagline', 'address_line1', 'address_line2',
                  'city', 'state', 'pincode', 'phone', 'email',
                  'gstin', 'pan_number', 'logo_url',
                  'gst_rate', 'cgst_rate', 'sgst_rate')


class DiscountPercentageMasterForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = DiscountPercentageMaster
        fields = ('labor_charge_discount', 'out_work_return_discount', 'spares_issue_alteration_discount')


class LedgerCreationDateMasterForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = LedgerCreationDateMaster
        fields = ('allowed_days',)


class BranchForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = Branch
        fields = ('branch_name', 'abbreviation', 'address', 'phone', 'gstin', 'is_active')
        widgets = {
            'address': forms.Textarea(attrs={'rows': 3}),
        }


class RoleForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = Role
        fields = ('role_name', 'description')
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
        }


class UserCreationForm(BaseUserCreationForm):
    role   = forms.ModelChoiceField(queryset=Role.objects.all(), required=False)
    branch = forms.ModelChoiceField(queryset=Branch.objects.filter(is_active=True), required=False)
    phone  = forms.CharField(max_length=15, required=False)
    status = forms.ChoiceField(choices=User.Status.choices, initial=User.Status.ACTIVE)

    class Meta(BaseUserCreationForm.Meta):
        model  = User
        fields = ('username', 'first_name', 'last_name', 'email',
                  'role', 'branch', 'phone', 'status',
                  'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Login requires an emailed OTP — every user must have an address.
        self.fields['email'].required = True


class UserUpdateForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = User
        fields = ('username', 'first_name', 'last_name', 'email',
                  'role', 'branch', 'phone', 'status', 'is_active')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['branch'].queryset = Branch.objects.filter(is_active=True)
        # Login requires an emailed OTP — every user must have an address.
        self.fields['email'].required = True


class ProfileUpdateForm(AccessibleFormMixin, forms.ModelForm):
    """
    Allows the current user to update their own basic info.
    Role and branch are intentionally excluded (admin-only).
    """
    class Meta:
        model  = User
        fields = ('first_name', 'last_name', 'email', 'phone')
        widgets = {
            'first_name': forms.TextInput(attrs={'placeholder': 'First name'}),
            'last_name':  forms.TextInput(attrs={'placeholder': 'Last name'}),
            'email':      forms.EmailInput(attrs={'placeholder': 'Email address'}),
            'phone':      forms.TextInput(attrs={'placeholder': 'Phone number'}),
        }


class FuelExpenseForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = FuelExpense
        fields = ('vehicle', 'amount', 'fuel_date', 'voucher_number', 'remarks')
        widgets = {
            'fuel_date': forms.DateInput(attrs={'type': 'date'}),
            'remarks':   forms.Textarea(attrs={'rows': 3}),
        }


class LoginForm(AuthenticationForm):
    pass


# ---------------------------------------------------------------------------
# Fuel Slip -> Fuel Voucher Master -> Fuel Supplier Payment
#
# The three models carried reference-parity gates and, for the payment, a
# general-ledger posting. None of them had a form, a view or a URL, so the
# whole chain was unreachable. See accounts/test_fuel_screens.py.
# ---------------------------------------------------------------------------

def _style(form):
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault('class', 'form-check-input')
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault('class', 'form-select')
        else:
            widget.attrs.setdefault('class', 'form-control')
        if isinstance(widget, forms.DateInput):
            widget.input_type = 'date'


class FuelSlipForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = FuelSlip
        fields = ['slip_date', 'fuel_type', 'purpose', 'order_form', 'chasis_no',
                  'slip_type', 'fuel_unit', 'bunk_name', 'litre', 'amount']
        widgets = {'slip_date': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class FuelVoucherMasterForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = FuelVoucherMaster
        fields = ['ss_voucher_no', 'bunk_name', 'credit_voucher', 'purpose',
                  'litre', 'bunk_receipt_number', 'amount', 'fuel_type']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        # Only a submitted slip represents fuel actually taken on credit.
        self.fields['credit_voucher'].queryset = FuelSlip.objects.exclude(
            docstatus=FuelSlip.DocStatus.CANCELLED)


class RemapUnknownFieldErrorsMixin:
    """Route a model error keyed to a non-form field into the non-field bucket.

    Django's `add_error` raises `ValueError: has no field named 'x'` -- a 500,
    not a validation message -- when `Model.clean()` reports an error against a
    field the form does not declare. That is how a supported record started
    returning 500 earlier in this project.

    The remap lives here rather than on the model because the model's error keys
    are the documented contract and accounts/test_fuel_gates.py pins them.
    """

    def _post_clean(self):
        from django.core.exceptions import NON_FIELD_ERRORS, ValidationError

        model_clean = self.instance.clean

        def clean_with_known_keys():
            try:
                model_clean()
            except ValidationError as exc:
                if not hasattr(exc, 'error_dict'):
                    raise
                remapped = {}
                for field, messages in exc.error_dict.items():
                    key = field if field in self.fields else NON_FIELD_ERRORS
                    remapped.setdefault(key, []).extend(messages)
                raise ValidationError(remapped)

        self.instance.clean = clean_with_known_keys
        try:
            super()._post_clean()
        finally:
            del self.instance.clean


class FuelSupplierPaymentForm(RemapUnknownFieldErrorsMixin, AccessibleFormMixin,
                              forms.ModelForm):
    class Meta:
        model = FuelSupplierPayment
        fields = ['payment_date', 'supplier', 'payment_type', 'pay_mode',
                  'from_account', 'to_account', 'bank_name', 'bank_ref_no',
                  'bank_ref_date', 'total_amount']
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
            'bank_ref_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class FuelSupplierPaymentVoucherDetailForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = FuelSupplierPaymentVoucherDetail
        fields = ['voucher', 'purpose', 'bunk_name', 'fuel_type', 'litre']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class FuelSupplierPaymentVoucherItemForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model = FuelSupplierPaymentVoucherItem
        fields = ['item_date', 'voucher', 'amount']
        widgets = {'item_date': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


FuelVoucherDetailFormSet = inlineformset_factory(
    FuelSupplierPayment, FuelSupplierPaymentVoucherDetail,
    form=FuelSupplierPaymentVoucherDetailForm, extra=1, can_delete=True,
)

FuelVoucherItemFormSet = inlineformset_factory(
    FuelSupplierPayment, FuelSupplierPaymentVoucherItem,
    form=FuelSupplierPaymentVoucherItemForm, extra=1, can_delete=True,
)
