from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import (DocStatusMixin, PaymentCollectionMixin,
                             SupplierPaymentMixin)


class RTORegistration(models.Model):
    class RegistrationStatus(models.TextChoices):
        PENDING    = 'pending',    'Pending'
        SUBMITTED  = 'submitted',  'Submitted'
        REGISTERED = 'registered', 'Registered'

    sales_order         = models.OneToOneField(
        'sales.VehicleSalesOrder',
        on_delete=models.PROTECT,
        related_name='rto_registration'
    )
    form20_number       = models.CharField(max_length=100, blank=True, null=True)
    registration_number = models.CharField(max_length=100, blank=True, null=True)
    rto_charges         = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    registration_status = models.CharField(
        max_length=20,
        choices=RegistrationStatus.choices,
        default=RegistrationStatus.PENDING
    )
    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RTO Registrations'

    def __str__(self):
        return f"RTO-{self.pk} | {self.registration_number or 'Pending'}"


class NumberPlateOrder(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ORDERED = 'ordered', 'Ordered'
        ISSUED  = 'issued',  'Issued'

    rto          = models.OneToOneField(
        RTORegistration,
        on_delete=models.PROTECT,
        related_name='number_plate_order'
    )
    plate_number = models.CharField(max_length=50, blank=True, null=True)
    vendor_name  = models.CharField(max_length=100, blank=True, null=True)
    issue_date   = models.DateField(blank=True, null=True)
    status       = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Number Plate Orders'

    def __str__(self):
        return f"PLATE-{self.pk} | {self.plate_number or 'Unassigned'}"


class RCBook(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        CREATED = 'created', 'Created'
        ISSUED  = 'issued',  'Issued to Customer'

    rto_registration = models.OneToOneField(
        RTORegistration,
        on_delete=models.CASCADE,
        related_name='rc_book'
    )
    rc_number     = models.CharField(max_length=100, blank=True)
    issue_date    = models.DateField(null=True, blank=True)
    issued_to     = models.CharField(max_length=200, blank=True)
    # GAP 29 — HP endorsement on RC
    hp_endorsed   = models.BooleanField(default=False)
    hp_bank_name  = models.CharField(max_length=200, blank=True)
    status     = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    notes      = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RC Books'

    def __str__(self):
        return f"RC-{self.pk} | {self.rc_number or 'Pending'}"


# ---------------------------------------------------------------------------
# GAP 19 — RegPay (Registration Payment)
# ---------------------------------------------------------------------------

class RegPayment(models.Model):
    rto_registration = models.ForeignKey(
        RTORegistration, on_delete=models.CASCADE, related_name='reg_payments'
    )
    payment_type   = models.CharField(max_length=100)
    amount         = models.DecimalField(max_digits=10, decimal_places=2)
    receipt_number = models.CharField(max_length=100, blank=True)
    payment_date   = models.DateField()
    notes          = models.TextField(blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date']

    def __str__(self):
        return f"RegPay-{self.pk} | Rs.{self.amount}"


# ---------------------------------------------------------------------------
# GAP 20 — RTO Income
# ---------------------------------------------------------------------------

class RTOIncome(models.Model):
    rto_registration = models.ForeignKey(
        RTORegistration, on_delete=models.CASCADE, related_name='income_entries'
    )
    income_type     = models.CharField(max_length=100)
    amount          = models.DecimalField(max_digits=10, decimal_places=2)
    collected_from  = models.CharField(max_length=200, blank=True)
    date            = models.DateField()
    notes           = models.TextField(blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date']

    def __str__(self):
        return f"RTOIncome-{self.pk} | Rs.{self.amount}"


# ---------------------------------------------------------------------------
# Phase 6 — New-vehicle RTO masters
# ---------------------------------------------------------------------------

class RegistrationArea(models.Model):
    name       = models.CharField(max_length=200, unique=True)
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Registration Areas'


class RegPayBaseAmount(models.Model):
    """Reference: 'RegPay Base Amount' -- government registration-fee base
    amount per vehicle model, driving RegpayCreation's fee calculation."""
    vehicle    = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='regpay_base_amounts')
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.vehicle} — Rs.{self.amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RegPay Base Amounts'


class RegisterNumberMaster(models.Model):
    """Reference: 'Register Number Master' -- pool of RTO-issued registration
    numbers available for assignment via RegistrationNoCreation."""
    register_number = models.CharField(max_length=50, unique=True)
    is_used         = models.BooleanField(default=False)
    created_at      = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.register_number

    class Meta:
        ordering = ['register_number']
        verbose_name_plural = 'Register Number Master'


# ---------------------------------------------------------------------------
# RC Hand Over -- new-vehicle pre-delivery RC/NOC/T.O./HP-endorsement checklist
# ---------------------------------------------------------------------------

class RCHandOver(DocStatusMixin, models.Model):
    class YesNo(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    sales_order      = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='rc_hand_overs')
    rc_book_received = models.CharField(max_length=5, choices=YesNo.choices, blank=True)
    noc              = models.CharField(max_length=5, choices=YesNo.choices, blank=True)
    # Reference spec: 3-state Select (blank/Yes/No), same as rc_book_received/noc above --
    # a plain BooleanField can never be made "required" in a ModelForm (Django always forces
    # required=False for BooleanField, since an unchecked checkbox posts nothing), so it had
    # no way to distinguish "not yet answered" from "answered No". Converted to match.
    vehicle_received = models.CharField(max_length=5, choices=YesNo.choices, blank=True)
    year_of_make     = models.PositiveIntegerField(null=True, blank=True)
    hp_endorsement   = models.BooleanField(default=False)
    to_received      = models.BooleanField(default=False, verbose_name='T.O. Received')
    rc_book_number   = models.CharField(max_length=100, blank=True, help_text="Only meaningful when RC Book Received = Yes")
    created_at       = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (RC Hand Over.before_save): "RC Book Received Yes and RC Book
        # Number Need Before Save the Form" -- a handover recorded as received
        # with no book number is an untraceable record. NOC is the same shape.
        from django.core.exceptions import ValidationError
        errors = {}
        if self.rc_book_received == 'yes' and not self.rc_book_number:
            errors['rc_book_number'] = 'RC book number is required when the RC book is received.'
        if errors:
            raise ValidationError(errors)

    def submit(self, user):
        """Record the handover on the order, so the order itself can answer
        whether the customer has their RC book."""
        from django.db import transaction
        with transaction.atomic():
            super().submit(user)
            self._apply_order_rc_state()

    def cancel(self, user):
        """Reference (before_cancel -> cancel_rc_hand_over): revert the order's
        RC state."""
        from django.db import transaction
        with transaction.atomic():
            super().cancel(user)
            self._apply_order_rc_state()

    def _apply_order_rc_state(self):
        """Derived from whatever submitted handovers still stand, rather than
        toggled. An amended handover leaves a cancelled one behind, and toggling
        would let cancelling the old record wipe state the live one asserts.
        """
        from sales.models import VehicleSalesOrder

        live = (RCHandOver.objects
                .filter(sales_order_id=self.sales_order_id,
                        docstatus=RCHandOver.DocStatus.SUBMITTED,
                        rc_book_received=RCHandOver.YesNo.YES)
                .order_by('-pk')
                .first())
        VehicleSalesOrder.objects.filter(pk=self.sales_order_id).update(
            rc_handed_over=live is not None,
            rc_book_number=(live.rc_book_number if live else ''),
        )

    def __str__(self):
        return f"RCH-{self.pk} | {self.sales_order}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RC Hand Overs'


# ---------------------------------------------------------------------------
# Form 20 + Registration No -- stage documents feeding RTORegistration's
# form20_number/registration_number snapshot fields.
# ---------------------------------------------------------------------------

class Form20Creation(DocStatusMixin, models.Model):
    """Header of a Form 20 Creation BATCH -- reference's 'Form 20 Creation'
    is a header-plus-multi-row 'Form 20 Party' child table covering several
    vehicles from the same Registration Area in one document, the same
    shape RTOPayment/RegpayCreation were restructured to match in Phase 9a.
    Restructured 2026-07-29 from the original one-row-per-vehicle shape
    (see Form20CreationItem, the old per-vehicle model, below) -- existing
    rows migrated 1 header : 1 item, so no data was lost."""
    registration_area = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='form20_creations')
    created_at         = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"FORM20-{self.pk}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Form 20 Creations'


class Form20CreationItem(models.Model):
    """Reference: 'Form 20 Party' child row -- one vehicle per row within a
    single Form20Creation batch."""
    form20         = models.ForeignKey(Form20Creation, on_delete=models.CASCADE, related_name='items')
    sales_order    = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='form20_creations')
    engine_no      = models.CharField(max_length=100, blank=True)
    frame_no       = models.CharField(max_length=100, blank=True)
    application_no = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.form20} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Form 20 Creation Items'


