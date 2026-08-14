from django.db import models, transaction
from django.conf import settings

from accounts.models import DocStatusMixin


class SparesCategory(models.Model):
    name = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = 'Spares Categories'
        ordering = ['name']


class Supplier(models.Model):
    class SupplierType(models.TextChoices):
        COMPANY    = 'company',    'Company'
        INDIVIDUAL = 'individual', 'Individual'
        PARTNERSHIP = 'partnership', 'Partnership'

    supplier_name = models.CharField(max_length=200)
    supplier_group = models.CharField(max_length=100, blank=True, help_text='Supplier group e.g. OEM, Local, Distributor')
    country = models.CharField(max_length=100, default='India')
    supplier_type = models.CharField(max_length=20, choices=SupplierType.choices, default=SupplierType.COMPANY)
    is_transporter = models.BooleanField(default=False, verbose_name='Is Transporter')
    is_prepaid_supplier = models.BooleanField(default=False, verbose_name='Is Prepaid Supplier')
    supplier_limit_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                                  verbose_name='Supplier Limit Amount')
    default_currency = models.CharField(max_length=10, blank=True, default='INR', verbose_name='Default Currency')
    payment_terms = models.CharField(max_length=100, blank=True, verbose_name='Payment Terms')
    tax_id = models.CharField(max_length=50, blank=True, verbose_name='Tax ID / PAN')
    contact_person = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    gstin = models.CharField(max_length=20, blank=True)
    gst_category = models.CharField(max_length=50, blank=True)
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    place_of_supply = models.CharField(max_length=100, blank=True)
    # Added 2026-08-03 for the corrections report ("important fields are
    # missing in the Supplier form"). These are what is actually needed to pay
    # an Indian supplier and to file against them -- bank details for the
    # transfer, PAN for TDS, MSME/Udyam for the payment-terms rules that apply
    # to registered small suppliers. All optional so existing rows stay valid.
    pan_number      = models.CharField(max_length=10, blank=True, verbose_name='PAN')
    msme_number     = models.CharField(max_length=30, blank=True, verbose_name='MSME / Udyam No.')
    bank_name       = models.CharField(max_length=200, blank=True)
    bank_account_name   = models.CharField(max_length=200, blank=True, verbose_name='Account Holder Name')
    bank_account_number = models.CharField(max_length=30, blank=True, verbose_name='Account Number')
    bank_ifsc       = models.CharField(max_length=15, blank=True, verbose_name='IFSC Code')
    bank_branch     = models.CharField(max_length=200, blank=True, verbose_name='Bank Branch')
    credit_days     = models.PositiveIntegerField(default=0, blank=True,
                                                  verbose_name='Credit Days')
    website         = models.URLField(blank=True)
    notes           = models.TextField(blank=True)

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    def __str__(self):
        return self.supplier_name

    class Meta:
        ordering = ['supplier_name']


class Warehouse(models.Model):
    WAREHOUSE_TYPES = [
        ('transit', 'Goods In Transit'),
        ('finished', 'Finished Goods'),
        ('wip', 'Work In Progress'),
        ('stores', 'Stores'),
        ('all', 'All Warehouses'),
        ('rejected', 'Rejected'),
    ]
    name = models.CharField(max_length=200)
    warehouse_type = models.CharField(max_length=20, choices=WAREHOUSE_TYPES, blank=True)
    is_group = models.BooleanField(default=False)
    parent_warehouse = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='children'
    )
    is_rejected = models.BooleanField(default=False)
    phone = models.CharField(max_length=20, blank=True)
    mobile = models.CharField(max_length=20, blank=True)
    address_line1 = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pin = models.CharField(max_length=10, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class Rack(models.Model):
    name = models.CharField(max_length=100)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name='racks')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.warehouse.name} / {self.name}"

    class Meta:
        ordering = ['warehouse', 'name']


class Bin(models.Model):
    name = models.CharField(max_length=100)
    rack = models.ForeignKey(Rack, on_delete=models.CASCADE, related_name='bins')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.rack} / {self.name}"

    class Meta:
        ordering = ['rack', 'name']


