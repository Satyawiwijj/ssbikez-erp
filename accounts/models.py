from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class DocStatusMixin(models.Model):
    """
    Frappe-style draft/submitted/cancelled lifecycle for documents that need
    it (Sales Order, Delivery, Invoice, ...). Submitted documents are locked
    for editing; cancelling opens the door to an amended (new draft) copy
    that carries an `amended_from` trail back to the cancelled original.
    """
    class DocStatus(models.IntegerChoices):
        DRAFT     = 0, 'Draft'
        SUBMITTED = 1, 'Submitted'
        CANCELLED = 2, 'Cancelled'

    docstatus = models.PositiveSmallIntegerField(
        choices=DocStatus.choices, default=DocStatus.DRAFT, db_index=True
    )
    amended_from = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='amendments'
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+'
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+'
    )

    class Meta:
        abstract = True

    @property
    def is_draft(self):
        return self.docstatus == self.DocStatus.DRAFT

    @property
    def is_submitted(self):
        return self.docstatus == self.DocStatus.SUBMITTED

    @property
    def is_cancelled(self):
        return self.docstatus == self.DocStatus.CANCELLED

    def submit(self, user):
        from django.utils import timezone
        if self.docstatus != self.DocStatus.DRAFT:
            raise ValueError('Only a Draft document can be submitted.')
        self.docstatus = self.DocStatus.SUBMITTED
        self.submitted_at = timezone.now()
        self.submitted_by = user
        self.save()

    def cancel(self, user):
        from django.utils import timezone
        if self.docstatus != self.DocStatus.SUBMITTED:
            raise ValueError('Only a Submitted document can be cancelled.')
        self.docstatus = self.DocStatus.CANCELLED
        self.cancelled_at = timezone.now()
        self.cancelled_by = user
        self.save()

    # Subclasses with an auto-generated unique "number" field (e.g. order_number,
    # populated only `if not self.<field>` in save()) should set this so the
    # amended copy gets a fresh number instead of colliding with the original.
    _amend_reset_number_field = None

    def amend(self):
        """Create and return a new Draft copy linked back via amended_from."""
        import copy
        if self.docstatus != self.DocStatus.CANCELLED:
            raise ValueError('Only a Cancelled document can be amended.')
        new = copy.copy(self)
        new.pk = None
        new.id = None
        new._state.adding = True
        new.docstatus = self.DocStatus.DRAFT
        new.amended_from = self
        new.submitted_at = new.submitted_by = None
        new.cancelled_at = new.cancelled_by = None
        if self._amend_reset_number_field:
            setattr(new, self._amend_reset_number_field, '')
        new.save()
        return new