class RegistrationNoCreation(DocStatusMixin, models.Model):
    """Header of a Registration No Creation BATCH -- reference's
    'Registration No Creation' is a header-plus-multi-row 'Registration No
    Party' child table, same restructure as Form20Creation above."""
    registration_area = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='registration_no_creations')
    created_at         = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"REGNO-{self.pk}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Registration No Creations'


class RegistrationNoCreationItem(models.Model):
    """Reference: 'Registration No Party' child row -- one vehicle per row
    within a single RegistrationNoCreation batch."""
    class Status(models.TextChoices):
        OPEN   = 'open',   'Open'
        CLOSED = 'closed', 'Closed'

    regno_creation = models.ForeignKey(RegistrationNoCreation, on_delete=models.CASCADE, related_name='items')
    sales_order    = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='registration_no_creations')
    form20         = models.ForeignKey(Form20Creation, on_delete=models.SET_NULL, null=True, blank=True, related_name='registration_no_creation_items')
    reg_no         = models.CharField(max_length=50, blank=True, verbose_name='Vehicle No')
    frame_no       = models.CharField(max_length=100, blank=True)
    engine_no      = models.CharField(max_length=100, blank=True)
    status         = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    remark         = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.regno_creation} | {self.reg_no or self.sales_order}"

    class Meta:
        verbose_name_plural = 'Registration No Creation Items'