class FinanceCompany(models.Model):
    """Lender/finance-company master referenced by Sales Order (Sales Finance).
    address_1-4/pincode/phone_number/city/state added 2026-07-29 (Tier 9 deep
    parity walk -- reference's 'Finance' doctype had these, this master
    previously didn't; see docs/audit/TIER9_DEEP_PARITY_FINDINGS.md Batch 1)."""
    name = models.CharField(max_length=200, unique=True)
    address_1 = models.CharField(max_length=255, blank=True)
    address_2 = models.CharField(max_length=255, blank=True)
    address_3 = models.CharField(max_length=255, blank=True)
    address_4 = models.CharField(max_length=255, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Finance Companies'


class ServiceFeedbackQuestion(models.Model):
    """Reference's 'Service Feedback Question Master' -- drives the
    per-question Yes/No or 1-5 rating responses on Service Feed Back."""
    class QuestionType(models.TextChoices):
        YES_NO = 'yes_no', 'Yes/No'
        RATING = 'rating', 'Rating (1-5)'

    question_text = models.CharField(max_length=255)
    question_type = models.CharField(max_length=20, choices=QuestionType.choices, default=QuestionType.YES_NO)
    is_active     = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at    = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.question_text

    class Meta:
        ordering = ['display_order', 'question_text']
        verbose_name_plural = 'Service Feedback Questions'


class Account(models.Model):
    """Reference's Chart of Accounts ('Account' doctype) -- resolves
    account_from/account_to (Supplier Payment, Customer Payment, Ledger
    Creation) as Link fields. DEVIATIONS.md: billing.JournalEntryLine.account
    was a free-text CharField with no master-data validation at all -- a
    stray "Accounts Receivable" vs "Accounts receivable" typo would
    silently split a ledger balance across two rows with no validation
    catching it."""
    class AccountType(models.TextChoices):
        ASSET     = 'asset',     'Asset'
        LIABILITY = 'liability', 'Liability'
        INCOME    = 'income',    'Income'
        EXPENSE   = 'expense',   'Expense'
        EQUITY    = 'equity',    'Equity'

    name         = models.CharField(max_length=200, unique=True)
    account_type = models.CharField(max_length=20, choices=AccountType.choices, blank=True)
    is_active    = models.BooleanField(default=True)

    # --- party and payment-mode linkage ---------------------------------
    # The reference refuses to submit a Used Vehicle Sale with "Please Create
    # Customer Account in Account Doctype" / "Please Create Paid To Account
    # Against Given Mode Of Payment". Both checks need an account to be
    # identifiable as belonging to a party or to a tendered payment mode, which
    # a name alone cannot express: two customers called R. Kumar would collide,
    # and "Cash" as a name says nothing about which mode tenders into it.
    #
    # Nullable throughout: the great majority of accounts are ordinary ledger
    # heads (Sales Revenue, Accounts Receivable) belonging to no party at all,
    # and every one of the 54 existing call sites keeps working untouched.
    customer     = models.ForeignKey(
        'customers.Customer', on_delete=models.PROTECT, null=True, blank=True,
        related_name='ledger_accounts',
        help_text='Set when this account is a specific customer\'s ledger head.')
    supplier     = models.ForeignKey(
        'masters.Supplier', on_delete=models.PROTECT, null=True, blank=True,
        related_name='ledger_accounts',
        help_text='Set when this account is a specific supplier\'s ledger head.')
    mode_of_payment = models.ForeignKey(
        'masters.ModeOfPayment', on_delete=models.PROTECT, null=True, blank=True,
        related_name='accounts',
        help_text='The account money tendered by this mode is paid into.')
    finance_company = models.ForeignKey(
        'masters.FinanceCompany', on_delete=models.PROTECT, null=True, blank=True,
        related_name='ledger_accounts',
        help_text="Set when this account is a financier's ledger head. The "
                  'reference refuses a Sales Finance submit until one exists.')

    created_at   = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # An account is a ledger head for at most one thing. Belonging to a
        # customer AND a supplier would make "what does this party owe"
        # unanswerable, which is the entire purpose of a party account.
        from django.core.exceptions import ValidationError
        if self.customer_id and self.supplier_id:
            raise ValidationError(
                'An account belongs to a customer or a supplier, not both.')

    @classmethod
    def for_customer(cls, customer):
        """The ledger head for this customer, or None. Not auto-created: the
        reference makes an operator create it deliberately and refuses the
        submit until they have, so inventing one here would defeat the check."""
        if customer is None:
            return None
        return cls.objects.filter(customer=customer, is_active=True).first()

    @classmethod
    def for_supplier(cls, supplier):
        if supplier is None:
            return None
        return cls.objects.filter(supplier=supplier, is_active=True).first()

    @classmethod
    def for_finance_company(cls, finance_company):
        """The ledger head for this financier, or None. Not auto-created, for the
        same reason as for_customer: the reference makes an operator create it
        deliberately and refuses the submit until they have."""
        if finance_company is None:
            return None
        return cls.objects.filter(
            finance_company=finance_company, is_active=True).first()

    @classmethod
    def for_mode_of_payment(cls, mode):
        """The account a given payment mode tenders into."""
        if mode is None:
            return None
        return cls.objects.filter(mode_of_payment=mode, is_active=True).first()

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Accounts'


class ModeOfPayment(models.Model):
    """Reference's 'Mode of Payment' master, resolved by pay_mode Link
    fields across Supplier/Customer Payment. Distinct from
    billing.Payment.payment_method (a fixed TextChoices already -- no
    typo risk there, so not replaced by this) -- this master exists for
    the accounts-payable/multi-invoice-allocation work that references
    pay_mode directly."""
    name       = models.CharField(max_length=100, unique=True)
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Modes of Payment'


class ServiceTypeMaster(models.Model):
    # Tier 9b round 18 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    is_default = models.BooleanField(default=False, verbose_name='Default')

    """Reference's 'Service Types' master, Linked from Service Appointment
    Booking.service. DEVIATIONS.md: Django's ServiceAppointment.service_type
    was a fixed TextChoices enum, not a configurable master -- same simple
    name/is_active shape as FinanceCompany above."""
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Service Types'


class BunkName(models.Model):
    """Fuel bunk/station master referenced by Vehicle Delivery's petrol-offer section."""
    name = models.CharField(max_length=200, unique=True)
    # Tier 9b round 18 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    mobile_number = models.CharField(max_length=20, blank=True)
    # Reference (Bunk Name.before_save -> bunk_supplier_create): a bunk is a
    # party you owe money to. Without this, FuelSlip.bunk_name and
    # FuelSupplierPayment.supplier named two different things and nothing could
    # reconcile fuel drawn against fuel paid.
    supplier = models.ForeignKey(
        'masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='bunks',
        help_text='Created automatically from the bunk name unless one is chosen.',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        """Link a supplier on creation only.

        Not on every save: the supplier carries payment history and possibly a
        GSTIN, so renaming a bunk must not silently move its money to a
        different party, or rename a party other documents already point at.
        """
        creating = self._state.adding
        if creating and not self.supplier_id and self.name:
            # filter().first(), not get_or_create(): Supplier.supplier_name is
            # NOT unique, so get_or_create raises MultipleObjectsReturned -- a
            # 500 on the bunk form -- the moment two suppliers share a name.
            # Reusing the oldest match keeps a bunk's payment history in one
            # place, which is the point of linking them at all.
            self.supplier = (
                Supplier.objects.filter(supplier_name=self.name).order_by('pk').first()
                or Supplier.objects.create(supplier_name=self.name))
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Bunk Names'


class FuelFillPurpose(models.Model):
    """Reference: 'Fuel Fill Purpose' -- catalog of reasons a fuel slip was
    issued (e.g. new-vehicle delivery), referenced by Fuel Slip/Fuel Supplier
    Payment's Voucher Details child table."""
    purpose_name = models.CharField(max_length=200, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.purpose_name

    class Meta:
        ordering = ['purpose_name']
        verbose_name_plural = 'Fuel Fill Purposes'


class LabourWork(models.Model):
    """Labour-work catalog (reference: 'New Vehicle Labour Work') referenced by
    Labor Charges Alteration's per-line labor_name field."""
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    standard_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Tier 9b round 16 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    gst = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True)
    hsn_code = models.CharField(max_length=20, blank=True)
    vehicle = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} — {self.name}"

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Labour Work Catalog'


class JobcardComplaintMaster(models.Model):
    """Customer-complaint catalog referenced by Job Card Complaint Details (both
    New and Used Vehicle variants share this reference doctype)."""
    name_text = models.CharField(max_length=200, unique=True, verbose_name='Complaint')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name_text

    class Meta:
        ordering = ['name_text']
        verbose_name_plural = 'Jobcard Complaint Master'


class JobcardSupervisorObservationMaster(models.Model):
    """Supervisor-observation catalog referenced by Job Card Supervisor Observation
    (both New and Used Vehicle variants share this reference doctype)."""
    name_text = models.CharField(max_length=200, unique=True, verbose_name='Observation')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name_text

    class Meta:
        ordering = ['name_text']
        verbose_name_plural = 'Jobcard Supervisor Observation Master'


# ---------------------------------------------------------------------------
# Phase 8a — Order Form Settings (generator UI) & Order Form Series (the real
# naming-series ledger every reference sales/RTO/fuel doctype links to).
# ---------------------------------------------------------------------------

class OrderFormSettings(models.Model):
    """Frappe Single doctype 'Order Form Settings' -- singleton via pk=1, same
    pattern as accounts.CompanySettings.get_instance(). A generator UI, not a
    data table: configuring it and clicking Generate batch-creates
    OrderFormSeries rows."""
    new_vehicle  = models.BooleanField(default=False)
    used_vehicle = models.BooleanField(default=False)
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True)
    prefix       = models.CharField(max_length=20, blank=True)
    digits       = models.IntegerField(default=5, blank=True)
    from_no      = models.IntegerField(default=0, blank=True)
    count        = models.IntegerField(default=0, blank=True)
    to_no        = models.IntegerField(default=0, blank=True, help_text='Computed: from_no + count - 1')

    class Meta:
        verbose_name        = 'Order Form Settings'
        verbose_name_plural = 'Order Form Settings'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_instance(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Order Form Settings'


class OrderFormSeries(DocStatusMixin, models.Model):
    """Reference: 'Order Form Series' -- the real naming-series ledger every
    Sales Form/GST Master/Fuel/Sales Enquiries doctype links to by Link field.
    Rows are machine-generated by OrderFormSettings' Generate action, not
    hand-entered."""
    SERIES_TYPES = [('new_vehicle', 'New Vehicle'), ('used_vehicle', 'Used Vehicle')]
    STATUS_CHOICES = [('', '—'), ('used', 'Used'), ('unused', 'Unused')]

    order_form_no        = models.CharField(max_length=50, unique=True)
    order_form_count     = models.IntegerField(default=0)
    branch                = models.ForeignKey('accounts.Branch', on_delete=models.PROTECT, related_name='order_form_series')
    status                = models.CharField(max_length=20, choices=STATUS_CHOICES, blank=True)
    allotment              = models.CharField(max_length=100, blank=True)
    sales_order_id         = models.CharField(max_length=100, blank=True)
    sales_order_status     = models.CharField(max_length=100, blank=True)
    rto_status             = models.CharField(max_length=50, default='available', blank=True)
    f20_status              = models.CharField(max_length=50, default='not done', blank=True)
    ex_change_vehicle_status = models.IntegerField(default=0, blank=True)
    series_type              = models.CharField(max_length=20, choices=SERIES_TYPES, blank=True)
    created_at               = models.DateTimeField(auto_now_add=True)
    created_by               = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return self.order_form_no

    class Meta:
        ordering = ['-order_form_no']
        verbose_name_plural = 'Order Form Series'


# ---------------------------------------------------------------------------
# Phase 8b — Vehicle Pricing Masters: Model and Price, Customer Price,
# Dealer Price List. All non-submittable (reference: is_submittable:0).
# ---------------------------------------------------------------------------

class ModelAndPrice(models.Model):
    """Reference: 'Model and Price' -- per-color-variant detailed pricing
    breakdown for a vehicle model. Distinct from customers.BikeModel's own
    simple ex_showroom_price/dealer_cost_price fields (which serve the sales
    flow elsewhere) -- the reference keeps these as separate doctypes."""
    price_no        = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    model_code      = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='price_records', verbose_name='Vehicle Code')
    model_name      = models.CharField(max_length=200, blank=True, verbose_name='Vehicle Name')
    sub_group       = models.CharField(max_length=100, blank=True)
    color           = models.CharField(max_length=50, blank=True)
    color_code      = models.CharField(max_length=20, blank=True)
    percentage      = models.IntegerField(default=0, blank=True)
    ex_show_room    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Ex Showroom')
    pdi             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='PDI')
    rsa             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='RSA')
    insurance       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    updated_insurance_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Updated Insurance Rate')
    amc             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='AMC')
    warranty        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Protection Plus')
    charge_1        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Charge 1')
    charge_2        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Charge 2')
    charge_3        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Charge 3')
    created_at      = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.model_code_id and not self.model_name:
            self.model_name = str(self.model_code)
        if not self.price_no:
            with transaction.atomic():
                last = ModelAndPrice.objects.select_for_update().order_by('-id').values_list('price_no', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.price_no = f'MODEL-PRICE-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.price_no} | {self.model_name}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Model and Price'


class CustomerPrice(models.Model):
    """Reference: 'Customer Price' (workspace label 'Customer Price List')."""
    id_name     = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    branch      = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='customer_prices')
    disable     = models.BooleanField(default=False)
    model_code  = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='customer_prices', verbose_name='Vehicle Code')
    model_name  = models.CharField(max_length=200, blank=True, verbose_name='Vehicle Name')
    sub_group   = models.CharField(max_length=100, blank=True)
    color       = models.CharField(max_length=50, blank=True)
    total       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.model_code_id and not self.model_name:
            self.model_name = str(self.model_code)
        if not self.id_name:
            with transaction.atomic():
                last = CustomerPrice.objects.select_for_update().order_by('-id').values_list('id_name', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.id_name = f'CP-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.id_name} | {self.model_name}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Customer Price List'


class CustomerPriceItem(models.Model):
    price      = models.ForeignKey(CustomerPrice, on_delete=models.CASCADE, related_name='items')
    price_type = models.CharField(max_length=100, verbose_name='Type')
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.price.id_name} | {self.price_type}"

    class Meta:
        verbose_name_plural = 'Customer Price Items'