class PaymentCollectionMixin(models.Model):
    """Lets a non-invoice document have payments collected against it.

    The reference ERP puts a "Make Payment" button on eight documents that are
    not invoices. Before this, `billing.Payment` could only attach to an
    Invoice, so those documents carried a `pending_amount` that an operator
    typed by hand and nothing ever reconciled: collect the money and the figure
    on screen stayed exactly where it was.

    A document mixing this in gets its outstanding balance DERIVED from what has
    actually been received, the same way `Invoice.recalculate_balance` works,
    rather than trusting a typed number.

    Deliberately collections only. Documents where money flows OUT (a supplier
    being paid) need a running party balance that does not exist yet -- that is
    the separately recorded accounts-payable gap in DEVIATIONS.md, and posting
    an outgoing payment as an incoming one would be worse than not posting it.

    Imports are function-local: billing imports accounts, so a module-level
    import of billing here would be circular.
    """

    # Documents disagree on what their money fields are called. Naming them
    # explicitly beats guessing: `UsedVehicleSale` has BOTH `total` and
    # `sale_amount`, and picking the wrong one would derive a plausible,
    # wrong balance.
    payment_total_field = None      # None -> fall back to the search below
    payment_advance_field = None    # subtracted when set
    payment_balance_field = 'pending_amount'

    class Meta:
        abstract = True

    @property
    def payment_reference(self):
        """The (doctype, docname) pair identifying this document to a Payment."""
        return f'{self._meta.app_label}.{self.__class__.__name__}', str(self.pk)

    def payments(self):
        from billing.models import Payment
        doctype, docname = self.payment_reference
        return Payment.objects.filter(
            reference_doctype=doctype, reference_docname=docname)

    @property
    def amount_received(self):
        """Only COMPLETED payments count. A pending one has not been banked, so
        treating it as received would understate what is still owed."""
        from decimal import Decimal

        from billing.models import Payment
        total = self.payments().filter(
            payment_status=Payment.PaymentStatus.COMPLETED
        ).aggregate(t=models.Sum('amount'))['t']
        return total or Decimal('0')

    @property
    def collectable_total(self):
        """What this document is worth."""
        from decimal import Decimal
        if self.payment_total_field:
            return getattr(self, self.payment_total_field) or Decimal('0')
        for name in ('grand_total', 'total_amount', 'total'):
            if hasattr(self, name):
                return getattr(self, name) or Decimal('0')
        return Decimal('0')

    @property
    def advance_already_paid(self):
        """An advance taken before this document existed. Counted as received,
        or the balance would ask the customer for it twice."""
        from decimal import Decimal
        if not self.payment_advance_field:
            return Decimal('0')
        return getattr(self, self.payment_advance_field) or Decimal('0')

    def recalculate_pending(self, save=True):
        """Derive the outstanding balance from the total, less any advance, less
        what has actually been received.

        Mirrors `billing.Invoice.recalculate_balance`, which is the version of
        this that was already correct. Never returns a negative: over-collection
        is a data problem to investigate, not a negative balance to display.
        """
        from decimal import Decimal
        pending = ((self.collectable_total or Decimal('0'))
                   - self.advance_already_paid
                   - self.amount_received)
        if pending < 0:
            pending = Decimal('0')
        field = self.payment_balance_field
        setattr(self, field, pending)
        if save and self.pk:
            type(self).objects.filter(pk=self.pk).update(**{field: pending})
        return pending


class SupplierPaymentMixin(models.Model):
    """The payables mirror of `PaymentCollectionMixin`.

    Some documents record money the dealership OWES rather than money it is
    owed -- RTO Expenses Creation pays an agent, with no purchase invoice behind
    it. Those carry the same hand-typed `pending_amount` problem, and the same
    fix: derive it from what has actually been disbursed.

    Kept separate from the collection mixin rather than merged, because the two
    directions must never be added together. A document that both received and
    paid money has two balances, and netting them would hide both.
    """

    payment_total_field = None
    payment_balance_field = 'pending_amount'

    class Meta:
        abstract = True

    @property
    def payment_reference(self):
        return f'{self._meta.app_label}.{self.__class__.__name__}', str(self.pk)

    def allocations(self):
        from billing.models import SupplierPaymentAllocation
        doctype, docname = self.payment_reference
        return SupplierPaymentAllocation.objects.filter(
            reference_doctype=doctype, reference_docname=docname)

    @property
    def amount_disbursed(self):
        """Only allocations on a SUBMITTED supplier payment count. A draft
        payment has not left the bank."""
        from decimal import Decimal

        from billing.models import SupplierPayment
        total = self.allocations().filter(
            payment__docstatus=SupplierPayment.DocStatus.SUBMITTED
        ).aggregate(t=models.Sum('allocated_amount'))['t']
        return total or Decimal('0')

    @property
    def payable_total(self):
        from decimal import Decimal
        if self.payment_total_field:
            return getattr(self, self.payment_total_field) or Decimal('0')
        for name in ('grand_total', 'total_amount', 'total'):
            if hasattr(self, name):
                return getattr(self, name) or Decimal('0')
        return Decimal('0')

    def recalculate_payable(self, save=True):
        """Derive the outstanding payable from the total less what has been paid."""
        from decimal import Decimal
        pending = (self.payable_total or Decimal('0')) - self.amount_disbursed
        if pending < 0:
            pending = Decimal('0')
        field = self.payment_balance_field
        setattr(self, field, pending)
        if save and self.pk:
            type(self).objects.filter(pk=self.pk).update(**{field: pending})
        return pending