@receiver(post_save, sender=Form20Creation)
def on_form20_submitted(sender, instance, **kwargs):
    if instance.docstatus != Form20Creation.DocStatus.SUBMITTED:
        return
    rto = RTORegistration.objects.filter(sales_order=instance.sales_order).first()
    if rto and rto.form20_number != instance.application_no:
        rto.form20_number = instance.application_no
        rto.save(update_fields=['form20_number'])


@receiver(post_save, sender=RegistrationNoCreation)
def on_registration_no_submitted(sender, instance, **kwargs):
    if instance.docstatus != RegistrationNoCreation.DocStatus.SUBMITTED:
        return
    rto = RTORegistration.objects.filter(sales_order=instance.sales_order).first()
    if rto and rto.registration_number != instance.reg_no:
        rto.registration_number = instance.reg_no
        rto.save(update_fields=['registration_number'])


# ---------------------------------------------------------------------------
# RTOPayment -- collapses reference's 'RTO Income Creation' + 'RTO Expenses
# Creation' (near-identical shape, differing only by money-flow direction).
# ---------------------------------------------------------------------------

class RTOPayment(DocStatusMixin, SupplierPaymentMixin, models.Model):
    # RTO Expenses Creation pays an agent -- money OUT, so the payables mixin
    # rather than the collection one. Netting the two directions together would
    # hide both balances. `pending_amount` is derived from submitted supplier
    # payments allocated to this document instead of being typed.
    payment_total_field = 'total_amount'
    """Reference: 'RTO Income Creation' + 'RTO Expenses Creation' -- both are
    header-plus-multi-row-party BATCH documents (one payment run can cover
    several vehicles at once), confirmed live against the reference server's
    'RTO Income Party'/'RTO Expense Party' child tables. Phase 6 originally
    built this as one-row-per-vehicle; Phase 9a restructures it into a real
    header + RTOPaymentItem child table to match."""
    class Direction(models.TextChoices):
        INCOME  = 'income',  'Income (from Customer)'
        EXPENSE = 'expense', 'Expense (to Agent)'

    class PayType(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    class AgentType(models.TextChoices):
        PAYMENT_TO_AGENT = 'payment_to_agent', 'Payment to Agent'
        SUB_DEALER       = 'sub_dealer_rto',   'RTO done by Sub Dealer'

    class PaymentStatus(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID   = 'paid',   'Paid'

    direction      = models.CharField(max_length=10, choices=Direction.choices)
    entry_date     = models.DateField(null=True, blank=True, verbose_name='Date')
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    invoice_no     = models.CharField(max_length=100, blank=True)
    pay_mode       = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pending_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    pay_type       = models.CharField(max_length=10, choices=PayType.choices, blank=True)
    cash_account   = models.CharField(max_length=200, blank=True)
    bank_name      = models.CharField(max_length=200, blank=True)
    agent_type     = models.CharField(max_length=20, choices=AgentType.choices, blank=True, help_text='Expense direction only')
    agent          = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='rto_payments')
    reference_no   = models.CharField(max_length=100, blank=True)
    reference_date = models.DateField(null=True, blank=True)
    total_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, help_text='Sum of item row totals')
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    created_at     = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (RTO Income Creation.before_save): pay type is mandatory
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.pay_type:
            errors['pay_type'] = 'Please select pay type.'
        # RTO Expenses Creation.before_save adds "Please Select Payment Mode";
        # both RTO forms are this one model, so both rules live here.
        if not self.pay_mode_id:
            errors['pay_mode'] = 'Please select payment mode.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"RTOPAY-{self.pk} | {self.get_direction_display()} — Rs.{self.total_amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RTO Payments'