class DealerPriceList(models.Model):
    """Reference: 'Dealer Price List'. The reference's hidden legacy Int
    fields (ltrt_amount/insurance_amount/pdi_amount/other/discount/ex/pp) are
    dropped -- confirmed staged/superseded columns feeding the newer generic
    dealer_price_table, not live business data."""
    id_name     = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    dealer_name = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='dealer_price_lists')
    model_code  = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True, related_name='dealer_price_lists', verbose_name='Model Code')
    model_name  = models.CharField(max_length=200, blank=True, verbose_name='Model Name')
    sub_group   = models.CharField(max_length=100, blank=True)
    color       = models.CharField(max_length=50, blank=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.model_code_id and not self.model_name:
            self.model_name = str(self.model_code)
        if not self.id_name:
            with transaction.atomic():
                last = DealerPriceList.objects.select_for_update().order_by('-id').values_list('id_name', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.id_name = f'DPL-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.id_name} | {self.dealer_name}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Dealer Price Lists'


class DealerPriceItem(models.Model):
    price      = models.ForeignKey(DealerPriceList, on_delete=models.CASCADE, related_name='items')
    price_type = models.CharField(max_length=100, verbose_name='Type')
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.price.id_name} | {self.price_type}"

    class Meta:
        verbose_name_plural = 'Dealer Price Items'


# ---------------------------------------------------------------------------
# Phase 8c — Vehicle Fitting Spares (non-submittable config master, one row
# per BikeModel). NOTE: the reference's "Vehicle Service Master" doctype is
# NOT duplicated here -- service.VehicleServiceMaster + VehicleServiceSchedule
# (service/models.py) already implement it (same OneToOneField(BikeModel)
# shape, same service_type/days_from_purchase/km_from_purchase fields, built
# in an earlier round), discovered before migrating and reused as-is rather
# than creating a colliding duplicate model.
# ---------------------------------------------------------------------------

class VehicleFittingSpares(models.Model):
    """Reference: 'Vehicle Fitting Spares' (workspace label 'Vehicle Fitting
    Master') -- one row per vehicle model (autoname field:vehicle_name),
    holding the fitted-spares list with a computed total."""
    vehicle      = models.OneToOneField('customers.BikeModel', on_delete=models.CASCADE, related_name='fitting_spares', verbose_name='Vehicle Name')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='vehicle_fitting_spares')
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Fitting Spares | {self.vehicle}"

    class Meta:
        ordering = ['vehicle']
        verbose_name_plural = 'Vehicle Fitting Spares'