class Branch(models.Model):
    branch_name  = models.CharField(max_length=100)
    abbreviation = models.CharField(max_length=10, blank=True,
                                     help_text='Short code prefix (e.g. for branch-scoped document numbering). '
                                                'Left blank=True for additive-migration safety on existing branches.')
    address     = models.TextField(blank=True, null=True)
    phone       = models.CharField(max_length=15, blank=True, null=True)
    gstin       = models.CharField(max_length=20, blank=True, null=True)
    is_active   = models.BooleanField(default=True)
    allow_without_enquiry_form = models.BooleanField(
        default=True,
        verbose_name='Allow Sales Order without Enquiry Form',
        help_text='If unchecked, a Sales Order at this branch must be linked to a Sales Enquiry.',
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['branch_name']
        verbose_name_plural = 'Branches'

    def __str__(self):
        return self.branch_name


class Role(models.Model):
    role_name   = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['role_name']
        verbose_name_plural = 'Roles'

    def __str__(self):
        return self.role_name


class User(AbstractUser):
    """
    Custom user model — replaces Django's default User.
    AUTH_USER_MODEL = 'accounts.User' must be in settings.py
    before the very first migration.
    """
    class Status(models.TextChoices):
        ACTIVE   = 'active',   'Active'
        INACTIVE = 'inactive', 'Inactive'

    role   = models.ForeignKey(
        Role,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='users'
    )
    roles  = models.ManyToManyField(
        Role,
        blank=True,
        related_name='users_m2m',
        help_text='Reference: User.roles is a Table of Has Role rows (many-to-many) -- any '
                   'user can simultaneously hold several roles, with the effective permission '
                   'set the union of all of them. `role` above (single FK) is kept as the '
                   "primary/legacy role for full backward compatibility -- every existing "
                   'single-role user keeps behaving identically. This field holds any '
                   'ADDITIONAL roles beyond the primary one; see accounts.permissions.'
                   'effective_roles() for how the two combine.',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='users'
    )
    phone  = models.CharField(max_length=15, blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE
    )
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until           = models.DateTimeField(null=True, blank=True)
    last_password_reset_request_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['first_name', 'last_name']
        verbose_name_plural = 'Users'

    def __str__(self):
        return f"{self.get_full_name()} ({self.email})"


class CompanySettings(models.Model):
    """Singleton model storing company-wide configuration."""
    company_name  = models.CharField(max_length=200, default='SS Bikez')
    tagline       = models.CharField(max_length=200, blank=True, default='Motorcycle Dealership')
    address_line1 = models.CharField(max_length=255, blank=True)
    address_line2 = models.CharField(max_length=255, blank=True)
    city          = models.CharField(max_length=100, blank=True)
    state         = models.CharField(max_length=100, blank=True)
    pincode       = models.CharField(max_length=10, blank=True)
    phone         = models.CharField(max_length=20, blank=True)
    email         = models.EmailField(blank=True)
    gstin         = models.CharField(max_length=20, blank=True)
    pan_number    = models.CharField(max_length=20, blank=True)
    logo_url      = models.URLField(blank=True)
    # These are read by DIFFERENT parts of the application: billing, service and
    # used_vehicles use `gst_rate`; spares uses `cgst_rate + sgst_rate`. They
    # agree out of the box (18 against 9 + 9) and nothing used to keep them that
    # way, so raising GST by editing only `gst_rate` would tax vehicles and
    # service at the new rate while spares stayed on the old one. clean() below
    # enforces the invariant.
    _RATE = [MinValueValidator(0), MaxValueValidator(100)]
    gst_rate      = models.DecimalField(max_digits=5, decimal_places=2, default=18, validators=_RATE)
    cgst_rate     = models.DecimalField(max_digits=5, decimal_places=2, default=9, validators=_RATE)
    sgst_rate     = models.DecimalField(max_digits=5, decimal_places=2, default=9, validators=_RATE)
    gl_backdating_days = models.PositiveIntegerField(
        default=90,
        verbose_name='GL Backdating Window (days)',
        help_text='Manual Journal Entry dates cannot be older than this many days.',
    )
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name        = 'Company Settings'
        verbose_name_plural = 'Company Settings'

    def __str__(self):
        return self.company_name

    def clean(self):
        # The combined rate and the two halves are read by different modules, so
        # they must never disagree -- see the field comment above. Rejected here
        # rather than reconciled silently: only the operator knows whether they
        # meant 28 = 14 + 14 or something else.
        from django.core.exceptions import ValidationError
        combined = (self.cgst_rate or 0) + (self.sgst_rate or 0)
        if (self.gst_rate or 0) != combined:
            raise ValidationError({
                'gst_rate': (
                    f'GST rate ({self.gst_rate}) must equal CGST + SGST '
                    f'({self.cgst_rate} + {self.sgst_rate} = {combined}). '
                    'Spares billing uses CGST + SGST while vehicle and service '
                    'billing uses this field, so a mismatch would tax them '
                    'differently.'
                ),
            })

    @property
    def igst_rate(self):
        # IGST applies instead of CGST+SGST for interstate sales (customer.state
        # != CompanySettings.state). Per GST law, IGST is the same combined
        # rate as CGST+SGST -- not an independently configurable rate -- so
        # this is computed, not stored, and can never drift out of sync with
        # cgst_rate/sgst_rate the way a separately-edited field could.
        return (self.cgst_rate or 0) + (self.sgst_rate or 0)

    def save(self, *args, **kwargs):
        # Force singleton: always pk=1
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_instance(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class DiscountPercentageMaster(models.Model):
    """Reference: 'Discount Percentage Master' (workspace label 'Service
    Invoice Discount Percentage') -- singleton via pk=1, same pattern as
    CompanySettings.get_instance(). No current consumer -- LaborChargesAlteration/
    OutworkEntryReturn/SparesIssueAlteration don't auto-apply a global discount
    today (flagged, not wired this phase)."""
    labor_charge_discount            = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    out_work_return_discount         = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    spares_issue_alteration_discount = models.DecimalField(max_digits=5, decimal_places=2, default=0)

    class Meta:
        verbose_name        = 'Discount Percentage Master'
        verbose_name_plural = 'Discount Percentage Master'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_instance(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Discount Percentage Master'


class LedgerCreationDateMaster(models.Model):
    """Reference: 'Ledger Creation Date Master' (workspace label 'Voucher
    Creation Date Master') -- singleton via pk=1. No current consumer -- the
    reference's 'Ledger Creation' doctype this gates is billing.JournalEntry
    (2026-08-02: 26 field rows map to it in PARITY_MATRIX.csv). Wiring this
    day-window gate into JournalEntry.submit() is still open."""
    allowed_days = models.IntegerField(default=0)

    class Meta:
        verbose_name        = 'Ledger Creation Date Master'
        verbose_name_plural = 'Ledger Creation Date Master'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_instance(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return 'Ledger Creation Date Master'


class FuelExpense(models.Model):
    vehicle        = models.ForeignKey(
        'customers.VehicleStock',
        on_delete=models.PROTECT,
        related_name='fuel_expenses'
    )
    amount         = models.DecimalField(max_digits=10, decimal_places=2)
    fuel_date      = models.DateField()
    voucher_number = models.CharField(max_length=100, blank=True, null=True)
    remarks        = models.TextField(blank=True, null=True)
    created_by     = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='fuel_expenses_created'
    )
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fuel_date']
        verbose_name_plural = 'Fuel Expenses'

    def __str__(self):
        return f"FUEL-{self.pk} | {self.vehicle} — Rs.{self.amount} on {self.fuel_date}"


# ---------------------------------------------------------------------------
# Tier 9b main-nav findings: reference's Fuel Slip -> Fuel Voucher Master ->
# Fuel Supplier Payment chain (reference_erp_spec/05_Fuel.md) was entirely
# absent -- FuelExpense above is a simpler, unrelated per-vehicle fuel-cost
# tracker with no purpose/bunk/voucher-credit-reconciliation semantics, not a
# duplicate of this workflow. See docs/audit/DEVIATIONS.md.
# ---------------------------------------------------------------------------

class FuelSlip(DocStatusMixin, models.Model):
    """Reference: 'Fuel Slip' -- a credit slip issued at a fuel bunk, later
    reconciled against a Fuel Voucher Master and paid via Fuel Supplier
    Payment."""
    class FuelType(models.TextChoices):
        PETROL = 'petrol', 'Petrol'
        DIESEL = 'diesel', 'Diesel'

    class SlipType(models.TextChoices):
        CASH   = 'cash',   'Cash'
        CREDIT = 'credit', 'Credit'

    class FuelUnit(models.TextChoices):
        LITRE  = 'litre',  'Litre'
        AMOUNT = 'amount', 'Amount'

    slip_date    = models.DateField(null=True, blank=True, verbose_name='Date')
    fuel_type    = models.CharField(max_length=10, choices=FuelType.choices, blank=True)
    purpose      = models.ForeignKey('masters.FuelFillPurpose', on_delete=models.PROTECT, related_name='fuel_slips')
    order_form   = models.ForeignKey(
        'masters.OrderFormSeries', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='fuel_slips', verbose_name='Order Form ID',
    )
    chasis_no    = models.CharField(max_length=100, blank=True, verbose_name='Chasis No')
    slip_type    = models.CharField(max_length=10, choices=SlipType.choices, blank=True, verbose_name='Type')
    fuel_unit    = models.CharField(max_length=10, choices=FuelUnit.choices, blank=True, verbose_name='Fuel')
    bunk_name    = models.ForeignKey('masters.BunkName', on_delete=models.PROTECT, related_name='fuel_slips')
    litre        = models.IntegerField(null=True, blank=True)
    amount       = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"FS-{self.pk} | {self.bunk_name} — {self.get_fuel_type_display()}"

    class Meta:
        constraints = [
            # Reference (Fuel Slip.before_save via fuel_order_form_exist_check):
            # one fuel slip per order form. Partial -- ad-hoc slips with no
            # order form are legitimate and must not collide with each other.
            models.UniqueConstraint(
                fields=['order_form'], name='unique_fuel_slip_per_order_form',
                condition=models.Q(order_form__isnull=False),
            ),
        ]
        ordering = ['-created_at']
        verbose_name_plural = 'Fuel Slips'


class FuelVoucherMaster(DocStatusMixin, models.Model):
    """Reference: 'Fuel Voucher Master' -- reconciles a Fuel Slip into a
    voucher with a pending balance, later settled by Fuel Supplier
    Payment."""
    ss_voucher_no        = models.IntegerField(default=0, blank=True, verbose_name='SS Voucher No')
    bunk_name            = models.ForeignKey(
        'masters.BunkName', on_delete=models.SET_NULL, null=True, blank=True, related_name='fuel_vouchers',
    )
    pending_amount       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    credit_voucher       = models.ForeignKey(
        FuelSlip, on_delete=models.PROTECT, related_name='fuel_vouchers', verbose_name='Credit Voucher No',
    )
    # Snapshot fields, not live FKs -- the reference's client script copies
    # these from credit_voucher_no at selection time (bunk_name_get), not a
    # live-linked lookup.
    purpose               = models.CharField(max_length=200, blank=True)
    litre                 = models.IntegerField(default=0, blank=True)
    bunk_receipt_number   = models.CharField(max_length=100, blank=True)
    amount                = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    fuel_type              = models.CharField(max_length=50, blank=True)
    created_at             = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (05_Fuel.md): Fuel Voucher Master.before_save blocks the
        # save when amount <= 0. The Tier 9b Fuel round built the fields but
        # not this gate -- see docs/audit/BEHAVIOUR_PARITY.md.
        from django.core.exceptions import ValidationError
        if self.amount is None or self.amount <= 0:
            raise ValidationError({'amount': 'Amount need greater than zero.'})

    def save(self, *args, **kwargs):
        self.pending_amount = self.amount
        super().save(*args, **kwargs)

    def __str__(self):
        return f"FV-{self.pk} | {self.credit_voucher} — Rs.{self.amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Fuel Voucher Masters'


class FuelSupplierPayment(DocStatusMixin, models.Model):
    """Reference: 'Fuel Supplier Payment' -- settles one or more Fuel Voucher
    Master rows against a fuel-bunk supplier, mirroring billing.SupplierPayment's
    shape but sourced from the Fuel Slip/Voucher chain instead of Purchase
    Invoices."""
    class PaymentType(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    payment_date    = models.DateField(null=True, blank=True, verbose_name='Date')
    from_account    = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    bank_ref_no     = models.CharField(max_length=100, blank=True)
    supplier        = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='fuel_payments')
    to_account      = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    bank_ref_date   = models.DateField(null=True, blank=True)
    payment_type    = models.CharField(max_length=10, choices=PaymentType.choices, blank=True)
    pay_mode        = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    bank_name       = models.CharField(max_length=200, blank=True)
    total_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Reference (05_Fuel.md): Fuel Supplier Payment.before_save blocks the
        # save on four conditions -- both child tables must be non-empty, and
        # payment_type / pay_mode must be set. The child-table checks are
        # skipped while self.pk is None: an unsaved instance cannot have child
        # rows yet, so firing then would make every create form unusable.
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.payment_type:
            errors['payment_type'] = 'Please select payment type.'
        if not self.pay_mode_id:
            errors['pay_mode'] = 'Please select payment mode.'
        if self.pk:
            if not self.voucher_details.exists():
                errors['voucher_details'] = "Couldn't save empty voucher details table."
            elif not self.voucher_items.exists():
                errors['voucher_items'] = "Couldn't save empty voucher items table."
        if errors:
            raise ValidationError(errors)

    def submit(self, user):
        super().submit(user)
        self.post_journal_entry(user)

    def post_journal_entry(self, user=None):
        """Reference (Fuel Supplier Payment.before_submit via fuel_payment_entry):
        settling a batch of fuel vouchers with the bunk.

        Dr Accounts Payable / Cr Cash|Bank -- the same shape as
        billing.SupplierPayment, one step further down the chain. Django
        recorded the payment and posted nothing, so fuel purchases accumulated
        as a payable that was never discharged.
        """
        from billing.models import post_gl_entry
        cash_or_bank = 'Bank' if self.payment_type == self.PaymentType.BANK else 'Cash'
        return post_gl_entry(
            self, 'accounts.FuelSupplierPayment', 'Accounts Payable', cash_or_bank,
            self.total_amount,
            f'Auto-posted on submit: fuel supplier payment {self.pk} ({self.supplier})',
            entry_date=self.payment_date, user=user,
        )

    def __str__(self):
        return f"FSP-{self.pk} | {self.supplier} — Rs.{self.total_amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Fuel Supplier Payments'


class FuelSupplierPaymentVoucherDetail(models.Model):
    """Reference's 'Voucher Details Table' child row."""
    payment    = models.ForeignKey(FuelSupplierPayment, on_delete=models.CASCADE, related_name='voucher_details')
    voucher    = models.ForeignKey(FuelVoucherMaster, on_delete=models.PROTECT, related_name='payment_voucher_details', verbose_name='Voucher No')
    purpose    = models.ForeignKey('masters.FuelFillPurpose', on_delete=models.PROTECT, related_name='+')
    bunk_name  = models.ForeignKey('masters.BunkName', on_delete=models.PROTECT, related_name='+')
    fuel_type  = models.CharField(max_length=50, blank=True)
    litre      = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.payment} | {self.voucher}"

    class Meta:
        verbose_name_plural = 'Fuel Supplier Payment Voucher Details'


class FuelSupplierPaymentVoucherItem(models.Model):
    """Reference's 'Voucher Items Table' child row."""
    payment         = models.ForeignKey(FuelSupplierPayment, on_delete=models.CASCADE, related_name='voucher_items')
    item_date       = models.DateField(null=True, blank=True, verbose_name='Date')
    voucher         = models.ForeignKey(FuelVoucherMaster, on_delete=models.PROTECT, related_name='payment_voucher_items', verbose_name='Voucher Number')
    amount          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.payment} | {self.voucher} — Rs.{self.amount}"

    class Meta:
        verbose_name_plural = 'Fuel Supplier Payment Voucher Items'


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATE       = 'create',       'Create'
        UPDATE       = 'update',       'Update'
        DELETE       = 'delete',       'Delete'
        VIEW         = 'view',         'View'
        LOGIN        = 'login',        'Login'
        LOGIN_FAILED = 'login_failed', 'Login Failed'
        LOGOUT       = 'logout',       'Logout'

    user        = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='audit_logs'
    )
    module_name = models.CharField(max_length=100)
    action_name = models.CharField(max_length=100, choices=Action.choices)
    record_id   = models.IntegerField(null=True, blank=True)
    ip_address  = models.CharField(max_length=100, blank=True, null=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Audit Logs'

    def __str__(self):
        return f"{self.action_name} by {self.user or 'a deleted user'} on {self.module_name} #{self.record_id}"

import secrets
from django.utils import timezone

class OTPVerification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otps')
    otp_code = models.CharField(max_length=6)
    action = models.CharField(max_length=100) # e.g. "discount_approval"
    expires_at = models.DateTimeField()
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def generate_otp(self):
        from django.core.mail import send_mail
        from django.conf import settings

        self.otp_code = f"{100000 + secrets.randbelow(900000)}"
        self.expires_at = timezone.now() + timezone.timedelta(minutes=10)
        self.save()

        subject = 'Your SSBikez ERP Login OTP'
        message = (
            f'Hello {self.user.first_name or self.user.username},\n\n'
            f'Your OTP for login is: {self.otp_code}\n\n'
            f'This code is valid for the next 10 minutes.\n\nSSBikez ERP Team'
        )
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@ssbikez.com')
        recipient_list = [self.user.email]

        try:
            send_mail(subject, message, from_email, recipient_list, fail_silently=False)
            print(f"--- OTP email dispatched to {self.user.email} ---")
            return True
        except Exception as e:
            # Never log the actual OTP code -- it's a 2FA secret. The caller
            # already fails closed (deletes this record, blocks the login)
            # when email dispatch fails, so there's no legitimate need for
            # the code to appear anywhere outside the sent email itself.
            print(f"Failed to send OTP email to {self.user.email}: {e}")
            return False

    class Meta:
        ordering = ['-created_at']


# ---------------------------------------------------------------------------
# Notification
# ---------------------------------------------------------------------------

class Notification(models.Model):
    class Level(models.TextChoices):
        INFO    = 'info',    'Info'
        WARNING = 'warning', 'Warning'
        ERROR   = 'error',   'Error'

    user       = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='notifications',
        null=True, blank=True,
    )
    title      = models.CharField(max_length=200)
    message    = models.TextField(blank=True)
    level      = models.CharField(max_length=20, choices=Level.choices, default=Level.INFO)
    is_read    = models.BooleanField(default=False)
    link       = models.CharField(max_length=500, blank=True, help_text='Optional URL to navigate to')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Notifications'

    def __str__(self):
        return f"[{self.level}] {self.title}"