class RTOPaymentItem(models.Model):
    """Reference: 'RTO Income Party' / 'RTO Expense Party' child row -- one
    vehicle/customer per row within a single RTOPayment batch."""
    payment        = models.ForeignKey(RTOPayment, on_delete=models.CASCADE, related_name='items')
    sales_order    = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='rto_payment_items')
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='rto_payment_items')
    flag_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    fine_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    license_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def save(self, *args, **kwargs):
        self.total_amount = (self.flag_amount or 0) + (self.fine_amount or 0) + (self.license_amount or 0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.payment} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'RTO Payment Items'


class RegpayCreation(DocStatusMixin, PaymentCollectionMixin, models.Model):
    # Revenue bridge (behaviour parity): the reference raises a Sales Invoice
    # for this document on submit. See billing.post_source_revenue.
    invoice = models.ForeignKey(
        'billing.Invoice', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )

    """Reference: 'Regpay Creation' -- header-plus-multi-row-party BATCH
    document ('Reg Pay Party' child table), confirmed live. Phase 6 originally
    built this as one-row-per-vehicle with vehicle_type on the header; Phase
    9a restructures it into a real header + RegpayCreationItem child table,
    moving vehicle_type onto each row per the reference's actual placement."""
    class PayType(models.TextChoices):
        CASH       = 'cash',       'Cash'
        BANK       = 'bank',       'Bank'
        ADJUSTMENT = 'adjustment', 'Adjustment'

    registration_area   = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='regpay_creations')
    branch               = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    supplier            = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='regpay_creations')
    # Tier 9b main-nav findings: reference marks pay_from_account/pay_to_account/
    # pay_mode mandatory (reference_erp_spec/18_Sales_Form.md:10018-10047) -- this
    # doctype had no payment-execution fields at all before, only the batch/party
    # totals. Added additively (nullable) since real dev-DB rows already exist.
    payment_date    = models.DateField(null=True, blank=True, verbose_name='Date')
    pay_from_account = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_to_account   = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_mode         = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_type         = models.CharField(max_length=10, choices=PayType.choices, blank=True, verbose_name='Type')
    bank_name        = models.CharField(max_length=200, blank=True)
    invoice_no       = models.CharField(max_length=100, blank=True)
    reference_no     = models.CharField(max_length=100, blank=True, verbose_name='Reference No (Transfer No)')
    reference_date   = models.DateField(null=True, blank=True)
    transaction_charges = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total_amount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, help_text='Sum of item row amounts')
    pending_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_status      = models.CharField(
        max_length=20,
        choices=[('unpaid', 'Unpaid'), ('paid', 'Paid')],
        default='unpaid',
    )
    created_at            = models.DateTimeField(auto_now_add=True)

    def submit(self, user):
        # Reference raises a Sales Invoice for this document on submit
        # (see billing.post_source_revenue). Posted after super() so a
        # rejected submit never recognises revenue.
        super().submit(user)
        from billing.models import post_source_revenue
        post_source_revenue(self, 'RP-INV', self.total_amount, customer=None)

    def clean(self):
        # Reference (Regpay Creation.before_save): both payment fields are mandatory
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.pay_type:
            errors['pay_type'] = 'Please select payment type.'
        if not self.pay_mode_id:
            errors['pay_mode'] = 'Please select payment mode.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"REGPAY-{self.pk}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Regpay Creations'