class VehicleFittingSpareItem(models.Model):
    fitting   = models.ForeignKey(VehicleFittingSpares, on_delete=models.CASCADE, related_name='items')
    item      = models.ForeignKey('spares.SparesItem', on_delete=models.SET_NULL, null=True, blank=True)
    item_name = models.CharField(max_length=200, blank=True)
    quantity  = models.IntegerField(default=1, blank=True)
    rate      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    uom       = models.CharField(max_length=20, blank=True, default='Nos')
    gst       = models.CharField(max_length=20, blank=True, help_text="Reference types this field as free text (Data), not a rate -- preserved as-is")

    def save(self, *args, **kwargs):
        if self.item_id and not self.item_name:
            self.item_name = self.item.item_name
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.fitting} | {self.item_name}"

    class Meta:
        verbose_name_plural = 'Vehicle Fitting Spare Items'


class VehicleType(models.Model):
    """Reference: 'Vehicle Type' -- a trivial single-field category catalog (Motor Cycle /
    Premium Scooter / Scooter), confirmed live with real production data (round-3 sweep).
    Referenced by Normal Helmet Master's vehicle_category and several other doctypes' category
    filters that were previously dropped as free-text/CharField fallbacks -- built here as a
    real lookup master since it's this cheap and genuinely reused across several places."""
    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Vehicle Types'


class NormalHelmetMaster(models.Model):
    """Reference: 'Normal Helmet Master' -- the helmet catalog backing VehicleSalesOrder's
    special-helmet cluster (sales/models.py). Confirmed live with real production data
    (part number, GST, UOM), not test scaffolding -- a genuine gap, found during the round-3
    live-verification sweep. NOTE: VehicleSalesOrder.helmet_name/default_helmet remain plain
    CharFields, not converted to a FK onto this master this round -- that's a structural change
    to an already-shipped, heavily-verified core Phase-1 model and is out of scope for this
    catalog addition; flagged as follow-up wiring, not silently assumed done."""
    disabled       = models.BooleanField(default=False)
    helmet_code    = models.CharField(max_length=50, unique=True)
    helmet_name    = models.CharField(max_length=200)
    vehicle_category = models.ForeignKey(VehicleType, on_delete=models.SET_NULL, null=True, blank=True, related_name='helmets')
    uom            = models.CharField(max_length=20, default='Nos')
    part_number    = models.CharField(max_length=100, blank=True)
    gst_percent    = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True,
                                          help_text='Reference links to an Item Tax Template; no such model exists in Django -- a plain percent field instead')
    created_at     = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.helmet_code} — {self.helmet_name}"

    class Meta:
        ordering = ['helmet_name']
        verbose_name_plural = 'Normal Helmet Masters'


# ---------------------------------------------------------------------------
# Tier 9 simple settings/masters -- single or few-field admin-managed catalogs
# with no business logic of their own (reference_erp_spec/27_not_in_main_nav.md).
# ---------------------------------------------------------------------------

class BankDraftType(models.Model):
    """Reference: 'Bank Draft Type Master'."""
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']


class ChargesIndirectIncome(models.Model):
    """Reference: 'Charges Indirect Income' -- indirect-income charge catalog
    used on sales/purchase documents (charge name, %, HSN code, order number)."""
    charge_name = models.CharField(max_length=200)
    is_taxable = models.BooleanField(default=False, verbose_name='Tax')
    charge_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='Charge %')
    hsn_code = models.CharField(max_length=20, verbose_name='HSN Code')
    order_number = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.charge_name

    class Meta:
        ordering = ['order_number']
        verbose_name_plural = 'Charges Indirect Income'


class ChasisNoDigitMaster(models.Model):
    """Reference: 'Chasis No Digit Master' -- expected chassis-number digit count."""
    digit_count = models.PositiveIntegerField(verbose_name='Chasis No Digit')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.digit_count)


class DateMaster(models.Model):
    """Reference: 'Date Master' -- named day-count presets used elsewhere as a
    dropdown of common durations."""
    number_of_days = models.CharField(max_length=20)
    days_label = models.CharField(max_length=100, verbose_name='Days')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.days_label} ({self.number_of_days})"


class EnquiryStatusMaster(models.Model):
    """Reference: 'Enquiry Status Master' -- configurable enquiry-status catalog
    with positive/negative classification, shared conceptually by Service Enquiry
    and Sales Enquiry status fields (both currently fixed TextChoices in Django)."""
    status_name = models.CharField(max_length=100, verbose_name='Enquiry Status')
    is_positive = models.BooleanField(default=False, verbose_name='Positive')
    negative_note = models.CharField(max_length=255, blank=True, verbose_name='Negative')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.status_name

    class Meta:
        ordering = ['status_name']
        verbose_name_plural = 'Enquiry Status Masters'


class Form20DigitMaster(models.Model):
    """Reference: 'Form 20 Digit Master' -- expected Form 20 number digit count."""
    digits = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.digits


class FreightTaxPercentage(models.Model):
    """Reference: 'Freight Tax Percentage' -- Link to Item Tax Template; no such
    model exists in Django, so a plain percent field instead (same pattern as
    NormalHelmetMaster.gst_percent above)."""
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='Tax')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tax_percentage}%"

    class Meta:
        verbose_name_plural = 'Freight Tax Percentages'


class GroupCreationMaster(models.Model):
    """Reference: 'Group Creation Master' -- generic named grouping catalog."""
    group_name = models.CharField(max_length=200, verbose_name='Group')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.group_name


class InsPayBaseAmount(models.Model):
    """Reference: 'InsPay Base Amount' -- naming series INSPAY-BA-."""
    policy_no = models.CharField(max_length=100, blank=True, verbose_name='Policy No')
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"INSPAY-BA-{self.pk} — {self.policy_no}"


class InsuranceTax(models.Model):
    """Reference: 'Insurance Tax' -- Link to Item Tax Template; plain percent field,
    same pattern as FreightTaxPercentage above."""
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='Tax')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tax_percentage}%"

    class Meta:
        verbose_name_plural = 'Insurance Taxes'


class LedgerNameList(models.Model):
    """Reference: 'Ledger Name List' -- named ledger catalog (the child table
    'Ledger Accounts'/Account link is out of scope until a real caller needs
    per-ledger account rows -- masters.Account already exists as the Chart of
    Accounts, this record links to it via account_name for now)."""
    ledger_name = models.CharField(max_length=200)
    is_purchase_item = models.BooleanField(default=False, verbose_name='Is Purchase Item')
    hsn_code = models.CharField(max_length=20, blank=True, verbose_name='HSN Code')
    gst_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, verbose_name='GST')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.ledger_name

    class Meta:
        ordering = ['ledger_name']


class ModelType(models.Model):
    """Reference: 'Model Type' -- used as the Type Link on Model Series Generate Form."""
    type_name = models.CharField(max_length=100, unique=True, verbose_name='Type')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.type_name


class ModelSeriesGenerateForm(models.Model):
    """Reference: 'Model Series Generate Form' -- a pricing-rule generator whose
    reference implementation is a large client-script-driven conditional form
    (~40 fields gated by doc.type/dealer_name/individual checkboxes) that
    culminates in a 'Generate' button producing Dealer Price Master rows.
    Django captures the persisted rule data the reference form collects;
    the generation button's batch-creation logic is out of scope here --
    Dealer Price Master rows are created directly via Dealer Price Creation
    instead (see dealers.py), the same end result reached a different way."""
    type = models.ForeignKey(ModelType, on_delete=models.PROTECT, related_name='+')
    model_type = models.ForeignKey(VehicleType, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+', verbose_name='Model type')
    dealer_name = models.ForeignKey('customers.Customer', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+', verbose_name='Dealer Name')
    warranty = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rsa = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='RSA')
    amc = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='AMC')
    ltrt_add_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                           verbose_name='LTRT Add Amount')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.type} — {self.model_type or self.dealer_name or self.pk}"