# ---------------------------------------------------------------------------
# ModulePermission — page/module-level access on top of role permissions
# ---------------------------------------------------------------------------

MODULE_CHOICES = (
    ('sales',          'Sales'),
    ('customers',      'Customers'),
    ('finance',        'Finance / Billing'),
    ('rto',            'RTO'),
    ('service',        'Service'),
    ('spares',         'Spares'),
    ('vas',            'Value Added Services'),
    ('vehicle_master', 'Vehicle Master'),
    ('masters',        'Masters'),
    ('used_vehicles',  'Used Vehicles'),
    ('reports',        'Reports'),
    ('admin',          'Admin'),
)


class ModulePermission(models.Model):
    """
    Per-role override for module-level access, at Create/Read(Display)/
    Edit/Delete granularity — matches the reference ERP's per-role
    permission matrix (Display / Edit / Create / Delete checkboxes per
    module).

    A role's base access comes from accounts.permissions.ROLE_PERMISSIONS.
    A row here narrows that further: any flag set to False here blocks that
    action for that role even if the role would otherwise have it. Absence
    of a row, or an absent flag, means "use the role default" (allowed).
    """
    role        = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='module_permissions')
    module      = models.CharField(max_length=30, choices=MODULE_CHOICES)
    can_view    = models.BooleanField(default=True, verbose_name='Display')
    can_create  = models.BooleanField(default=True, verbose_name='Create')
    can_edit    = models.BooleanField(default=True, verbose_name='Edit')
    can_delete  = models.BooleanField(default=True, verbose_name='Delete')
    can_submit  = models.BooleanField(
        default=True, verbose_name='Submit',
        help_text='Reference: DocPerm has a distinct submit permission from edit. Applies to '
                   'DocStatusMixin document submit() transitions in this module.',
    )
    can_cancel  = models.BooleanField(
        default=True, verbose_name='Cancel',
        help_text='Reference: DocPerm has a distinct cancel permission from edit.',
    )
    if_owner    = models.BooleanField(
        default=False, verbose_name='Only records I own',
        help_text="Reference: DocPerm's if_owner flag -- restricts this role's access in this "
                   'module to only records they personally created/are assigned to. Checked via '
                   'accounts.permissions.user_owns() -- see user_can_perform_on_object().',
    )
    permission_level = models.PositiveSmallIntegerField(
        default=0,
        help_text='Reference: DocPerm has a numeric permission level (0-9) for field-level '
                   'restriction. Not yet wired into any field-level check -- recorded for '
                   'future use, matching the reference schema shape.',
    )
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('role', 'module')
        ordering = ['role__role_name', 'module']
        verbose_name_plural = 'Module Permissions'

    def __str__(self):
        flags = ', '.join(
            label for label, val in (
                ('Display', self.can_view), ('Create', self.can_create),
                ('Edit', self.can_edit), ('Delete', self.can_delete),
                ('Submit', self.can_submit), ('Cancel', self.can_cancel),
            ) if val
        ) or 'No access'
        if self.if_owner:
            flags += ' (own records only)'
        return f"{self.role} — {self.get_module_display()}: {flags}"