class RegpayCreationItem(models.Model):
    """Reference: 'Reg Pay Party' child row -- one vehicle/customer per row
    within a single Regpay Creation batch."""
    regpay               = models.ForeignKey(RegpayCreation, on_delete=models.CASCADE, related_name='items')
    sales_order          = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='regpay_creation_items')
    vehicle_type         = models.ForeignKey(RegPayBaseAmount, on_delete=models.PROTECT, related_name='regpay_creation_items', verbose_name='Vehicle Type (Base Amount)')
    profit               = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    amount_from_customer = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    amount               = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def save(self, *args, **kwargs):
        self.amount = (self.profit or 0) + (self.amount_from_customer or 0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.regpay} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Regpay Creation Items'


# ---------------------------------------------------------------------------
# Number Plate 3-stage flow: Order -> Receipt/Payment -> Issue
# ---------------------------------------------------------------------------

class NumberOrderEntryCreation(DocStatusMixin, models.Model):
    sales_order      = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='number_order_entries')
    agent            = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='number_order_entries')
    branch           = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    registration_area = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='number_order_entries')
    entry_date       = models.DateField(null=True, blank=True, verbose_name='Date')
    registration_no  = models.ForeignKey('rto.RegistrationNoCreation', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    application_type = models.CharField(max_length=20, default='NB')
    chassis_no       = models.CharField(max_length=100, blank=True)
    engine_no        = models.CharField(max_length=100, blank=True)
    re_order         = models.BooleanField(default=False)
    created_at       = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"NUMORD-{self.pk} | {self.sales_order}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Number Order Entry Creations'


class NumberReceiptEntryCreation(DocStatusMixin, PaymentCollectionMixin, models.Model):
    class PaymentType(models.TextChoices):
        CASH = 'cash', 'Cash'

    order_entry  = models.ForeignKey(NumberOrderEntryCreation, on_delete=models.PROTECT, related_name='receipt_entries')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    agent        = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='number_receipt_entries')
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    # payment-execution fields, same gap class already fixed on RegpayCreation.
    entry_date        = models.DateField(null=True, blank=True, verbose_name='Date')
    pay_from_account  = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_mode          = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    registration_area = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='number_receipt_entries')
    invoice_no        = models.CharField(max_length=100, blank=True)
    pending_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_status    = models.CharField(
        max_length=20, choices=[('unpaid', 'Unpaid'), ('paid', 'Paid')], default='unpaid',
    )
    payment_type = models.CharField(max_length=10, choices=PaymentType.choices, blank=True)
    rate         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    cgst_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    sgst_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    igst_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    total        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (Number Receipt Entry Creation.before_save): refuse a
        # zero-total form and require a payment type. `total` is derived in
        # save(), so this reads the stored value rather than recomputing.
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.total or self.total == 0:
            errors['total'] = "Couldn't save a zero total amount form."
        if not self.payment_type:
            errors['payment_type'] = 'Please select payment type.'
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # GST used to be a hardcoded cgst=9/sgst=9 (18% flat) baked into the
        # old field defaults, with no awareness of CompanySettings or
        # interstate customers. Delegate to billing.split_gst() so RTO gets
        # the same company-configured-rate + IGST behaviour as every other
        # tax-bearing module.
        from decimal import Decimal
        from accounts.models import CompanySettings
        from billing.models import split_gst

        rate = self.rate or Decimal('0')
        company_settings = CompanySettings.get_instance()
        gst_rate = (company_settings.cgst_rate or Decimal('0')) + (company_settings.sgst_rate or Decimal('0'))
        gst_amount = (rate * gst_rate / Decimal('100')).quantize(Decimal('0.01'))

        customer = None
        if self.order_entry_id and self.order_entry.sales_order_id:
            customer = self.order_entry.sales_order.customer

        cgst_amt, sgst_amt, igst_amt = split_gst(gst_amount, customer=customer)
        self.cgst_amount = cgst_amt
        self.sgst_amount = sgst_amt
        self.igst_amount = igst_amt
        self.total = rate + cgst_amt + sgst_amt + igst_amt
        super().save(*args, **kwargs)

    def __str__(self):
        return f"NUMREC-{self.pk} | {self.order_entry}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Number Receipt Entry Creations'