class PostPaidInsuranceSupplierLimit(models.Model):
    """Reference: 'Post Paid Insurance Supplier Limit'."""
    supplier_type = models.CharField(max_length=100, default='Post Paid')
    limit_amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.supplier_type} — {self.limit_amount}"


class Relation(models.Model):
    """Reference: 'Relation' -- relationship-type catalog (e.g. for next-of-kin
    or reference-contact fields elsewhere)."""
    relation_name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.relation_name


class SalesVehicleChargesSetting(models.Model):
    """Reference: 'Sales Vehicle Charges Setting' -- per-vehicle-model default
    charges breakdown; the 'vehicle_splitup' child table (type/item_name/
    description/uom/amount) is a genuinely reusable shape, added as
    SalesVehicleChargesSettingItem below."""
    vehicle = models.ForeignKey('customers.VehicleStock', on_delete=models.PROTECT, related_name='+',
                                 null=True, blank=True)
    vehicle_name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.vehicle_name

    class Meta:
        ordering = ['vehicle_name']


class SalesVehicleChargesSettingItem(models.Model):
    setting = models.ForeignKey(SalesVehicleChargesSetting, on_delete=models.CASCADE, related_name='splitup')
    item_name = models.CharField(max_length=200, blank=True)
    description = models.CharField(max_length=255, blank=True)
    uom = models.CharField(max_length=20, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.item_name} — {self.amount}"


class SparesPurchaseOrderQtyDays(models.Model):
    """Reference: 'Spares Purchase order Used or Order Qty Days'."""
    used_order_qty_get_days = models.PositiveIntegerField(verbose_name='Used/Order Qty Get Days')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.used_order_qty_get_days)


class StockAgeingMaster(models.Model):
    """Reference: 'Stock Ageing Master' -- 3-cycle from/to day ranges used to
    bucket aging stock."""
    first_cycle_from_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='First Cycle From Days')
    first_cycle_to_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='First Cycle To Days')
    second_cycle_from_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='Second Cycle From Days')
    second_cycle_to_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='Second Cycle To Days')
    third_cycle_from_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='Third Cycle From Days')
    third_cycle_to_days = models.PositiveIntegerField(null=True, blank=True, verbose_name='Third Cycle To Days')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Stock Ageing Master #{self.pk}"


class TCSPercentage(models.Model):
    """Reference: 'TCS Percentage'."""
    tcs_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='TCS')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.tcs_percentage}%"

    class Meta:
        verbose_name_plural = 'TCS Percentages'


class VoucherTypeMaster(models.Model):
    """Reference: 'Voucher Type Master'."""
    type_name = models.CharField(max_length=100, verbose_name='Types')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.type_name


class StockLiquidationPlan(DocStatusMixin, models.Model):
    """Reference: 'Stock Liquidation Plan' -- aging-based clearance plan,
    Submittable so a plan can be activated/retired with an audit trail."""
    class BasedOn(models.TextChoices):
        AGE_DAYS = 'age_days', 'Age (Days)'
        LAST_SALES_DATE = 'last_sales_date', 'Last Sales Date'
        LAST_PURCHASE_DATE = 'last_purchase_date', 'Last Purchase Date'

    plan_name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=False)
    based_on = models.CharField(max_length=20, choices=BasedOn.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    amended_from = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return self.plan_name

    class Meta:
        ordering = ['plan_name']


class StockLiquidationPlanDetail(models.Model):
    class CycleName(models.TextChoices):
        FIRST_CYCLE = 'first_cycle', 'First Cycle'
        SECOND_CYCLE = 'second_cycle', 'Second Cycle'
        THIRD_CYCLE = 'third_cycle', 'Third Cycle'
        DEAD_STOCK = 'dead_stock', 'Dead Stock'

    class Action(models.TextChoices):
        NORMAL_SALE = 'normal_sale', 'Normal Sale'
        PUSH_SALES = 'push_sales', 'Push Sales'
        DISCOUNT_SALE = 'discount_sale', 'Discount Sale'
        CLEARANCE = 'clearance', 'Clearance'
        SCRAP = 'scrap', 'Scrap'

    plan = models.ForeignKey(StockLiquidationPlan, on_delete=models.CASCADE, related_name='details')
    from_days = models.PositiveIntegerField(null=True, blank=True)
    to_days = models.PositiveIntegerField(null=True, blank=True)
    cycle_name = models.CharField(max_length=20, choices=CycleName.choices, blank=True)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                                verbose_name='Discount %')
    action = models.CharField(max_length=20, choices=Action.choices, blank=True)

    def __str__(self):
        return f"{self.plan} — {self.cycle_name}"


class DeliveryNoteFeedbackQuestion(models.Model):
    """Reference: 'Delevery Note Feedback Question Master' -- same Yes/No or
    Ratings question-catalog shape as ServiceFeedbackQuestion above, for the
    delivery-note customer feedback flow instead of the service one."""
    class QuestionType(models.TextChoices):
        YES_NO = 'yes_no', 'Yes/No'
        RATING = 'rating', 'Rating (1-5)'

    question_text = models.CharField(max_length=255)
    question_type = models.CharField(max_length=20, choices=QuestionType.choices, default=QuestionType.YES_NO)
    is_active     = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at    = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.question_text

    class Meta:
        ordering = ['display_order', 'question_text']
        verbose_name_plural = 'Delivery Note Feedback Questions'


class AllChasisNoList(models.Model):
    """Reference: 'All Chasis No List' -- a flat chassis/engine/registration
    number lookup list. Deliberate-difference precedent already established
    for the used-vehicle equivalent (Used Vehicle Chasis No Master --
    UsedVehicleRegisterNo is the single source of truth there); this one is
    scoped separately since it has no confirmed live-data caller, kept as a
    simple standalone lookup table matching the reference shape as-is."""
    chasis_no = models.CharField(max_length=100, unique=True, verbose_name='Chasis No')
    engine_no = models.CharField(max_length=100, blank=True, verbose_name='Engine No')
    register_no = models.CharField(max_length=100, blank=True, verbose_name='Register No')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.chasis_no

    class Meta:
        verbose_name_plural = 'All Chasis No Lists'


