from django import forms
from accounts.forms import AccessibleFormMixin
from django.forms import inlineformset_factory

from .models import (AMCPackage, AMCType, ProtectionPlusPackage, RSAPackage, RSAType,
                     RSACreation, VASSupplierInvoice, VASSupplierInvoiceItem, WarrantyType)


class RSAStockAddForm(forms.Form):
    """Reference: 'Add RSA Stock' -- a manual purchase-quantity intake screen.
    vas.VASStockMovement already models the underlying data (deliberate-
    difference note, vas/models.py:350-352), but no manual UI existed to
    create one outside the VAS Supplier Invoice flow -- this closes that gap
    for RSA specifically (reference has a parallel Add AMC/Warranty Stock
    pair, out of scope here)."""
    rsa_type = forms.ModelChoiceField(queryset=RSAType.objects.filter(is_active=True), label='Purchase Type')
    supplier = forms.ModelChoiceField(queryset=None, label='Supplier')
    purchase_quantity = forms.IntegerField(min_value=1)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from masters.models import Supplier
        self.fields['supplier'].queryset = Supplier.objects.filter(is_active=True)

_DATE_WIDGET = forms.DateInput(attrs={'type': 'date'})


# ---------------------------------------------------------------------------
# Type masters
# ---------------------------------------------------------------------------

class AMCTypeForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = AMCType
        fields = ('code', 'name', 'amc_validity_days', 'amc_amount', 'hsn_code',
                  'ss_bikes', 'yamaha', 'deactivate_amc', 'vehicle_type',
                  'no_of_service', 'water_wash_count_free', 'service_interval_days',
                  'grace_days', 'is_active')


class RSATypeForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = RSAType
        fields = ('code', 'name', 'rsa_amount', 'hsn_code', 'is_active')


class WarrantyTypeForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = WarrantyType
        fields = ('code', 'name', 'hsn_code', 'is_active')


# ---------------------------------------------------------------------------
# Sale-side packages
# ---------------------------------------------------------------------------

class AMCPackageForm(AccessibleFormMixin, forms.ModelForm):
    start_date = forms.DateField(widget=_DATE_WIDGET, required=False)
    end_date   = forms.DateField(widget=_DATE_WIDGET, required=False)

    class Meta:
        model  = AMCPackage
        fields = ('customer_vehicle', 'amc_type', 'sales_order', 'invoice', 'branch',
                  'start_date', 'end_date', 'amount', 'gst_amount', 'without_gst_amount',
                  'vehicle_number', 'chasis_number', 'ss_bikes', 'yamaha', 'status')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ('sales_order', 'invoice', 'gst_amount', 'without_gst_amount'):
            self.fields[f].required = False
        # amc_type/amount have blank=True/null=True at the model level (so a stub package
        # could in principle be built up server-side without them yet), but the create form
        # must not let a user-submitted package through without them -- reproduced a blank
        # submission being silently accepted before this fix.
        for f in ('amc_type', 'amount'):
            self.fields[f].required = True

    def clean(self):
        cleaned = super().clean()
        sales_order = cleaned.get('sales_order')
        if sales_order:
            existing = AMCPackage.objects.filter(sales_order=sales_order).exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error('sales_order', 'This Sales Order already has an AMC package linked to it.')
        # DEVIATIONS.md: reference's own client script for "select exactly one
        # of ss_bikes/yamaha" is itself buggy (both elif branches test the
        # same condition) -- implements the obviously-intended rule instead
        # of the reference's broken one, since there's no working reference
        # behavior worth replicating here.
        ss_bikes = cleaned.get('ss_bikes')
        yamaha = cleaned.get('yamaha')
        if ss_bikes and yamaha:
            self.add_error('ss_bikes', 'Select only one of SS Bikes or Yamaha, not both.')
        elif not ss_bikes and not yamaha:
            self.add_error('ss_bikes', 'Select exactly one of SS Bikes or Yamaha.')
        return cleaned


class RSAPackageForm(AccessibleFormMixin, forms.ModelForm):
    start_date = forms.DateField(widget=_DATE_WIDGET, required=False)
    end_date   = forms.DateField(widget=_DATE_WIDGET, required=False)

    class Meta:
        model  = RSAPackage
        fields = ('customer_vehicle', 'rsa_type', 'sales_order', 'invoice', 'branch', 'rsa_portal_no',
                  'start_date', 'end_date', 'amount', 'gst_amount', 'without_gst_amount', 'status')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ('sales_order', 'invoice', 'gst_amount', 'without_gst_amount'):
            self.fields[f].required = False
        for f in ('rsa_type', 'amount'):
            self.fields[f].required = True

    def clean(self):
        cleaned = super().clean()
        sales_order = cleaned.get('sales_order')
        if sales_order:
            existing = RSAPackage.objects.filter(sales_order=sales_order).exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error('sales_order', 'This Sales Order already has an RSA package linked to it.')
        return cleaned


class ProtectionPlusPackageForm(AccessibleFormMixin, forms.ModelForm):
    start_date = forms.DateField(widget=_DATE_WIDGET, required=False)
    end_date   = forms.DateField(widget=_DATE_WIDGET, required=False)

    class Meta:
        model  = ProtectionPlusPackage
        fields = ('customer_vehicle', 'warranty_type', 'sales_order', 'invoice', 'branch',
                  'start_date', 'end_date', 'amount', 'gst_amount', 'without_gst_amount', 'status')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ('sales_order', 'invoice', 'gst_amount', 'without_gst_amount'):
            self.fields[f].required = False
        for f in ('warranty_type', 'amount'):
            self.fields[f].required = True

    def clean(self):
        cleaned = super().clean()
        sales_order = cleaned.get('sales_order')
        if sales_order:
            existing = ProtectionPlusPackage.objects.filter(sales_order=sales_order).exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error('sales_order', 'This Sales Order already has a Protection Plus package linked to it.')
        return cleaned


# ---------------------------------------------------------------------------
# RSA Creation
# ---------------------------------------------------------------------------

class RSACreationForm(AccessibleFormMixin, forms.ModelForm):
    expected_date = forms.DateField(widget=_DATE_WIDGET, required=False)

    class Meta:
        model  = RSACreation
        fields = ('rsa_type', 'rsa_amount', 'supplier', 'expected_date')


# ---------------------------------------------------------------------------
# VAS Supplier Invoice
# ---------------------------------------------------------------------------

class VASSupplierInvoiceForm(AccessibleFormMixin, forms.ModelForm):
    invoice_date  = forms.DateField(widget=_DATE_WIDGET)
    expected_date = forms.DateField(widget=_DATE_WIDGET, required=False)

    class Meta:
        model  = VASSupplierInvoice
        fields = ('supplier', 'invoice_date', 'branch', 'payment_type', 'pay_mode',
                  'payment_status', 'expected_date', 'cash_account',
                  'total_amount', 'pending_amount')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ('total_amount', 'pending_amount'):
            self.fields[f].required = False


class VASSupplierInvoiceItemForm(AccessibleFormMixin, forms.ModelForm):
    class Meta:
        model  = VASSupplierInvoiceItem
        fields = ('amc_type', 'rsa_type', 'warranty_type', 'quantity', 'hsn_code', 'rate', 'amount')


VASSupplierInvoiceItemFormSet = inlineformset_factory(
    VASSupplierInvoice, VASSupplierInvoiceItem, form=VASSupplierInvoiceItemForm,
    extra=1, can_delete=True
)