class NumberPlateIssue(DocStatusMixin, models.Model):
    class IssueType(models.TextChoices):
        CUSTOMER   = 'customer',   'Issue to Customer'
        SUB_DEALER = 'sub_dealer', 'Issue to Sub Dealers'
        BRANCH     = 'branch',     'Issue to Branch'

    receipt_entry       = models.ForeignKey(NumberReceiptEntryCreation, on_delete=models.PROTECT, related_name='plate_issues')
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md).
    # NOTE: `branch` here is the branch that OWNS this document, deliberately
    # distinct from transfer_to_branch below (the destination when issue_type
    # is BRANCH) -- two different concepts the reference also keeps separate.
    issue_date          = models.DateField(null=True, blank=True)
    branch              = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    number_plate_count  = models.IntegerField(default=0, blank=True)
    number_plate_fitting_charges = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    cash_account        = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    issue_type          = models.CharField(max_length=20, choices=IssueType.choices, default=IssueType.CUSTOMER)
    sub_dealer_name      = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues_as_sub_dealer', help_text='Only when Issue Type = Sub Dealer')
    transfer_to_branch   = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues', help_text='Only when Issue Type = Branch')
    is_frame            = models.BooleanField(default=False, verbose_name='Is Frame (spares-stock-backed physical plate)')
    frame               = models.ForeignKey('spares.SparesItem', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues')
    warehouse           = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues')
    rack                = models.ForeignKey('masters.Rack', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues')
    bin                 = models.ForeignKey('masters.Bin', on_delete=models.SET_NULL, null=True, blank=True, related_name='number_plate_issues')
    frame_amount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at          = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (Number Plate Issue.before_save): "Frame Amount Should be
        # Greater than Zero". Conditional, not absolute -- it only applies when
        # the issue is actually frame-backed.
        from django.core.exceptions import ValidationError
        if self.is_frame and (not self.frame_amount or self.frame_amount <= 0):
            raise ValidationError(
                {'frame_amount': 'Frame amount should be greater than zero.'}
            )

    @property
    def collected_amount(self):
        return (self.number_plate_fitting_charges or 0) + (self.frame_amount or 0)

    def submit(self, user):
        from django.db import transaction
        with transaction.atomic():
            super().submit(user)
            self.post_journal_entry(user)
            self._apply_register_number_state()

    def cancel(self, user):
        from django.db import transaction
        with transaction.atomic():
            super().cancel(user)
            self._apply_register_number_state()

    def _apply_register_number_state(self):
        """Reference (`number_plate_update`): mark the issued number used in the
        register-number pool.

        Django created the pool entry from Number Receipt Entry Creation and
        never updated it again, so a number could be issued to a customer and
        still read as available -- the next operator could hand the same number
        to somebody else.

        Derived from whatever submitted issues still stand, not toggled: two
        documents can name the same number (an amendment leaves a cancelled one
        behind), and toggling would let cancelling the old one free a number the
        live one still holds.

        A number that is not in the pool is ignored rather than created. The pool
        is what the RTO allotted us; inventing entries would turn it into a
        record of what was typed.
        """
        numbers = [n for n in self.items.values_list('register_no', flat=True) if n]
        for number in set(numbers):
            still_issued = NumberPlateIssueItem.objects.filter(
                register_no=number,
                issue__docstatus=NumberPlateIssue.DocStatus.SUBMITTED,
            ).exists()
            RegisterNumberMaster.objects.filter(register_number=number).update(
                is_used=still_issued)

    def post_journal_entry(self, user=None):
        """Reference: `create_payment_entry_for_number_plate_issue` on submit.

        The plate and its fitting are paid for at the counter when the plate is
        issued, so this is a cash receipt: Dr Cash / Cr Sales Revenue for the
        fitting charges plus the frame. A free issue (both zero) posts nothing.
        """
        from billing.models import post_gl_entry
        return post_gl_entry(
            self, 'rto.NumberPlateIssue', 'Cash', 'Sales Revenue', self.collected_amount,
            f'Auto-posted on submit: Number Plate Issue {self.pk}',
            entry_date=self.issue_date, user=user,
        )

    def __str__(self):
        return f"NUMISS-{self.pk} | {self.receipt_entry}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Number Plate Issues'


class NumberReceiptEntryItem(models.Model):
    """Reference's 'party' child table on Number Receipt Entry Creation --
    one vehicle/customer per row within a single receipt batch, same
    header+child batch shape as RegpayCreationItem/RTOPaymentItem."""
    receipt_entry = models.ForeignKey(NumberReceiptEntryCreation, on_delete=models.CASCADE, related_name='items')
    sales_order   = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='number_receipt_items')
    party_name    = models.CharField(max_length=200, blank=True)
    number_plate  = models.CharField(max_length=50, blank=True, verbose_name='Number Plate')
    rate          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    cgst          = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True, verbose_name='CGST %')
    sgst          = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True, verbose_name='SGST %')
    cgst_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    sgst_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    amount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def save(self, *args, **kwargs):
        from decimal import Decimal
        # `amount` is the net line value and `total` carries the tax, which is
        # the convention static/js/erp-calc.js computes on screen. Folding tax
        # into `amount` here would make the live figure disagree with the saved
        # one the moment the row is entered.
        #
        # Only derive when a rate is given: rows created before these fields
        # existed pass a flat `amount` and no rate, and recomputing over those
        # would zero real receipts.
        if self.rate:
            self.amount = self.rate
            self.cgst_amount = (self.amount * (self.cgst or Decimal('0')) / Decimal('100')).quantize(Decimal('0.01'))
            self.sgst_amount = (self.amount * (self.sgst or Decimal('0')) / Decimal('100')).quantize(Decimal('0.01'))
            self.total = self.amount + self.cgst_amount + self.sgst_amount
        elif not self.total:
            self.total = self.amount
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.receipt_entry} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Number Receipt Entry Items'