class DiscountPriceMaster(models.Model):
    # Tier 9b round 17 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    labor_charge_discount = models.DecimalField(max_digits=6, decimal_places=2, default=0, blank=True)
    out_work_return_discount = models.DecimalField(max_digits=6, decimal_places=2, default=0, blank=True)
    spares_issue_alteration_discount = models.DecimalField(max_digits=6, decimal_places=2, default=0, blank=True)

    """Reference: 'Discount Price Master' -- per-model discount computation
    record (ex-showroom/insurance/RTO base amounts + a percentage, computing
    percentage_total/overall_total/round_total). The reference's 'Generate
    Discount' button computation isn't available in the extracted spec (only
    the client-trigger is documented, not the server method body) -- Django
    captures the input/output fields the record persists; recomputing the
    totals from a save()-time formula is deliberately not attempted without
    the real reference algorithm to match against."""
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='discount_price_masters', verbose_name='Model')
    ltrt = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='LTRT')
    ex_showroom_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    insurance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='RTO')
    updated_insurance_rate = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    percentage = models.CharField(max_length=20)
    iym_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='IYM Percentage')
    percentage_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    overall_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    iym = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='IYM Price')
    round_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.percentage}% — {self.model_code or self.pk}"

    class Meta:
        ordering = ['-created_at']
        constraints = [
            # Reference (Discount Price Master.generate_discount): "Already
            # Exist". One row per percentage -- otherwise the lookup that reads
            # a discount back has to pick arbitrarily between duplicates.
            models.UniqueConstraint(fields=['percentage'],
                                    name='unique_discount_percentage'),
        ]


class DiscountItemPrice(models.Model):
    """Reference: 'Discount Item Price' -- per-model/percentage discount
    breakdown header, matching DiscountPriceMaster's disclaimer above about
    the 'Load Data'/'Update Data' button logic not being ported."""
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='discount_item_prices', verbose_name='Model')
    percentage = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.model_code or self.pk} — {self.percentage}%"

    class Meta:
        ordering = ['-created_at']


class DiscountItemPriceDetail(models.Model):
    header = models.ForeignKey(DiscountItemPrice, on_delete=models.CASCADE, related_name='discount_details')
    percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    percentage_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    overall_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    round_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return f"{self.header} — {self.percentage}%"


# ---------------------------------------------------------------------------
# Dealer wholesale pricing/fittings/spares cluster (Tier 9 deep parity walk).
# A distinct B2B dealer sales channel from masters.DealerPriceList above
# (which matches the reference's separate 'Dealer Price List' doctype -- the
# per-dealer computed price output) and from sales.Dealer/ExchangeVehicleDealer
# (scoped to exchange-vehicle trade-in handling only). This cluster models the
# reference's rule-input side: per-dealer discount/charge toggles and the
# fittings/spares catalogs used to compute per-model dealer pricing.
#
# The reference's 'Dealer Price Creation'/'Model Series Generate Form'
# 'Generate' button computation is NOT ported -- only the client-side trigger
# is documented in the extracted spec, not the server method body that does
# the actual math. Django captures every input/output field the reference
# persists; recomputing totals from a guessed formula would risk silently
# wrong numbers on a real pricing document, worse than leaving it manual.
# ---------------------------------------------------------------------------

class DealerMasterChildTable(models.Model):
    """Reference: 'Dealer Master Child Table' -- line items of DealerPriceMaster."""
    master = models.ForeignKey('DealerPriceMaster', on_delete=models.CASCADE, related_name='dealer_master_table')
    item = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Types')
    amount = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.item} — {self.amount}"


class DealerPriceMaster(models.Model):
    """Reference: 'Dealer Price Master' -- header + DealerMasterChildTable rows."""
    dealer_name = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='dealer_price_masters')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Dealer Price Master — {self.dealer_name}"

    class Meta:
        ordering = ['-created_at']


class DealerOthersChildTable(models.Model):
    """Reference: 'Dealer Others Child Table' -- misc named charge amounts."""
    type = models.ForeignKey(VehicleType, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    dealer_label = models.CharField(max_length=200, blank=True, verbose_name='Dealer')
    model_label = models.CharField(max_length=200, blank=True, verbose_name='Model')
    price_creation = models.ForeignKey('DealerPriceCreation', on_delete=models.CASCADE, null=True, blank=True,
                                        related_name='others_table')

    def __str__(self):
        return f"{self.type} — {self.amount}"


def _dealer_fitting_str(self):
    return f"{self.item_name} x{self.quantity} @ {self.rate} = {self.total}"


class DealerMotorCycleFittings(models.Model):
    """Reference: 'Dealer Motor Cycle Fittings' -- fitting line item, child of
    DealerPriceCreation.motor_cycle_fittings."""
    price_creation = models.ForeignKey('DealerPriceCreation', on_delete=models.CASCADE, related_name='motor_cycle_fittings')
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    dealer_name = models.CharField(max_length=200, blank=True)
    model_name = models.CharField(max_length=200, blank=True)

    __str__ = _dealer_fitting_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)


class DealerPremiumScooterFittings(models.Model):
    """Reference: 'Dealer Premium Scooter Fittings' -- same shape as
    DealerMotorCycleFittings above, child of DealerPriceCreation.premium_scooter_fittings."""
    price_creation = models.ForeignKey('DealerPriceCreation', on_delete=models.CASCADE, related_name='premium_scooter_fittings')
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    dealer_name = models.CharField(max_length=200, blank=True)
    model_name = models.CharField(max_length=200, blank=True)

    __str__ = _dealer_fitting_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)


class DealerScooterFittings(models.Model):
    """Reference: 'Dealer Scooter Fittings' -- referenced as a Table-type
    field (scooter_fittings) on Dealer Price Creation but has no standalone
    field-table entry of its own in the extracted spec; same shape as its two
    sibling Fittings tables above, by direct analogy."""
    price_creation = models.ForeignKey('DealerPriceCreation', on_delete=models.CASCADE, related_name='scooter_fittings')
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    dealer_name = models.CharField(max_length=200, blank=True)
    model_name = models.CharField(max_length=200, blank=True)

    __str__ = _dealer_fitting_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)


def _dealer_spares_str(self):
    return f"{self.dealer_name} — {self.model_name} — {self.item_name}"


class DealerMotorCycleSpares(models.Model):
    """Reference: 'Dealer Motor Cycle Spares' -- standalone per-dealer/model
    spares price row (not a child table of Dealer Price Creation in the
    extracted spec -- generated output, same shape convention as
    masters.DealerPriceList)."""
    dealer_name = models.ForeignKey('sales.Dealer', on_delete=models.PROTECT, related_name='motor_cycle_spares')
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Model Code')
    model_name = models.CharField(max_length=200)
    sub_group = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=50, blank=True)
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200, blank=True)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    __str__ = _dealer_spares_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)

    class Meta:
        verbose_name_plural = 'Dealer Motor Cycle Spares'


class DealerPremiumScooterSpares(models.Model):
    """Reference: 'Dealer Premium Scooter Spares' -- same shape as
    DealerMotorCycleSpares above."""
    dealer_name = models.ForeignKey('sales.Dealer', on_delete=models.PROTECT, related_name='premium_scooter_spares')
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Model Code')
    model_name = models.CharField(max_length=200, blank=True)
    sub_group = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=50, blank=True)
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200, blank=True)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    __str__ = _dealer_spares_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)

    class Meta:
        verbose_name_plural = 'Dealer Premium Scooter Spares'


class DealerScooterSpares(models.Model):
    """Reference: 'Dealer Scooter Spares' -- same shape as DealerMotorCycleSpares above."""
    dealer_name = models.ForeignKey('sales.Dealer', on_delete=models.PROTECT, related_name='scooter_spares')
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Model Code')
    model_name = models.CharField(max_length=200)
    sub_group = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=50, blank=True)
    item_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='+', verbose_name='Item Code')
    item_name = models.CharField(max_length=200, blank=True)
    quantity = models.IntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    __str__ = _dealer_spares_str

    def save(self, *args, **kwargs):
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)

    class Meta:
        verbose_name_plural = 'Dealer Scooter Spares'