class UserModulePermission(models.Model):
    """Reference: User.module_profile / block_modules -- both per-*user*
    overrides of module access, independent of the user's Role.
    ModulePermission above is keyed by Role only, with no per-user row at
    all: every user sharing a Role got identical module access, with no
    way to individually widen or narrow it (DEVIATIONS.md example:
    temporarily block one Sales Executive from billing without touching
    the whole "Sales Executive" role).

    A row here for (user, module) takes ABSOLUTE PRECEDENCE over that
    user's role-based ModulePermission/ROLE_PERMISSIONS result for that
    module -- see accounts.permissions.user_can_perform(). No row means
    "use the role(s) as normal", same as ModulePermission's own
    no-row-means-role-default convention.
    """
    user        = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='module_overrides')
    module      = models.CharField(max_length=30, choices=MODULE_CHOICES)
    can_view    = models.BooleanField(default=True, verbose_name='Display')
    can_create  = models.BooleanField(default=True, verbose_name='Create')
    can_edit    = models.BooleanField(default=True, verbose_name='Edit')
    can_delete  = models.BooleanField(default=True, verbose_name='Delete')
    can_submit  = models.BooleanField(default=True, verbose_name='Submit')
    can_cancel  = models.BooleanField(default=True, verbose_name='Cancel')
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'module')
        ordering = ['user__username', 'module']
        verbose_name_plural = 'User Module Permissions'

    def __str__(self):
        flags = ', '.join(
            label for label, val in (
                ('Display', self.can_view), ('Create', self.can_create),
                ('Edit', self.can_edit), ('Delete', self.can_delete),
                ('Submit', self.can_submit), ('Cancel', self.can_cancel),
            ) if val
        ) or 'Blocked'
        return f"{self.user} — {self.get_module_display()}: {flags}"