class NumberPlateIssueItem(models.Model):
    """Reference's 'party' child table on Number Plate Issue -- one
    vehicle/customer per row within a single issue batch."""
    issue        = models.ForeignKey(NumberPlateIssue, on_delete=models.CASCADE, related_name='items')
    sales_order  = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='number_plate_issue_items')
    party_name   = models.CharField(max_length=200, blank=True)
    register_no  = models.CharField(max_length=50, blank=True)
    amount       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def clean(self):
        """Reference (Number Plate Issue.order_form_id): one party per batch.

        Ranged over `sales_order` rather than the reference's order_form_id --
        that is the identity our rows carry, and it is the stronger key: two rows
        naming the same order are a duplicate whichever order form they quote.

        Excludes self, so editing a saved row is not reported as its own
        duplicate.
        """
        from django.core.exceptions import ValidationError

        if not self.issue_id or not self.sales_order_id:
            return
        clash = NumberPlateIssueItem.objects.filter(
            issue_id=self.issue_id, sales_order_id=self.sales_order_id
        ).exclude(pk=self.pk).exists()
        if clash:
            raise ValidationError({
                'sales_order': 'This order is already on this number plate issue. '
                               'Remove the duplicate row, or issue the second plate '
                               'on its own document.'
            })

    def __str__(self):
        return f"{self.issue} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Number Plate Issue Items'