class DealerPriceChildDatas(models.Model):
    """Reference: 'Dealer Price Child Datas' -- another per-dealer/model
    price-output row shape (amount/discount/mrp), standalone per the
    extracted spec (no parent Table-type field references it directly)."""
    dealer_name = models.ForeignKey('sales.Dealer', on_delete=models.PROTECT, related_name='price_child_datas')
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    model_name = models.CharField(max_length=200)
    sub_group = models.CharField(max_length=100, blank=True)
    type = models.ForeignKey('customers.BikeModel', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    color = models.CharField(max_length=50, blank=True)
    idx = models.IntegerField(null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    mrp = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='MRP')
    id_name = models.CharField(max_length=100, blank=True, verbose_name='ID Name')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.dealer_name} — {self.model_name} — {self.amount}"

    class Meta:
        verbose_name_plural = 'Dealer Price Child Datas'


class DealerPriceCreation(models.Model):
    """Reference: 'Dealer Price Creation' -- the main per-dealer pricing rule
    record: a large set of Check toggles gating optional charge amounts, plus
    3 Fittings child tables. The 'Generate' button's actual price-list-row
    creation logic is not ported (see cluster-level docstring above) --
    masters.DealerPriceList/DealerPriceItem remain the way computed dealer
    price-list rows actually get created in this app today."""
    dealer_name = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='dealer_price_creations')
    all_fields = models.BooleanField(default=False, verbose_name='All Fields')
    partial_update = models.BooleanField(default=False, verbose_name='Partial Update')
    iym = models.BooleanField(default=False, verbose_name='IYM')
    iym_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    discount = models.BooleanField(default=False)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    rto_extra_charge = models.BooleanField(default=False, verbose_name='RTO Extra Charge')
    rto_extra_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='RTO Extra Amount')
    ltrt_percentage = models.BooleanField(default=False, verbose_name='LTRT Percentage')
    charge_1 = models.BooleanField(default=False, verbose_name='Charge 1')
    charge_1_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    charge_2 = models.BooleanField(default=False, verbose_name='Charge 2')
    charge_2_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    charge_3 = models.BooleanField(default=False, verbose_name='Charge 3')
    charge_3_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    has_insurance = models.BooleanField(default=False, verbose_name='Has Insurance')
    pdi_other = models.BooleanField(default=False, verbose_name='PDI Other')
    has_constant_amount = models.BooleanField(default=False, verbose_name='Has Constant Amount')
    pdi_constant_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    pdi_discount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='PDI Discount')
    fittings = models.BooleanField(default=False)
    pp_amounts = models.BooleanField(default=False, verbose_name='Protection Plus Amount')
    rsa_amount = models.BooleanField(default=False, verbose_name='RSA Amount')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Dealer Price Creation — {self.dealer_name}"

    class Meta:
        ordering = ['-created_at']


class DealerPriceCreationFieldsStatus(models.Model):
    """Reference: 'Dealer Price Creation Fields Status' -- a per-dealer/model
    snapshot of which DealerPriceCreation toggles were active when the
    pricing rule was last resolved for that specific model/color."""
    dealer_name = models.ForeignKey('sales.Dealer', on_delete=models.PROTECT, related_name='price_creation_field_status')
    model_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+')
    model_name = models.CharField(max_length=200)
    sub_group = models.CharField(max_length=100, blank=True)
    color = models.CharField(max_length=50, blank=True)
    ex_show_room = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name='Ex Show Room')
    iym_status = models.BooleanField(default=False, verbose_name='IYM Status')
    iym_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    discount_status = models.BooleanField(default=False)
    discount_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    rto_status = models.BooleanField(default=False, verbose_name='RTO Status')
    rto_extra_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    ltrt_percent_status = models.BooleanField(default=False, verbose_name='LTRT Percent Status')
    charge_1_status = models.BooleanField(default=False)
    charge_1_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    charge_2_status = models.BooleanField(default=False)
    charge_2_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    charge_3_status = models.BooleanField(default=False)
    charge_3_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    has_insurance_status = models.BooleanField(default=False)
    pdi_others_status = models.BooleanField(default=False, verbose_name='PDI Others Status')
    has_constant_amount_status = models.BooleanField(default=False)
    pdi_constant_amount = models.BooleanField(default=False)
    pdi_discount = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    fittings_status = models.BooleanField(default=False)
    pp_amount_status = models.BooleanField(default=False, verbose_name='PP Amount Status')
    rsa_amount_status = models.BooleanField(default=False, verbose_name='RSA Amount Status')
    id_name = models.CharField(max_length=100, blank=True, verbose_name='ID Name')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.dealer_name} — {self.model_name} ({self.color})"

    class Meta:
        verbose_name_plural = 'Dealer Price Creation Fields Statuses'


class OutworkEntryIssueMaster(models.Model):
    """Reference: 'Outwork Entry Issue Master' -- catalog of possible outwork
    issue types with actual/bill amount + GST, distinct from
    service.OutworkEntryIssue (a transactional document)."""
    disabled = models.BooleanField(default=False)
    work_name = models.CharField(max_length=200, unique=True, verbose_name='Work Name')
    actual_amount = models.DecimalField(max_digits=12, decimal_places=2)
    bill_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    gst_percentage = models.DecimalField(max_digits=5, decimal_places=2, verbose_name='GST')
    hsn_code = models.CharField(max_length=20, blank=True, verbose_name='HSN Code')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.work_name

    class Meta:
        ordering = ['work_name']


# ---------------------------------------------------------------------------
# Remaining Tier 9 Batch 4 items -- settings, catalogs, and standalone child-
# shaped records with no confirmed parent Table field in the extracted spec
# (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md).
# ---------------------------------------------------------------------------

class SalesEnquiryFeedbackDays(models.Model):
    """Reference: 'Sales Enquiry Feedback Days' -- singleton-style setting."""
    feedback_days = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.feedback_days)


class ServiceEnquiryFormCreateBeforeDays(models.Model):
    """Reference: 'Service Enquiry Form Create Before Days' -- singleton-style setting."""
    before_days = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.before_days)


class ServiceEnquiryStatusMaster(models.Model):
    """Reference: 'Service Enquiry Status' -- same shape as EnquiryStatusMaster
    above (Batch 1's 'Enquiry Status Master'), but a distinct reference
    doctype scoped to the Service Enquiry flow specifically."""
    status_name = models.CharField(max_length=100, verbose_name='Enquiry Status')
    is_positive = models.BooleanField(default=False, verbose_name='Positive')
    is_negative = models.BooleanField(default=False, verbose_name='Negative')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.status_name

    class Meta:
        ordering = ['status_name']
        verbose_name_plural = 'Service Enquiry Status Masters'


class SalesFeedbackQuestionMaster(models.Model):
    """Reference: 'Sales Feedback Question Master' -- question catalog for
    sales.SalesFeedback, same Yes/No or Ratings shape as ServiceFeedbackQuestion."""
    class QuestionType(models.TextChoices):
        YES_NO = 'yes_no', 'Yes/No'
        RATING = 'rating', 'Rating (1-5)'

    question_text = models.CharField(max_length=255)
    question_type = models.CharField(max_length=20, choices=QuestionType.choices, default=QuestionType.YES_NO)
    is_active     = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at    = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.question_text

    class Meta:
        ordering = ['display_order', 'question_text']
        verbose_name_plural = 'Sales Feedback Questions'


class MaterialTransferDetail(models.Model):
    """Reference: 'Material Transfer Details' -- in/out warehouse movement
    log for a vehicle by chassis/engine/register number."""
    class Status(models.TextChoices):
        IN  = 'in',  'In'
        OUT = 'out', 'Out'

    warehouse = models.ForeignKey(Warehouse, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    item = models.CharField(max_length=200, blank=True)
    register_number = models.CharField(max_length=100, blank=True, verbose_name='Register Number')
    service_book_number = models.CharField(max_length=100, blank=True, verbose_name='Service Book Number')
    chasis_number = models.CharField(max_length=100, blank=True, verbose_name='Chasis Number')
    engine_number = models.CharField(max_length=100, blank=True, verbose_name='Engine Number')
    status = models.CharField(max_length=3, choices=Status.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.chasis_number or self.register_number} — {self.get_status_display() if self.status else '—'}"


def _vehicle_child_str(self):
    return f"{self.vehicle_name or self.model} — {self.chasis_number}"


class OpeningStockVehicleChild(models.Model):
    """Reference: 'Opening Stock Vehicle Child' -- one row per vehicle in an
    opening-stock import, no standalone parent Table field found in the
    extracted spec (kept standalone rather than guessing a header shape)."""
    vehicle_name = models.ForeignKey('customers.BikeModel', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    chasis_number = models.CharField(max_length=100, blank=True, verbose_name='Chasis Number')
    color = models.CharField(max_length=50, blank=True)
    service_book_no = models.CharField(max_length=100, blank=True, verbose_name='Service Book No')
    model = models.CharField(max_length=200, blank=True)
    engine_number = models.CharField(max_length=100, blank=True, verbose_name='Engine Number')
    color_code = models.CharField(max_length=50, blank=True, verbose_name='Color Code')
    sub_group = models.CharField(max_length=100, blank=True, verbose_name='Sub Group')
    created_at = models.DateTimeField(auto_now_add=True)

    __str__ = _vehicle_child_str


class VehicleNumberChild(models.Model):
    """Reference: 'Vehicle Number Child' -- same shape as OpeningStockVehicleChild
    above but a distinct reference doctype."""
    vehicle_name = models.ForeignKey('customers.BikeModel', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    chasis_number = models.CharField(max_length=100, blank=True, verbose_name='Chasis Number')
    color = models.CharField(max_length=50, blank=True)
    service_book_no = models.CharField(max_length=100, blank=True, verbose_name='Service Book No')
    model = models.CharField(max_length=200, blank=True)
    engine_number = models.CharField(max_length=100, blank=True, verbose_name='Engine Number')
    color_code = models.CharField(max_length=50, blank=True, verbose_name='Color Code')
    sub_group = models.CharField(max_length=100, blank=True, verbose_name='Sub Group')
    created_at = models.DateTimeField(auto_now_add=True)

    __str__ = _vehicle_child_str


class SupplierNamesChild(models.Model):
    """Reference: 'Supplier Names Child' -- generic Supplier-link child row,
    no confirmed parent Table field in the extracted spec."""
    supplier = models.ForeignKey('Supplier', on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.supplier)


class WorkshopVoucherCreation(models.Model):
    """Reference: 'Workshop Voucher Creation' -- cash/ledger voucher tied to
    a Job Card."""
    receipt_date = models.DateField(null=True, blank=True)
    jobcard = models.ForeignKey('service.JobCard', on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='workshop_vouchers', verbose_name='JobCard No')
    voucher_type = models.CharField(max_length=100, blank=True)
    receipt_no = models.CharField(max_length=100, blank=True, verbose_name='Receipt No')
    customer_name = models.CharField(max_length=200, blank=True, verbose_name='Customer')
    register_no = models.CharField(max_length=100, blank=True, verbose_name='Register No')
    type = models.CharField(max_length=100, blank=True)
    ledger_name = models.CharField(max_length=200, blank=True, verbose_name='Leger Name')
    cash_or_bank = models.CharField(max_length=100, blank=True, verbose_name='Cash')
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"WORK-VOUCH-{self.pk} — {self.customer_name}"

    class Meta:
        ordering = ['-created_at']


class JobCardPreServiceTopic(models.Model):
    """Reference: 'Job Card Creation Pre Service Topics' -- pre-service
    checklist topic catalog for new-vehicle Job Cards."""
    topic = models.CharField(max_length=200, unique=True, verbose_name='Parent')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.topic


class UsedVehicleJobCardPreServiceTopic(models.Model):
    """Reference: 'Used Vehicle Job Card Creation Pre Service Topics' --
    same shape as JobCardPreServiceTopic above, for the used-vehicle Job Card flow."""
    topic = models.CharField(max_length=200, unique=True, verbose_name='Parent')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.topic


class JobCardParentCondition(models.Model):
    """Reference: 'Job Card Parent  Conditions' -- links a pre-service topic
    to its condition text. The reference's 'child_data' Link target ('Job
    Card Creation Pre Service Child Items') has no field table anywhere in
    the extracted spec (not part of the 87-item Tier 9 backlog at all) --
    not modeled here, the condition text alone captures the practical value."""
    topic = models.ForeignKey(JobCardPreServiceTopic, on_delete=models.CASCADE, related_name='conditions')
    condition_text = models.CharField(max_length=255, blank=True, verbose_name='Conditions')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.topic} — {self.condition_text}"


class DealerPriceListItem(models.Model):
    """Reference's 'dealer_price_table' child on Dealer Price List -- the
    live per-component price breakdown that superseded the doctype's hidden
    legacy Int columns (see DealerPriceList's docstring for why those are
    deliberately not modelled). Tier 9b round 16."""
    price_list  = models.ForeignKey(DealerPriceList, on_delete=models.CASCADE, related_name='dealer_price_table')
    component   = models.CharField(max_length=100, verbose_name='Type')
    amount      = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.price_list} | {self.component} — Rs.{self.amount}"

    class Meta:
        verbose_name_plural = 'Dealer Price List Items'


class Brand(models.Model):
    """Reference: 'Brand'. Stored as free text on SparesItem.brand and
    BikeModel.brand today; this master is the controlled vocabulary those
    fields choose from. See spares/test_inventory_primitives.py for why the
    columns were not converted to foreign keys.
    """
    brand_name = models.CharField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.brand_name

    class Meta:
        ordering = ['brand_name']


class UOM(models.Model):
    """Reference: 'UOM (Unit of Measure)'."""
    uom_name = models.CharField(max_length=100, unique=True)
    # `Nos` cannot be issued as 2.5. Without this a UOM master is only a label.
    must_be_whole_number = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.uom_name

    class Meta:
        ordering = ['uom_name']
        verbose_name = 'UOM'
        verbose_name_plural = 'UOMs'