# ---------------------------------------------------------------------------
# RC Book Creation / Issue -- split of the existing flat RCBook model into
# the reference's two real lifecycle stages.
# ---------------------------------------------------------------------------

class RCBookCreation(DocStatusMixin, models.Model):
    rto_registration  = models.ForeignKey(RTORegistration, on_delete=models.PROTECT, related_name='rc_book_creations')
    agent             = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_creations')
    registration_area = models.ForeignKey(RegistrationArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_creations')
    post_by_rto       = models.BooleanField(default=False)
    rc_number         = models.CharField(max_length=100, blank=True, verbose_name='Vehicle Number')
    created_at        = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"RCBC-{self.pk} | {self.rto_registration}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RC Book Creations'


class RCBookIssue(DocStatusMixin, models.Model):
    class IssueType(models.TextChoices):
        CUSTOMER   = 'customer',   'Issue to Customer'
        BRANCH     = 'branch',     'Issue to Branch'
        SUB_DEALER = 'sub_dealer', 'Issue to Sub Dealers'

    rc_book_creation = models.ForeignKey(RCBookCreation, on_delete=models.PROTECT, related_name='issues', null=True, blank=True)
    issue_type       = models.CharField(max_length=20, choices=IssueType.choices, default=IssueType.CUSTOMER)
    from_branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_issues_from')
    to_branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_issues_to')
    sub_dealer_name   = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_issues')
    created_at        = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"RCBI-{self.pk} | {self.rc_book_creation}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'RC Book Issues'


class RCBookIssueItem(models.Model):
    """Collapses the reference's 'RC Issue Child' / 'Ex RC Issue Child' (two
    near-identical item tables differing only by an exchange-vehicle FK) into
    one child model with a nullable exchange_vehicle FK."""
    rc_book_issue     = models.ForeignKey(RCBookIssue, on_delete=models.CASCADE, related_name='items')
    exchange_vehicle  = models.ForeignKey('sales.ExchangeVehicle', on_delete=models.SET_NULL, null=True, blank=True, related_name='rc_book_issue_items')
    vehicle_number    = models.CharField(max_length=50, blank=True)
    party_name        = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"{self.vehicle_number} — {self.party_name}"

    class Meta:
        verbose_name_plural = 'RC Book Issue Items'


class NumberOrderEntryItem(models.Model):
    """Reference's 'party' child table on Number Order Entry Creation -- one
    vehicle/customer per row within a single order batch, same header+child
    shape as NumberReceiptEntryItem. Tier 9b round 16."""
    order_entry = models.ForeignKey(NumberOrderEntryCreation, on_delete=models.CASCADE, related_name='items')
    sales_order = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='number_order_items')
    party_name  = models.CharField(max_length=200, blank=True)
    chassis_no  = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.order_entry} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Number Order Entry Items'
