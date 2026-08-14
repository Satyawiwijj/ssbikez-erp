import logging
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Sum

from accounts.models import DocStatusMixin, PaymentCollectionMixin
from accounts.validators import validate_phone_number

logger = logging.getLogger(__name__)


class ServiceEnquiry(models.Model):
    class Status(models.TextChoices):
        OPEN      = 'open',      'Open'
        SCHEDULED = 'scheduled', 'Scheduled'
        CLOSED    = 'closed',    'Closed'

    customer_vehicle  = models.ForeignKey(
        'customer_vehicles.CustomerVehicle',
        on_delete=models.PROTECT,
        related_name='service_enquiries'
    )
    created_by        = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='service_enquiries_created'
    )
    issue_description = models.TextField(blank=True, null=True)
    status            = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN
    )
    status_master     = models.ForeignKey(
        'masters.ServiceEnquiryStatusMaster', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
        help_text='DEVIATIONS.md: reference resolves status against a configurable master, '
                   'not a fixed enum. Added additively and auto-synced from `status` in save() '
                   'below -- `status` itself stays the fixed TextChoices driving every existing '
                   '.status comparison across views/templates, unchanged and unbroken. A full '
                   'conversion of `status` itself to this FK (touching every comparison site '
                   'app-wide) plus a DocStatusMixin Submittable/amend lifecycle remain out of '
                   'scope -- a much larger, riskier rewrite than this additive parity fix.',
    )
    # Reference: New Vehicle Delivery Note.on_submit seeds the first-service
    # follow-up list, and its before_cancel withdraws what it seeded. Recording
    # which delivery raised an entry is what lets the cancel half withdraw only
    # those, leaving walk-in enquiries for the same vehicle alone.
    source_delivery   = models.ForeignKey(
        'sales.VehicleDelivery', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='service_enquiries',
        help_text='Set when this enquiry was raised automatically by a vehicle delivery.',
    )
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Service Enquiries'

    def __str__(self):
        return f"SENQ-{self.pk} | {self.customer_vehicle}"

    def save(self, *args, **kwargs):
        # DEVIATIONS.md: reference logs every status change with a date and
        # remarks (historys child table); Django's status field had no
        # change history at all -- once changed, the prior value and when it
        # changed were gone. Logged here (not in a view) so every save path
        # -- form update, ORM, admin -- gets the same history, not just one
        # call site.
        old_status = None
        if self.pk:
            old_status = ServiceEnquiry.objects.filter(pk=self.pk).values_list('status', flat=True).first()
        is_change = self.pk and old_status is not None and old_status != self.status
        from django.db import transaction

        from masters.models import ServiceEnquiryStatusMaster
        # The status change and the row recording it must land together. Without
        # the transaction, a failure creating the history row leaves the status
        # already moved and nothing saying what it moved from -- which is the
        # exact loss this method exists to prevent. ATOMIC_REQUESTS is not
        # enabled, so a view calling save() gets no transaction for free.
        with transaction.atomic():
            self.status_master, _ = ServiceEnquiryStatusMaster.objects.get_or_create(
                status_name=self.get_status_display()
            )
            super().save(*args, **kwargs)
            if is_change:
                ServiceEnquiryStatusHistory.objects.create(
                    enquiry=self, old_status=old_status, new_status=self.status,
                )


class ServiceEnquiryStatusHistory(models.Model):
    """Reference's 'historys' (Service Enquiry Update) child table -- logs
    every status change on a Service Enquiry with a date and (optional)
    remarks. Auto-created by ServiceEnquiry.save() above."""
    enquiry     = models.ForeignKey(ServiceEnquiry, on_delete=models.CASCADE, related_name='status_history')
    old_status  = models.CharField(max_length=20, choices=ServiceEnquiry.Status.choices)
    new_status  = models.CharField(max_length=20, choices=ServiceEnquiry.Status.choices)
    remarks     = models.TextField(blank=True)
    changed_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at']
        verbose_name_plural = 'Service Enquiry Status Histories'

    def __str__(self):
        return f"{self.enquiry} — {self.old_status} → {self.new_status}"


class ServiceAppointment(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = 'scheduled', 'Scheduled'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'
        NO_SHOW   = 'no_show',   'No Show'

    class ServiceType(models.TextChoices):
        FREE_SERVICE = 'free_service', 'Free Service'
        PAID_SERVICE = 'paid_service', 'Paid Service'
        ACCIDENTAL   = 'accidental',   'Accidental Repair'
        GENERAL      = 'general',      'General'

    service_enquiry         = models.ForeignKey(
        ServiceEnquiry,
        on_delete=models.CASCADE,
        related_name='appointments'
    )
    appointment_date        = models.DateTimeField()
    service_type            = models.ForeignKey(
        'masters.ServiceTypeMaster',
        on_delete=models.SET_NULL,
        null=True, blank=False,
        related_name='appointments',
        help_text='Reference: a Link to the Service Types master. Was a fixed TextChoices '
                   'enum -- null=True kept for additive-migration safety on pre-existing '
                   'rows, blank=False makes it required at the form layer going forward.',
    )
    status                  = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED
    )
    # ERP-matched fields
    phone_no                = models.CharField(max_length=20, blank=True, default='', validators=[validate_phone_number],)
    whatsapp_no             = models.CharField(max_length=20, blank=True, default='', validators=[validate_phone_number],)
    chassis_no              = models.CharField(max_length=50, blank=True, default='', verbose_name='Chassis No')
    vehicle_name            = models.CharField(max_length=200, blank=True, default='')
    is_cancelled_postponed  = models.BooleanField(default=False, verbose_name='Appointment Cancel/Postponed')
    appointment_cancel_reason = models.TextField(
        blank=True,
        help_text='Reason text captured when is_cancelled_postponed is set -- reference has '
                   'this as a free-text field; Django previously had no reason field at all.',
    )
    created_at              = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-appointment_date']
        verbose_name_plural = 'Service Appointments'

    def __str__(self):
        return f"SAPT-{self.pk} | {self.service_enquiry.customer_vehicle} on {self.appointment_date:%d %b %Y}"

    def save(self, *args, **kwargs):
        """Reference (Service Appoinment Booking before_submit/after_save):
        `service_enquiry_status_update` moves the enquiry to Scheduled.

        Only on creation. Re-saving an appointment must not re-advance an
        enquiry somebody has since closed -- editing a booking is not new
        information about whether the work is still outstanding.
        """
        is_new = self._state.adding
        super().save(*args, **kwargs)
        if not is_new:
            return
        enquiry = self.service_enquiry
        if enquiry is None or enquiry.status != ServiceEnquiry.Status.OPEN:
            return
        enquiry.status = ServiceEnquiry.Status.SCHEDULED
        enquiry.save(update_fields=['status'])


class JobCard(DocStatusMixin, models.Model):

    # Reuses ServiceAppointment.ServiceType rather than a second copy of the
    # same enum -- a walk-in Job Card created with no ServiceAppointment
    # still needs its own service type recorded directly (DEVIATIONS.md:
    # previously only reachable via the nullable service_appointment FK).
    ServiceType = ServiceAppointment.ServiceType

    class EstimationBasis(models.TextChoices):
        CUSTOMER_APPROVED   = 'customer_approved',  'Customer Approved'
        INSURANCE_APPROVED  = 'insurance_approved', 'Insurance Approved'
        CLAIM_THEN_CUSTOMER = ('insurance_claim_customer_approved',
                               'Insurance Claim But Customer Approved')


    class ServiceStatus(models.TextChoices):
        PENDING          = 'pending',          'Pending'
        WATER_WASH       = 'water_wash',       'Water Wash'
        IN_BAY           = 'in_bay',           'In Bay'
        IN_PROGRESS      = 'in_progress',      'In Progress'
        OUTWORK          = 'outwork',          'Outwork'
        FINAL_INSPECTION = 'final_inspection', 'Final Inspection'
        READY            = 'ready',            'Ready'
        INVOICED         = 'invoiced',         'Invoiced'

    customer_vehicle    = models.ForeignKey(
        'customer_vehicles.CustomerVehicle',
        on_delete=models.PROTECT,
        related_name='job_cards'
    )
    service_appointment = models.ForeignKey(
        ServiceAppointment,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='job_cards'
    )
    service_advisor     = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='job_cards_as_advisor'
    )
    floor_supervisor    = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=False,
        related_name='job_cards_as_supervisor',
        help_text='Mandatory in the reference (super_visor). null=True kept for additive-'
                   'migration safety on pre-existing rows; blank=False makes it required '
                   'at the form layer going forward.',
    )
    branch              = models.ForeignKey(
        'accounts.Branch',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='job_cards'
    )
    odometer_reading    = models.IntegerField(
        null=True, blank=False,
        help_text='Mandatory in the reference (Service KM). null=True kept for '
                   'additive-migration safety on pre-existing rows created before '
                   'this was enforced -- blank=False makes it required at the form '
                   'layer for every new Job Card going forward.',
    )
    service_type        = models.CharField(
        max_length=100, choices=ServiceType.choices, blank=False, default='',
        help_text='Mandatory in the reference, directly on the Job Card -- previously only '
                   'reachable via the nullable service_appointment FK, so a walk-in Job Card '
                   'with no prior appointment captured no service type at all.',
    )
    opening_time        = models.TimeField(null=True, blank=False)
    closing_time        = models.TimeField(null=True, blank=False)
    problem_description = models.TextField(blank=True, null=True)
    service_status      = models.CharField(
        max_length=30,
        choices=ServiceStatus.choices,
        default=ServiceStatus.PENDING,
        db_index=True,
    )
    # ---------------------------------------------------------------------
    # Reference (Job Card Creation.before_save) -- 2026-08-02 Phase 3k.
    # All eleven fields these rules read were Missing in PARITY_MATRIX.csv, so
    # the rules were unimplementable rather than merely unimplemented.
    # ---------------------------------------------------------------------
    service_type_adjustment = models.BooleanField(
        default=False, verbose_name='Adjustment Service')
    fine_amount             = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, blank=True)
    get_from_estimation     = models.BooleanField(default=False)
    # The reference carries three independent checkboxes (customer_approved,
    # insurance_approved, insurance_claim_but_customer_approved) and then
    # insists exactly one is ticked. Collapsed to one choice field so the
    # invalid combinations are unrepresentable rather than merely rejected --
    # recorded as a deliberate difference in DEVIATIONS.md.
    estimation_basis        = models.CharField(
        max_length=40, choices=EstimationBasis.choices, blank=True)
    need_amc                = models.BooleanField(default=False)
    amc_type                = models.ForeignKey(
        'vas.AMCType', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    service_customer        = models.BooleanField(
        default=False, verbose_name='Customer-supplied AMC')
    phone_number_change     = models.BooleanField(default=False)
    new_phone_number        = models.CharField(
        max_length=20, blank=True, validators=[validate_phone_number])

    created_at          = models.DateTimeField(auto_now_add=True)
    updated_at          = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Job Cards'

    def clean(self):
        """The four hard gates from Job Card Creation.before_save.

        The hook's other two rules are deliberately not here, because they are
        not gates: the odometer check warns and resets `km` without ever
        clearing `frappe.validated`, and the `1st Free Service` line is an
        autofill.
        """
        from django.core.exceptions import ValidationError

        errors = {}
        # An adjustment service exists in order to charge a fine, so a zero
        # fine means the card is unfinished rather than free.
        if self.service_type_adjustment and (self.fine_amount or 0) <= 0:
            errors['fine_amount'] = (
                'Fine amount should be greater than zero for an adjustment service.'
            )

        if self.get_from_estimation and not self.estimation_basis:
            errors['estimation_basis'] = (
                'Work taken from an estimation needs a basis: customer approved, '
                'insurance approved, or insurance claim but customer approved.'
            )

        # Bundling an AMC onto the card commits the same inventory an AMC
        # package does. `service_customer` means the customer brought their own
        # plan -- nothing leaves our stock, so there is nothing to check.
        if self.need_amc and not self.service_customer:
            from vas.models import VASStockLedger
            if not self.amc_type_id:
                errors['amc_type'] = 'Select the AMC type bundled with this job card.'
            else:
                ledger = VASStockLedger.objects.filter(amc_type_id=self.amc_type_id).first()
                if ledger is None or ledger.current_stock <= 0:
                    errors['amc_type'] = f"{self.amc_type} doesn't have stock."

        if self.phone_number_change and self.new_phone_number and self.customer_vehicle_id:
            current = getattr(self.customer_vehicle.customer, 'phone', '')
            if current and self.new_phone_number == current:
                errors['new_phone_number'] = (
                    'The new phone number is the same as the current one -- '
                    'uncheck Phone Number Change.'
                )
            else:
                # Reference (Job Card Creation.before_submit): "Given Phone
                # Number Already Exist". Customer.phone is not unique in Django
                # and making it so would retroactively invalidate whatever
                # duplicates already exist, so this is scoped exactly the way
                # the reference scopes it -- on the number being introduced,
                # against other customers, saying nothing about the rest of the
                # table.
                from customers.models import Customer
                clash = Customer.objects.filter(phone=self.new_phone_number).exclude(
                    pk=self.customer_vehicle.customer_id).exists()
                if clash:
                    errors['new_phone_number'] = (
                        'That phone number already belongs to another customer.'
                    )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"JC-{self.pk} | {self.customer_vehicle} — {self.service_status}"


class ServiceBay(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = 'available', 'Available'
        OCCUPIED  = 'occupied',  'Occupied'

    bay_name   = models.CharField(max_length=100)
    status     = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['bay_name']
        verbose_name_plural = 'Service Bays'

    def __str__(self):
        return f"{self.bay_name} ({self.status})"


class BayAssignment(models.Model):
    class AssignmentStatus(models.TextChoices):
        ACTIVE    = 'active',    'Active'
        COMPLETED = 'completed', 'Completed'

    job_card          = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name='bay_assignments'
    )
    bay               = models.ForeignKey(
        ServiceBay,
        on_delete=models.PROTECT,
        related_name='assignments'
    )
    mechanic          = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='bay_assignments'
    )
    start_time        = models.DateTimeField(blank=True, null=True)
    end_time          = models.DateTimeField(blank=True, null=True)
    assignment_status = models.CharField(
        max_length=20,
        choices=AssignmentStatus.choices,
        default=AssignmentStatus.ACTIVE
    )
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Bay Assignments'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._sync_bay_status()

    def _sync_bay_status(self):
        """Keep ServiceBay.status in step with this assignment so a bay
        doesn't sit 'available' while actively holding a job (and can't be
        double-booked)."""
        if self.assignment_status == self.AssignmentStatus.ACTIVE:
            if self.bay.status != ServiceBay.Status.OCCUPIED:
                ServiceBay.objects.filter(pk=self.bay_id).update(status=ServiceBay.Status.OCCUPIED)
        else:
            # Only free the bay back up if no other assignment is still
            # actively holding it.
            still_active = BayAssignment.objects.filter(
                bay_id=self.bay_id, assignment_status=self.AssignmentStatus.ACTIVE
            ).exclude(pk=self.pk).exists()
            if not still_active and self.bay.status != ServiceBay.Status.AVAILABLE:
                ServiceBay.objects.filter(pk=self.bay_id).update(status=ServiceBay.Status.AVAILABLE)

    def __str__(self):
        return f"BAY-{self.pk} | JC-{self.job_card_id} in {self.bay}"


class ServiceInvoice(models.Model):
    class Status(models.TextChoices):
        DRAFT  = 'draft',  'Draft'
        ISSUED = 'issued', 'Issued'
        PAID   = 'paid',   'Paid'

    job_card        = models.OneToOneField(
        JobCard,
        on_delete=models.PROTECT,
        related_name='service_invoice'
    )
    invoice_number  = models.CharField(max_length=100, unique=True, blank=True, null=True)
    # Tier 9b round 17 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    warehouse_status = models.CharField(max_length=50, blank=True)
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    update_total    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    ledger_voucher_no = models.CharField(max_length=100, blank=True)
    labor_total     = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    spares_total    = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    outwork_total   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    subtotal        = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gst_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status          = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    invoice_date    = models.DateField(auto_now_add=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    # the reference stores these as direct snapshot/payment-tracking fields
    # on the invoice; Django previously derived customer/vehicle info
    # transitively through job_card -> customer_vehicle -> customer only.
    # Added additively, all nullable/blank, no backfill risk. A change to
    # the customer's name/GST after invoicing will no longer silently
    # retro-change what a past invoice displays, once these snapshot
    # fields are populated at creation time by the view layer.
    branch = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    gst_category = models.CharField(max_length=50, blank=True)
    customer_gstin = models.CharField(max_length=20, blank=True, verbose_name='Customer GSTIN')
    party_name = models.CharField(max_length=200, blank=True, help_text='Customer name snapshot at invoice time')
    mobile_no = models.CharField(max_length=20, blank=True, verbose_name='Mobile No')
    email = models.EmailField(blank=True)
    vehicle_name = models.CharField(max_length=200, blank=True, verbose_name='Vehicle Code')
    vehicle_no = models.CharField(max_length=100, blank=True, verbose_name='Vehicle No')
    chasis_no = models.CharField(max_length=100, blank=True, verbose_name='Chasis No')
    spares_warranty = models.BooleanField(default=False, verbose_name='Spares Warranty Based Invoice')
    # Payment tracking
    payment_mode = models.CharField(max_length=10, blank=True, choices=[('cash', 'Cash'), ('bank', 'Bank')])
    to_account = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='Bank Name')
    reference_no = models.CharField(max_length=100, blank=True, verbose_name='Reference No')
    reference_date = models.DateField(null=True, blank=True, verbose_name='Reference Date')
    advance_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Payment Balance Amount')
    payment_status = models.CharField(max_length=20, blank=True, default='Unpaid')
    paid_status = models.CharField(max_length=20, blank=True, default='Pending', verbose_name='Customer Paid Status')
    totally_paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    # Claims / fine / refund
    fine_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    insurance_name = models.CharField(max_length=200, blank=True)
    insurance_requested_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    insurance_claim_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='Insurance Approved Amount')
    warranty_claim_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    customer_refund_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    balance_refund_status = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Service Invoices'

    def _assert_insurance_credited(self):
        # Reference (Service Invoice.before_submit via ins_claim_amt_credit_check):
        # a job card being serviced under an insurance claim cannot be invoiced
        # until the insurer's credited amount has been recorded. Invoice first
        # and the customer is billed for work the insurer was going to cover,
        # and the claim has nothing left to settle against.
        claims = self.job_card.insurance_claims.all() if self.job_card_id else []
        for claim in claims:
            if not claim.insurance_credit_amount or claim.insurance_credit_amount <= 0:
                raise ValueError(
                    f'Job card {self.job_card_id} is based on an insurance claim -- '
                    'enter the insurance credited amount on the claim first.'
                )

    def submit(self, user=None):
        """Service revenue never reached the ledger before this.

        ServiceInvoice predates DocStatusMixin and has its own `status` field,
        so this is a plain method rather than a mixin override -- adding the
        mixin would collide with that field and change the existing status
        vocabulary the service views already depend on.
        """
        self._assert_insurance_credited()
        self.post_journal_entry(user)

    def post_journal_entry(self, user=None):
        """Reference: `create_service_invoice` on submit.

        Posts Dr Accounts Receivable / Cr Sales Revenue directly rather than
        minting a `billing.Invoice`. This document already IS an invoice -- it
        has its own number, GST split and PDF -- so a second one would
        double-count service work in every invoice-based report.
        """
        from billing.models import post_gl_entry
        return post_gl_entry(
            self, 'service.ServiceInvoice', 'Accounts Receivable', 'Sales Revenue',
            self.final_amount,
            f'Auto-posted on submit: Service Invoice {self.invoice_number or self.pk}',
            entry_date=self.invoice_date, user=user, reference=self.invoice_number,
        )

    def __str__(self):
        return f"SINV-{self.pk} | JC-{self.job_card_id} — Rs.{self.final_amount}"

    def calculate_totals(self):
        """Recalculate all totals from related labor, spares, and outwork."""
        self.labor_total = (
            self.job_card.labor_charges.aggregate(total=Sum('labor_cost'))['total']
            or Decimal('0.00')
        )

        # Spares total comes from submitted spares.SparesIssueAlteration records
        # linked to this job card -- the real spares-issue workflow the app
        # actually uses. (NOT a placeholder: this used to be hardcoded to 0.)
        self.spares_total = Decimal('0.00')
        try:
            from spares.models import SparesIssueAlteration
            self.spares_total = (
                SparesIssueAlteration.objects.filter(
                    job_card=self.job_card, status='submitted'
                ).aggregate(total=Sum('spares_total'))['total']
                or Decimal('0.00')
            )
        except Exception:
            logger.error(
                'ServiceInvoice.calculate_totals(): failed to sum spares_total '
                'for job_card=%s, defaulting to 0', self.job_card_id, exc_info=True
            )

        # Outwork total sums BOTH real outwork workflows this app has, not
        # just one -- OutworkEntry is NOT orphaned (a prior version of this
        # method assumed it was and dropped it entirely): it has its own
        # live, routed create view (service:outwork_create) linked from
        # jobcard_detail.html, and real job cards have real OutworkEntry.cost
        # data recorded through it, alongside job cards that use the newer
        # OutworkEntryIssue/OutworkEntryReturn docstatus-based pair. Summing
        # only one source silently drops real outwork charges recorded
        # through whichever workflow wasn't summed.
        legacy_outwork_total = (
            self.job_card.outwork_entries.aggregate(total=Sum('cost'))['total']
            or Decimal('0.00')
        )
        returned_outwork_total = (
            self.job_card.outwork_returns.filter(
                docstatus=OutworkEntryReturn.DocStatus.SUBMITTED
            ).aggregate(total=Sum('total'))['total']
            or Decimal('0.00')
        )
        self.outwork_total = legacy_outwork_total + returned_outwork_total

        subtotal       = self.labor_total + self.spares_total + self.outwork_total
        self.subtotal  = subtotal

        # GAP 12: read GST rate from CompanySettings
        gst_rate = Decimal('18')
        try:
            from accounts.models import CompanySettings
            gst_rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
        except Exception:
            logger.error(
                'ServiceInvoice.calculate_totals(): failed to read gst_rate from '
                'CompanySettings, defaulting to 18%%', exc_info=True
            )
        self.gst_amount = (subtotal * gst_rate / Decimal('100')).quantize(Decimal('0.01'))

        # GAP 11: auto-apply ServiceDiscountMaster (if no manual discount)
        if (not self.discount_amount) and self.job_card.service_appointment_id:
            try:
                stype = self.job_card.service_appointment.service_type
                if stype:
                    # service_type is now a masters.ServiceTypeMaster FK (was a
                    # plain string) -- ServiceDiscountMaster.service_type is
                    # still a free-text CharField, so match on stype.name.
                    sdm = ServiceDiscountMaster.objects.filter(
                        service_type=stype.name, is_active=True
                    ).first()
                    if sdm and sdm.discount_percent:
                        self.discount_amount = (
                            subtotal * sdm.discount_percent / Decimal('100')
                        ).quantize(Decimal('0.01'))
            except Exception:
                logger.error(
                    'ServiceInvoice.calculate_totals(): failed to auto-apply '
                    'ServiceDiscountMaster for job_card=%s', self.job_card_id, exc_info=True
                )

        self.final_amount = subtotal + self.gst_amount - (self.discount_amount or Decimal('0.00'))
        self.save(update_fields=[
            'labor_total', 'spares_total', 'outwork_total',
            'subtotal', 'gst_amount', 'final_amount', 'discount_amount',
        ])


class ServiceInvoicePayment(models.Model):
    """Reference: 'Service Invoice Payment Table' -- multi-mode payment
    receipts against one Service Invoice (a service invoice can be settled
    across several cash/bank payments). Tier 9b main-nav findings,
    docs/audit/TIER9B_MAIN_NAV_FINDINGS.md."""
    invoice = models.ForeignKey(ServiceInvoice, on_delete=models.CASCADE, related_name='service_invoice_payments')
    payment_mode = models.CharField(max_length=10, choices=[('cash', 'Cash'), ('bank', 'Bank')])
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    to_account = models.ForeignKey('masters.Account', on_delete=models.PROTECT, related_name='+', verbose_name='To Account')
    ref_no = models.CharField(max_length=100, blank=True, verbose_name='Ref No')
    ref_date = models.DateField(null=True, blank=True, verbose_name='Ref Date')
    payment_done = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.invoice} — {self.get_payment_mode_display()} Rs.{self.amount}"


class LaborCharge(models.Model):
    job_card     = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name='labor_charges'
    )
    service_name = models.CharField(max_length=255)
    labor_cost   = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['service_name']
        verbose_name_plural = 'Labor Charges'

    def __str__(self):
        return f"{self.service_name} — Rs.{self.labor_cost} (JC-{self.job_card_id})"


class OutworkEntry(models.Model):
    class Status(models.TextChoices):
        ISSUED   = 'issued',   'Issued'
        RETURNED = 'returned', 'Returned'

    job_card         = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name='outwork_entries'
    )
    vendor_name      = models.CharField(max_length=255)
    work_description = models.TextField()
    issued_at        = models.DateTimeField(auto_now_add=True)
    returned_at      = models.DateTimeField(null=True, blank=True)
    cost             = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    status           = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED
    )
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-issued_at']
        verbose_name_plural = 'Outwork Entries'

    def __str__(self):
        return f"Outwork-{self.pk} | JC-{self.job_card_id} — {self.vendor_name}"


# ---------------------------------------------------------------------------
# Warranty Claim
# ---------------------------------------------------------------------------

class WarrantyClaim(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = 'submitted', 'Submitted'
        APPROVED  = 'approved',  'Approved'
        REJECTED  = 'rejected',  'Rejected'
        SETTLED   = 'settled',   'Settled'

    job_card        = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name='warranty_claims'
    )
    claim_number    = models.CharField(max_length=100, blank=True, unique=True)
    claim_date      = models.DateField(auto_now_add=True)
    description     = models.TextField()
    claimed_amount  = models.DecimalField(max_digits=10, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status          = models.CharField(
        max_length=20, choices=Status.choices,
        default=Status.SUBMITTED
    )
    notes           = models.TextField(blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Warranty Claims'

    def save(self, *args, **kwargs):
        if not self.claim_number:
            with transaction.atomic():
                last = WarrantyClaim.objects.select_for_update().order_by('-id').first()
                num  = (last.id + 1) if last else 1
                self.claim_number = f"WC-{num:05d}"
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.claim_number


class ServiceFeedback(models.Model):
    """Reference's 'Service Feed Back' doctype -- a post-service customer
    satisfaction survey per Job Card. DEVIATIONS.md: nothing in the Django
    service app captured customer satisfaction after a job card was
    completed/invoiced -- this feature didn't exist at all."""
    job_card    = models.OneToOneField(JobCard, on_delete=models.CASCADE, related_name='feedback')
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='service_feedbacks_recorded',
    )
    remarks     = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Service Feedbacks'

    def __str__(self):
        return f"Feedback for {self.job_card}"


class ServiceFeedbackResponse(models.Model):
    """One row per masters.ServiceFeedbackQuestion answered on a
    ServiceFeedback -- either a Yes/No or a 1-5 rating, matching the
    question's own question_type."""
    feedback      = models.ForeignKey(ServiceFeedback, on_delete=models.CASCADE, related_name='responses')
    question      = models.ForeignKey('masters.ServiceFeedbackQuestion', on_delete=models.PROTECT, related_name='+')
    answer_yes_no = models.BooleanField(null=True, blank=True)
    answer_rating = models.IntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )

    class Meta:
        ordering = ['question__display_order']
        unique_together = [['feedback', 'question']]

    def __str__(self):
        return f"{self.question} — {self.answer_yes_no if self.answer_rating is None else self.answer_rating}"


# ---------------------------------------------------------------------------
# Insurance Estimation
# ---------------------------------------------------------------------------

class InsuranceEstimation(DocStatusMixin, models.Model):
    """Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    reference's 'Insurance Estimation Master' is Submittable (has
    amended_from) with a customer-accept/reject workflow and an
    insurance-approval status distinct from the internal estimation
    status. DocStatusMixin added -- 1 pre-existing dev-DB row, confirmed
    harmless (new columns nullable/default, no backfill needed). The
    reference's complaints/engine/lights/chasis vehicle-condition child
    tables (the same shape already built for used vehicles under
    UsedVehicleComplaintDetail/EngineDetailRow/LightDetail/ChasisDetailRow)
    are NOT duplicated here for the new-vehicle service flow -- a real,
    acknowledged remaining gap, not silently dropped."""
    class Status(models.TextChoices):
        DRAFT    = 'draft',    'Draft'
        SENT     = 'sent',     'Sent to Insurance'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    class ServiceStart(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    class InsuranceStatus(models.TextChoices):
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    job_card          = models.ForeignKey(
        JobCard,
        on_delete=models.CASCADE,
        related_name='insurance_estimations'
    )
    insurance_company = models.CharField(max_length=200)
    policy_number     = models.CharField(max_length=100, blank=True)
    estimation_date   = models.DateField(auto_now_add=True)
    labour_estimate   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    spares_estimate   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_estimate    = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    approved_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status            = models.CharField(
        max_length=20, choices=Status.choices,
        default=Status.DRAFT
    )
    notes             = models.TextField(blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    # Reference fields added additively (Tier 9b)
    customer_reject = models.BooleanField(default=False)
    customer_reject_date = models.DateField(null=True, blank=True)
    service_start = models.CharField(max_length=3, blank=True, choices=ServiceStart.choices)
    service_based_on = models.CharField(max_length=20, blank=True, choices=[('insurance', 'Insurance'), ('customer', 'Customer')])
    remarks = models.TextField(blank=True)
    insurance_rejected = models.BooleanField(default=False)
    insurance_rejected_date = models.DateField(null=True, blank=True)
    insurance_status = models.CharField(max_length=20, blank=True, choices=InsuranceStatus.choices, verbose_name='Insurance Status')
    service_invoice = models.ForeignKey('ServiceInvoice', on_delete=models.SET_NULL, null=True, blank=True, related_name='insurance_estimations')
    # Tier 9b round 17 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    estimation_date = models.DateField(null=True, blank=True, verbose_name='Date')
    estimation_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    status_change = models.BooleanField(default=False)


    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Insurance Estimations'

    def save(self, *args, **kwargs):
        self.total_estimate = (self.labour_estimate or 0) + (self.spares_estimate or 0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"IE-{self.pk} | JC-{self.job_card_id}"


# ---------------------------------------------------------------------------
# Service Discount Master
# ---------------------------------------------------------------------------

class ServiceDiscountMaster(models.Model):
    service_type     = models.CharField(max_length=100, unique=True)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    is_active        = models.BooleanField(default=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['service_type']
        verbose_name_plural = 'Service Discount Master'

    def __str__(self):
        return f"{self.service_type} — {self.discount_percent}%"


# ---------------------------------------------------------------------------
# GAP 14 — Job Card Revisit
# ---------------------------------------------------------------------------

class JobCardRevisit(models.Model):
    job_card          = models.OneToOneField(
        JobCard, on_delete=models.CASCADE, related_name='revisit'
    )
    revisit_date      = models.DateField(null=True, blank=True, verbose_name='Date')
    next_service_km   = models.IntegerField(help_text="Odometer reading for next service")
    next_service_days = models.IntegerField(help_text="Days until next service")
    next_service_date = models.DateField(null=True, blank=True)
    notes             = models.TextField(blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.next_service_days and not self.next_service_date:
            from datetime import timedelta
            base = self.job_card.created_at.date() if self.job_card.created_at else None
            if base:
                self.next_service_date = base + timedelta(days=self.next_service_days)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Revisit JC-{self.job_card_id} at {self.next_service_km}km"


# ---------------------------------------------------------------------------
# GAP 15 — Job Card Service Childs (Sub-tasks)
# ---------------------------------------------------------------------------

class JobCardServiceChild(models.Model):
    class Status(models.TextChoices):
        PENDING     = 'pending',     'Pending'
        IN_PROGRESS = 'in_progress', 'In Progress'
        COMPLETED   = 'completed',   'Completed'
        SKIPPED     = 'skipped',     'Skipped'

    job_card     = models.ForeignKey(
        JobCard, on_delete=models.CASCADE, related_name='service_childs'
    )
    task_name    = models.CharField(max_length=200)
    description  = models.TextField(blank=True)
    assigned_to  = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True
    )
    status       = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.task_name} — {self.status}"


# ---------------------------------------------------------------------------
# GAP 23 — Customer Call Log
# ---------------------------------------------------------------------------

class CustomerCall(models.Model):
    class Outcome(models.TextChoices):
        INTERESTED     = 'interested',     'Interested'
        NOT_INTERESTED = 'not_interested', 'Not Interested'
        CALLBACK       = 'callback',       'Callback Later'
        NO_ANSWER      = 'no_answer',      'No Answer'
        BOOKED         = 'booked',         'Appointment Booked'

    customer_vehicle = models.ForeignKey(
        'customer_vehicles.CustomerVehicle',
        on_delete=models.CASCADE, related_name='calls'
    )
    called_by       = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    call_date       = models.DateTimeField(auto_now_add=True)
    purpose         = models.CharField(max_length=200)
    notes           = models.TextField(blank=True)
    outcome         = models.CharField(max_length=20, choices=Outcome.choices)
    next_call_date  = models.DateField(null=True, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-call_date']

    def __str__(self):
        return f"Call-{self.pk} | {self.customer_vehicle} — {self.outcome}"


# ---------------------------------------------------------------------------
# GAP 26 — Insurance Claim
# ---------------------------------------------------------------------------

class InsuranceClaim(DocStatusMixin, models.Model):
    """Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    reference's 'Insurance Claim' is Submittable (has amended_from) with a
    cashless-claim/survey/parts/work-date workflow and separate
    credit-to-SS vs. credit-to-customer settlement tracking. DocStatusMixin
    added -- 0 pre-existing dev-DB rows, no backfill risk."""
    class Status(models.TextChoices):
        SUBMITTED    = 'submitted',    'Submitted'
        UNDER_REVIEW = 'under_review', 'Under Review'
        APPROVED     = 'approved',     'Approved'
        REJECTED     = 'rejected',     'Rejected'
        SETTLED      = 'settled',      'Settled'

    job_card             = models.ForeignKey(
        JobCard, on_delete=models.CASCADE, related_name='insurance_claims'
    )
    insurance_estimation = models.ForeignKey(
        InsuranceEstimation, on_delete=models.SET_NULL, null=True, blank=True
    )
    claim_number      = models.CharField(max_length=100)
    insurance_company = models.CharField(max_length=200)
    policy_number     = models.CharField(max_length=100)
    claim_amount      = models.DecimalField(max_digits=10, decimal_places=2)
    approved_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status            = models.CharField(
        max_length=20, choices=Status.choices, default=Status.SUBMITTED
    )
    settlement_date   = models.DateField(null=True, blank=True)
    notes             = models.TextField(blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    # Reference fields added additively (Tier 9b)
    branch = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    service_invoice = models.ForeignKey('ServiceInvoice', on_delete=models.SET_NULL, null=True, blank=True, related_name='insurance_claims')
    # Tier 9b round 17 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    claim_date = models.DateField(null=True, blank=True, verbose_name='Date')
    has_insurance = models.BooleanField(default=False)
    estimation_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    advance_payment = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    old_parts_and_new_parts_photo_by_surveyor = models.BooleanField(default=False)
    final_approval_by_surveyor = models.BooleanField(default=False)

    is_cashless = models.BooleanField(default=False, verbose_name='Is Cashless')
    survey_inspection_date = models.DateField(null=True, blank=True)
    insurance_sanction_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    final_approval_date = models.DateField(null=True, blank=True, verbose_name='Final Approval By Surveyor')
    parts_order_date = models.DateField(null=True, blank=True)
    parts_receive_date = models.DateField(null=True, blank=True)
    work_start_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    refund_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    customer_payable_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    # Settlement routing: the amount is credited either to the dealership
    # (SS) or refunded to the customer directly -- mutually exclusive in
    # the reference, kept as two independent flags to match its shape.
    credit_to_dealership = models.BooleanField(default=True, verbose_name='Ins Amount Credit to SS')
    credit_to_customer = models.BooleanField(default=False, verbose_name='Ins Amount Credit to Customer')
    insurance_credit_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    insurance_amount_credited_account = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    insurance_amount_credited_ledger_no = models.CharField(max_length=100, blank=True)
    customer_refund_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    ref_no = models.CharField(max_length=100, blank=True, verbose_name='Ref No')
    ref_date = models.DateField(null=True, blank=True, verbose_name='Ref Date')

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        # Reference (Insurance Claim.before_save): "Please Check Check Box Ins
        # Amount Credit to SS or Ins Amount Credit to Customer". The settlement
        # has to go somewhere, and to exactly one place.
        from django.core.exceptions import ValidationError
        if self.credit_to_dealership == self.credit_to_customer:
            raise ValidationError(
                'Check exactly one of "Ins Amount Credit to SS" or '
                '"Ins Amount Credit to Customer".'
            )

    def submit(self, user):
        # Reference (Insurance Claim.before_submit): a claim cannot be submitted
        # without its settlement details -- which account the insurer credited,
        # a positive credited amount, and the payment reference.
        missing = []
        if not self.insurance_amount_credited_account_id:
            missing.append('insurance amount credited account')
        if not self.insurance_credit_amount or self.insurance_credit_amount <= 0:
            missing.append('a credited amount greater than zero')
        if not self.ref_no:
            missing.append('ref no')
        if not self.ref_date:
            missing.append('ref date')
        if missing:
            raise ValueError(
                'Cannot submit this insurance claim -- missing ' + ', '.join(missing) + '.'
            )
        super().submit(user)

    def __str__(self):
        return f"IC-{self.pk} | {self.claim_number}"


# ---------------------------------------------------------------------------
# Tier 9b main-nav findings: reference's 'Inspay Creation' -- an insurance
# payment BATCH document (header + 'Ins Pay Party' child rows, one per
# sales order), structurally the same shape as rto.RegpayCreation. The
# original automated pass had mis-mapped it to masters.InsPayBaseAmount (a
# simple lookup catalog, not a payment doctype) -- confirmed genuinely
# absent, built from scratch. See docs/audit/DEVIATIONS.md.
# ---------------------------------------------------------------------------

class InspayCreation(DocStatusMixin, PaymentCollectionMixin, models.Model):
    # Revenue bridge (behaviour parity): the reference raises a Sales Invoice
    # for this document on submit. See billing.post_source_revenue.
    invoice = models.ForeignKey(
        'billing.Invoice', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )

    class PayType(models.TextChoices):
        ADJUSTMENT = 'adjustment', 'Adjustment'

    entry_date       = models.DateField(null=True, blank=True, verbose_name='Date')
    branch           = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_type         = models.CharField(max_length=20, choices=PayType.choices, default=PayType.ADJUSTMENT, blank=True, verbose_name='Type')
    pay_from_account = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    supplier         = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='inspay_creations')
    pay_mode         = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    invoice_no       = models.CharField(max_length=100, blank=True)
    pay_to_account   = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    total_party      = models.IntegerField(default=0, blank=True)
    transaction_charges = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    pending_amount   = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_status   = models.CharField(
        max_length=20,
        choices=[('unpaid', 'Unpaid'), ('completed', 'Completed')],
        default='unpaid',
    )
    created_at       = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def postpaid_limit():
        """The configured ceiling for post-paid insurance suppliers, or None.

        None means "nobody has configured this yet", which is NOT the same as a
        zero limit: on a fresh install no row exists, and reading that as nil
        headroom would refuse every Inspay Creation on day one. Callers must
        treat None as "no gate", never as 0.

        The reference's `Post Paid Insurance Supplier Limit` is a Single doctype
        -- exactly one record, with `supplier_type` a free-text label defaulting
        to "Post Paid" rather than a link to anything. It therefore cannot select
        a row per supplier, and this Django table (which can hold several rows)
        takes the most recently created one as the effective setting, matching
        the one-record semantics of the Single.
        """
        from masters.models import PostPaidInsuranceSupplierLimit
        row = PostPaidInsuranceSupplierLimit.objects.order_by('-created_at', '-pk').first()
        return row.limit_amount if row else None

    def postpaid_exposure(self):
        """What this supplier would be carrying if this document were submitted:
        the outstanding balance of their other submitted Inspay Creations, plus
        this one's.

        Outstanding is DERIVED (batch total less payments actually completed)
        rather than read from the stored `pending_amount`, for the same reason
        `PaymentCollectionMixin` exists at all: a stored balance is only as good
        as the last thing that wrote it, and a credit gate that lets money
        through on a stale figure is worse than no gate. Done in two queries
        rather than per-document, so a supplier with years of history does not
        turn one submit into hundreds of round trips.
        """
        from decimal import Decimal

        from billing.models import Payment

        siblings = list(
            InspayCreation.objects
            .filter(supplier_id=self.supplier_id, docstatus=self.DocStatus.SUBMITTED)
            .exclude(pk=self.pk)
            .values_list('pk', 'total_amount')
        )
        doctype, _ = self.payment_reference
        received = {
            row['reference_docname']: row['total']
            for row in Payment.objects
            .filter(reference_doctype=doctype,
                    reference_docname__in=[str(pk) for pk, _ in siblings],
                    payment_status=Payment.PaymentStatus.COMPLETED)
            .values('reference_docname')
            .annotate(total=models.Sum('amount'))
        }
        exposure = Decimal('0')
        for pk, total in siblings:
            # Floored per document, not on the sum: over-collecting one document
            # is not credit headroom on another.
            outstanding = (total or Decimal('0')) - (received.get(str(pk)) or Decimal('0'))
            if outstanding > 0:
                exposure += outstanding
        # A cancelled document owes nothing, so it must not inflate the figure the
        # detail page shows. It cannot affect the gate itself -- submit() only
        # runs from Draft -- but the same number is displayed, and a cancelled
        # batch counted against a supplier's headroom would read as a live debt.
        if not self.is_cancelled:
            own = (self.collectable_total - self.advance_already_paid - self.amount_received)
            if own > 0:
                exposure += own
        return exposure

    def assert_within_postpaid_limit(self):
        """Reference `Inspay Creation.before_submit` -> `inspay_supplier_credit_balance`:
        a post-paid insurance supplier pushed past their limit is refused and told
        to settle the pending amount first.

        Only the post-paid half of that reference call is reproduced. Its prepaid
        half compares the supplier's account credit balance against the pending
        amount, and this app has no running party balance to compare against --
        the accounts-payable gap already recorded in DEVIATIONS.md. A gate that
        silently passed everything would read as implemented; refusing to guess
        is the honest option.
        """
        if not self.supplier_id or self.supplier.is_prepaid_supplier:
            return
        limit = self.postpaid_limit()
        if limit is None:
            return
        exposure = self.postpaid_exposure()
        if exposure > limit:
            raise ValueError(
                f'{self.supplier} is a Post Paid Insurance Supplier. Amount limit '
                f'is {limit}, but this would take the total to {exposure}. Collect '
                f'the pending insurance amount before submitting this one.'
            )

    def submit(self, user):
        # The credit gate lives here rather than in the view or the form because
        # submit() is the only door out of Draft: the shell, a management command
        # and any future importer all pass through it, and it is also what
        # recognises the revenue below. A check on the view would be one code
        # path's worth of protection; clean() would not fire at all, since it runs
        # when the draft is saved and not on the submit transition.
        self.assert_within_postpaid_limit()
        # Reference raises a Sales Invoice for this document on submit
        # (see billing.post_source_revenue). Posted after super() so a
        # rejected submit never recognises revenue.
        super().submit(user)
        from billing.models import post_source_revenue
        post_source_revenue(self, 'IP-INV', self.total_amount, customer=None)

    def clean(self):
        # Reference (Inspay Creation.before_save): both payment fields are mandatory
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.pay_type:
            errors['pay_type'] = 'Please select payment type.'
        if not self.pay_mode_id:
            errors['pay_mode'] = 'Please select payment mode.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"INSPAY-{self.pk} | {self.supplier}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Inspay Creations'


class InspayCreationItem(models.Model):
    """Reference's 'Ins Pay Party' child row -- one sales order per row
    within a single Inspay Creation batch."""
    inspay       = models.ForeignKey(InspayCreation, on_delete=models.CASCADE, related_name='items')
    sales_order  = models.ForeignKey('sales.VehicleSalesOrder', on_delete=models.PROTECT, related_name='inspay_creation_items')
    party_name   = models.CharField(max_length=200, blank=True)
    vehicle_name = models.CharField(max_length=200, blank=True)
    vehicle_code = models.CharField(max_length=50, blank=True)
    amount       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    profit       = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return f"{self.inspay} | {self.sales_order}"

    class Meta:
        verbose_name_plural = 'Inspay Creation Items'


# ---------------------------------------------------------------------------
# GAP 30 — Additional Work Approval
# ---------------------------------------------------------------------------

class AdditionalWorkApproval(models.Model):
    class Status(models.TextChoices):
        PENDING  = 'pending',  'Pending Approval'
        SENT     = 'sent',     'Sent to Customer'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    job_card           = models.ForeignKey(
        JobCard, on_delete=models.CASCADE, related_name='additional_approvals'
    )
    description        = models.TextField(help_text="Description of additional work needed")
    estimated_labour   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    estimated_spares   = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    estimated_total    = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    customer_response  = models.TextField(blank=True)
    status             = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    sent_at            = models.DateTimeField(null=True, blank=True)
    responded_at       = models.DateTimeField(null=True, blank=True)
    created_at         = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        self.estimated_total = (self.estimated_labour or 0) + (self.estimated_spares or 0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"AWA-{self.pk} | JC-{self.job_card_id} — {self.status}"


# ---------------------------------------------------------------------------
# FEATURE 4 — Service Reminder Auto-Generation
# ---------------------------------------------------------------------------

class ServiceReminder(models.Model):
    class Status(models.TextChoices):
        PENDING        = 'pending',        'Pending Call'
        CALLED         = 'called',         'Called'
        BOOKED         = 'booked',         'Appointment Booked'
        NOT_INTERESTED = 'not_interested', 'Not Interested'
        NO_ANSWER      = 'no_answer',      'No Answer'

    REMINDER_TYPE_CHOICES = [
        ('free_service',    'Free Service Due'),
        ('paid_service',    'Paid Service Due'),
        ('insurance_expiry','Insurance Expiry'),
        ('amc_renewal',     'AMC Renewal'),
        ('warranty_expiry', 'Warranty Expiry'),
    ]

    customer_vehicle = models.ForeignKey(
        'customer_vehicles.CustomerVehicle',
        on_delete=models.CASCADE, related_name='service_reminders'
    )
    reminder_date    = models.DateField()
    reminder_type    = models.CharField(max_length=50, choices=REMINDER_TYPE_CHOICES)
    due_km           = models.IntegerField(null=True, blank=True)
    notes            = models.TextField(blank=True)
    status           = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    assigned_to      = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='service_reminders'
    )
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['reminder_date']

    def __str__(self):
        return f"SR-{self.pk} | {self.customer_vehicle} | {self.reminder_type}"


# ---------------------------------------------------------------------------
# ERP Alignment — Vehicle Service Master
# ---------------------------------------------------------------------------

class VehicleServiceMaster(models.Model):
    # Tier 9b round 18 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    branch = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    bike_model   = models.OneToOneField(
        'customers.BikeModel',
        on_delete=models.CASCADE,
        related_name='service_master',
        verbose_name='Vehicle / Bike Model'
    )
    vehicle_code = models.CharField(max_length=50, blank=True, default='', verbose_name='Vehicle Code')

    class Meta:
        verbose_name = 'Vehicle Service Master'

    def __str__(self):
        return f'{self.bike_model.model_name} Service Schedule'


class VehicleServiceSchedule(models.Model):
    SERVICE_TYPES = [
        ('Free Service 1', 'Free Service 1'),
        ('Free Service 2', 'Free Service 2'),
        ('Free Service 3', 'Free Service 3'),
        ('Paid Service', 'Paid Service'),
        ('General Checkup', 'General Checkup'),
    ]
    master             = models.ForeignKey(
        VehicleServiceMaster,
        on_delete=models.CASCADE,
        related_name='schedules'
    )
    service_type       = models.CharField(max_length=100, choices=SERVICE_TYPES, verbose_name='Service Type')
    days_from_purchase = models.IntegerField(verbose_name='Service Days from Purchase')
    km_from_purchase   = models.IntegerField(verbose_name='Service KM from Purchase')

    class Meta:
        ordering = ['days_from_purchase']
        verbose_name = 'Service Schedule'

    def __str__(self):
        return f'{self.master} — {self.service_type}'


# ---------------------------------------------------------------------------
# Phase 2 — Reference-parity workshop stage documents. The reference ERP
# implements each workshop stage as its own separate Submittable document
# linking back to the Job Card (not just a single status field). Submitting
# each stage document advances JobCard.service_status via a post_save signal,
# same pattern as sales.models.on_delivery_created from Phase 1.
# ---------------------------------------------------------------------------

def _advance_job_card_status(job_card, new_status):
    if job_card.service_status != new_status:
        job_card.service_status = new_status
        job_card.save(update_fields=['service_status'])


STAGE_ORDER = [
    JobCard.ServiceStatus.PENDING,
    JobCard.ServiceStatus.WATER_WASH,
    JobCard.ServiceStatus.IN_BAY,
    JobCard.ServiceStatus.IN_PROGRESS,
    JobCard.ServiceStatus.OUTWORK,
    JobCard.ServiceStatus.FINAL_INSPECTION,
    JobCard.ServiceStatus.READY,
    JobCard.ServiceStatus.INVOICED,
]


def check_stage_order(job_card, required_min_status):
    """Raise ValidationError if job_card hasn't yet reached required_min_status
    in the pipeline. Called from each stage-create view before allowing a
    new stage document — the reference's chain-of-Submittable-documents
    design implicitly enforces this ordering; this app's single-status-field
    reimplementation needs an explicit check for the same guarantee."""
    from django.core.exceptions import ValidationError
    current_idx = STAGE_ORDER.index(job_card.service_status)
    required_idx = STAGE_ORDER.index(required_min_status)
    if current_idx < required_idx:
        raise ValidationError(
            f"This Job Card is at '{job_card.get_service_status_display()}' — "
            f"it must reach '{dict(JobCard.ServiceStatus.choices)[required_min_status]}' first."
        )


class WaterWashDone(DocStatusMixin, models.Model):
    job_card        = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='water_wash_entries')
    register_number = models.CharField(max_length=50, blank=True)
    vehicle_code    = models.CharField(max_length=100, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Water Wash Done'

    def __str__(self):
        return f"WWD-{self.pk} | JC-{self.job_card_id}"


class BayInCreation(DocStatusMixin, models.Model):
    job_card     = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='bay_in_entries')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    mechanic     = models.ForeignKey(
        'masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='bay_in_entries', help_text='Filtered to supplier_group=Labor'
    )
    vehicle_code = models.CharField(max_length=100, blank=True)
    vehicle_name = models.CharField(max_length=200, blank=True)
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    register_no  = models.CharField(max_length=50, blank=True)
    date_time    = models.DateTimeField()
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Bay In Creation'
        verbose_name_plural = 'Bay In Creations'

    def __str__(self):
        return f"BAYIN-{self.pk} | JC-{self.job_card_id}"


class BayOutCreation(DocStatusMixin, models.Model):
    job_card     = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='bay_out_entries')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    mechanic     = models.ForeignKey(
        'masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='bay_out_entries'
    )
    vehicle_code = models.CharField(max_length=100, blank=True)
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    vehicle_name = models.CharField(max_length=200, blank=True)
    vehicle_number = models.CharField(max_length=50, blank=True)
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    remarks      = models.TextField()
    date_time    = models.DateTimeField()
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Bay Out Creation'
        verbose_name_plural = 'Bay Out Creations'

    def __str__(self):
        return f"BAYOUT-{self.pk} | JC-{self.job_card_id}"


class FinalInspection(DocStatusMixin, models.Model):
    job_card                 = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='final_inspections')
    rework                   = models.BooleanField(default=False)
    vehicle_name             = models.CharField(max_length=200, blank=True)
    chasis_number            = models.CharField(max_length=100, blank=True)
    mechanic_name            = models.CharField(max_length=200, blank=True)
    register_number          = models.CharField(max_length=50, blank=True)
    final_inspection_remarks = models.TextField()
    revisit                  = models.BooleanField(default=False)
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md).
    # NOTE: the reference's complaints_table/supervisor_recomment/
    # labor_charges/spares_used/out_work_entry_lists child tables (a QC
    # snapshot of what was checked/used at the final-inspection checkpoint)
    # are NOT duplicated here -- JobCard already tracks labor charges,
    # spares issues, and outwork entries directly, and ServiceInvoice
    # aggregates totals from those same sources. A real, acknowledged
    # remaining gap if the reference's intent is a point-in-time inspection
    # snapshot distinct from the live job card state, not fixed this pass.
    out_work_remarks         = models.TextField(blank=True, verbose_name='Bay Out Remarks')
    spares_total_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at               = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Final Inspections'

    def submit(self, user):
        # Reference (Final Inspection.before_submit): "Please un check the Rework Check
        # Box.. If All Rework Completed.." and "All complaints could be
        # completed". A final inspection is the sign-off that the vehicle is
        # ready -- signing it off with rework outstanding, or with a complaint
        # still open, defeats the point of the document.
        if self.rework:
            raise ValueError(
                'Uncheck the Rework checkbox before submitting -- rework is still outstanding.'
            )
        open_complaints = self.job_card.complaint_details.exclude(status='completed').count()
        if open_complaints:
            raise ValueError(
                f'All complaints must be completed before submitting ({open_complaints} still open).'
            )
        super().submit(user)

    def __str__(self):
        return f"FI-{self.pk} | JC-{self.job_card_id}"


class OutworkEntryIssue(DocStatusMixin, models.Model):
    class GatePass(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    job_card    = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='outwork_issues')
    entry_date  = models.DateField(null=True, blank=True, verbose_name='Date')
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    branch      = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    vendor_name = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='outwork_issues')
    godown      = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='outwork_issues')
    gate_pass   = models.CharField(max_length=5, choices=GatePass.choices, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    # Guards for the stock movement below: this document is saved several times
    # across its lifecycle, and without them each save would decrement again.
    stock_posted   = models.BooleanField(default=False, editable=False)
    stock_reversed = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Outwork Entry Issues'

    def __str__(self):
        return f"OWI-{self.pk} | JC-{self.job_card_id} — {self.vendor_name}"

    @property
    def total_amount(self):
        return self.work_details.aggregate(t=Sum('total_amount'))['t'] or Decimal('0.00')


class OutworkWorkDetail(models.Model):
    outwork_issue = models.ForeignKey(OutworkEntryIssue, on_delete=models.CASCADE, related_name='work_details')
    work_name     = models.CharField(max_length=200, blank=True)
    party         = models.ForeignKey('customers.Customer', on_delete=models.SET_NULL, null=True, blank=True)
    quantity      = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    tax           = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True, verbose_name='Tax (%)')
    total_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    work_type     = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name_plural = 'Outwork Work Details'

    def clean(self):
        # Reference (Outwork Entry Issue.before_save): "Outwork Amount Couldn't
        # be less than Actual Amount", where the floor comes from Outwork Entry
        # Issue Master. Django stores the work name as text rather than a link,
        # so the lookup is by name -- unique on the master, so it is exact.
        # Free-text work with no catalog row has no floor, matching the
        # reference, whose fetch simply returns nothing.
        from django.core.exceptions import ValidationError

        from masters.models import OutworkEntryIssueMaster

        if not self.work_name or self.amount is None:
            return
        master = OutworkEntryIssueMaster.objects.filter(work_name=self.work_name).first()
        if master and self.amount < master.actual_amount:
            raise ValidationError({
                'amount': f"Outwork amount can't be less than the master's "
                          f'actual amount ({master.actual_amount}).'
            })

    def __str__(self):
        return f"{self.work_name} — Rs.{self.total_amount}"


class OutworkSpareItem(models.Model):
    outwork_issue = models.ForeignKey(OutworkEntryIssue, on_delete=models.CASCADE, related_name='outwork_spares')
    item          = models.ForeignKey('spares.SparesItem', on_delete=models.PROTECT)
    rack          = models.ForeignKey('masters.Rack', on_delete=models.SET_NULL, null=True, blank=True)
    bin           = models.ForeignKey('masters.Bin', on_delete=models.SET_NULL, null=True, blank=True)
    quantity      = models.DecimalField(max_digits=10, decimal_places=3, default=1, blank=True)
    rate          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    sgst          = models.DecimalField(max_digits=5, decimal_places=2, default=9, blank=True)
    cgst          = models.DecimalField(max_digits=5, decimal_places=2, default=9, blank=True)
    total         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Outwork Spare Items'

    def __str__(self):
        return f"{self.item} x {self.quantity}"


class OutworkEntryReturn(DocStatusMixin, models.Model):
    class PaymentType(models.TextChoices):
        ADJUSTMENT = 'adjustment', 'Adjustment'
        CASH       = 'cash',       'Cash'

    outwork_issue     = models.ForeignKey(OutworkEntryIssue, on_delete=models.PROTECT, related_name='returns')
    job_card          = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='outwork_returns')
    branch            = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    entry_date        = models.DateField(null=True, blank=True, verbose_name='Date')
    invoice_no        = models.CharField(max_length=100, blank=True)
    rework            = models.BooleanField(default=False)
    payment_type      = models.CharField(max_length=20, choices=PaymentType.choices, blank=True)
    supplier          = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='outwork_returns')
    pay_mode          = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cash_account      = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='From Account',
    )
    issue_spares_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, blank=True,
        help_text='Snapshot of the linked Outwork Entry Issue spares total, auto-set on save'
    )
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    vendor_used_spares = models.TextField(blank=True, verbose_name='Vendor Given Spares')
    actual_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    billing_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    vendor_spares_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total             = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, blank=True,
        help_text='issue_spares_amount + actual_amount + billing_amount, matching the reference formula'
    )
    discount          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    updated_total     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_status    = models.CharField(
        max_length=20,
        choices=[('unpaid', 'Unpaid'), ('paid', 'Paid')],
        default='unpaid',
    )
    pending_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Outwork Entry Returns'

    def clean(self):
        # Reference (Outwork Entry Return.before_save): payment type is
        # mandatory, and "Vendor amount couldn't be less than Outwork Issue
        # amount" -- paying the vendor less than the work that was sent out
        # means either this return or the issue is wrong, so the reference
        # refuses rather than guessing which.
        #
        # Only compared when actual_amount is positive: a not-yet-priced return
        # is a draft, not a violation. That matches the reference's own
        # `if(frm.doc.actual_amount > 0)` guard.
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.payment_type:
            errors['payment_type'] = 'Please select payment type.'
        if self.actual_amount and self.actual_amount > 0 and self.outwork_issue_id:
            issued = self.outwork_issue.total_amount
            if issued and self.actual_amount < issued:
                errors['actual_amount'] = (
                    f"Vendor amount can't be less than the outwork issue amount ({issued})."
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"OWR-{self.pk} | JC-{self.job_card_id}"

    def save(self, *args, **kwargs):
        if self.outwork_issue_id:
            self.issue_spares_amount = self.outwork_issue.outwork_spares.aggregate(
                t=Sum('total')
            )['t'] or Decimal('0.00')
        self.total = (self.issue_spares_amount or 0) + (self.actual_amount or 0) + (self.billing_amount or 0)
        super().save(*args, **kwargs)


class OutworkReturnDetail(models.Model):
    outwork_return = models.ForeignKey(OutworkEntryReturn, on_delete=models.CASCADE, related_name='outwork_details')
    work_name      = models.CharField(max_length=200, blank=True)
    quantity       = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Outwork Return Details'

    def __str__(self):
        return f"{self.work_name} — Rs.{self.amount}"


class OutworkReturnSpareItem(models.Model):
    outwork_return = models.ForeignKey(OutworkEntryReturn, on_delete=models.CASCADE, related_name='out_work_issue_spares_list')
    item           = models.ForeignKey('spares.SparesItem', on_delete=models.PROTECT)
    quantity       = models.DecimalField(max_digits=10, decimal_places=3, default=1, blank=True)
    rate           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Outwork Return Spare Items'

    def __str__(self):
        return f"{self.item} x {self.quantity}"


class LaborChargesAlteration(DocStatusMixin, models.Model):
    job_card      = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='labor_alterations')
    branch        = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    entry_date    = models.DateField(null=True, blank=True, verbose_name='Date')
    date_time     = models.CharField(max_length=100, blank=True, verbose_name='Date Time')
    labours_name  = models.ForeignKey(
        'masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='labor_alterations', verbose_name='Labour Name (Spares Used Mechanic)'
    )
    spares_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    labour_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    discount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    updated_total = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Labor Charges Alterations'

    def __str__(self):
        return f"LCA-{self.pk} | JC-{self.job_card_id}"

    @property
    def total_amount(self):
        return self.labor_details.aggregate(t=Sum('total'))['t'] or Decimal('0.00')


class LaborDetailLine(models.Model):
    alteration      = models.ForeignKey(LaborChargesAlteration, on_delete=models.CASCADE, related_name='labor_details')
    labor_name      = models.ForeignKey('masters.LabourWork', on_delete=models.PROTECT, verbose_name='Labor Work')
    quantity        = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount          = models.DecimalField(max_digits=10, decimal_places=2)
    sgst            = models.DecimalField(max_digits=5, decimal_places=2, default=9, blank=True)
    cgst            = models.DecimalField(max_digits=5, decimal_places=2, default=9, blank=True)
    total           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    discount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def clean(self):
        # Reference (Labor Charges Alteration.amount): "The Labor Work Amount
        # cannot be less than the specified amount in Labor Details." A line is
        # discounted through the discount field, not by quietly under-pricing
        # the work. The reference fetches the master over the wire; the FK is
        # right here.
        from django.core.exceptions import ValidationError
        if self.labor_name_id and self.amount is not None:
            floor = self.labor_name.standard_rate or 0
            if self.amount < floor:
                raise ValidationError({
                    'amount': f'The labour amount cannot be less than the standard rate ({floor}).'
                })

    class Meta:
        verbose_name_plural = 'Labor Detail Lines'

    def __str__(self):
        return f"{self.labor_name} — Rs.{self.total}"


class LaborSpareItem(models.Model):
    alteration = models.ForeignKey(LaborChargesAlteration, on_delete=models.CASCADE, related_name='spares_used')
    item       = models.ForeignKey('spares.SparesItem', on_delete=models.PROTECT)
    quantity   = models.DecimalField(max_digits=10, decimal_places=3, default=1, blank=True)
    rate       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Labor Spare Items'

    def __str__(self):
        return f"{self.item} x {self.quantity}"


class LaborChargeRemove(models.Model):
    """Reference's 'Labor Charge Removes' child table -- tracks labor-work
    lines removed from the alteration during editing, a genuinely distinct
    concept from the live labor_details table (same pattern as
    spares.SparesIssueAlterationDeletedItem, not a Frappe modeling
    artifact)."""
    alteration = models.ForeignKey(LaborChargesAlteration, on_delete=models.CASCADE, related_name='labor_charge_removes')
    labor_name = models.ForeignKey('masters.LabourWork', on_delete=models.PROTECT, verbose_name='Labor Work')
    quantity   = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Labor Charge Removes'

    def __str__(self):
        return f"{self.alteration} | removed {self.labor_name}"


# ---------------------------------------------------------------------------
# Phase 4 — Job Card inspection-checklist child tables (embedded directly in
# Job Card Creation in the reference, not separate stage documents).
# ---------------------------------------------------------------------------

class ComplaintDetail(models.Model):
    class Status(models.TextChoices):
        PENDING   = 'pending',   'Pending'
        COMPLETED = 'completed', 'Completed'

    job_card           = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='complaint_details')
    customer_complaint = models.ForeignKey('masters.JobcardComplaintMaster', on_delete=models.PROTECT, related_name='+')
    details            = models.TextField(blank=True)
    status              = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    complaint_check_box = models.BooleanField(default=False)
    estimated_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Complaint Details'

    def __str__(self):
        return f"{self.customer_complaint} (JC-{self.job_card_id})"


class JobCardSupervisorObservation(models.Model):
    job_card             = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='supervisor_observations')
    complaint            = models.ForeignKey('masters.JobcardSupervisorObservationMaster', on_delete=models.PROTECT, related_name='+')
    details              = models.TextField(blank=True)
    complaint_check_box  = models.BooleanField(default=False)
    estimated_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    class Meta:
        verbose_name_plural = 'Job Card Supervisor Observations'

    def __str__(self):
        return f"{self.complaint} (JC-{self.job_card_id})"


class EngineDetailRow(models.Model):
    class Variant(models.TextChoices):
        YES_NO    = 'yes_no',    'Yes/No'
        OK_HI_LOW = 'ok_hi_low', 'OK/High/Low'

    job_card      = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='engine_details')
    variant       = models.CharField(max_length=20, choices=Variant.choices, default=Variant.YES_NO)
    items         = models.CharField(max_length=200, blank=True)
    yes           = models.BooleanField(default=False)
    no            = models.BooleanField(default=False)
    ok            = models.BooleanField(default=False)
    high          = models.BooleanField(default=False)
    low           = models.BooleanField(default=False)
    area_mention  = models.CharField(max_length=200, blank=True)
    yes_status     = models.CharField(max_length=50, blank=True)
    no_status      = models.CharField(max_length=50, blank=True)
    ok_status      = models.CharField(max_length=50, blank=True)
    high_status    = models.CharField(max_length=50, blank=True)
    low_status     = models.CharField(max_length=50, blank=True)
    mention_status = models.CharField(max_length=50, blank=True)

    class Meta:
        verbose_name_plural = 'Engine Detail Rows'

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"


class LightDetail(models.Model):
    job_card = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='light_details')
    items    = models.CharField(max_length=200, blank=True)
    yes      = models.BooleanField(default=False)
    no       = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = 'Light Details'

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"


class ChasisDetailRow(models.Model):
    class Variant(models.TextChoices):
        YES_NO       = 'yes_no',       'Yes/No'
        GOOD_BAD_NA  = 'good_bad_na',  'Good/Bad/NA'
        OK_HI_LOW    = 'ok_hi_low',    'OK/High/Low'

    job_card   = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='chasis_details')
    variant    = models.CharField(max_length=20, choices=Variant.choices, default=Variant.YES_NO)
    items      = models.CharField(max_length=200, blank=True)
    yes        = models.BooleanField(default=False)
    no         = models.BooleanField(default=False)
    ok         = models.BooleanField(default=False)
    high       = models.BooleanField(default=False)
    low        = models.BooleanField(default=False)
    good       = models.BooleanField(default=False)
    bad        = models.BooleanField(default=False)
    na         = models.BooleanField(default=False)
    yes_status  = models.IntegerField(default=0, blank=True)
    no_status   = models.IntegerField(default=0, blank=True)
    good_status = models.IntegerField(default=0, blank=True)
    bad_status  = models.IntegerField(default=0, blank=True)
    na_status   = models.IntegerField(default=0, blank=True)
    ok_status   = models.IntegerField(default=0, blank=True)
    high_status = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = 'Chasis Detail Rows'

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"


# ---- Submit signals: advance JobCard.service_status per reference workflow ----

from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=WaterWashDone)
def on_water_wash_submitted(sender, instance, **kwargs):
    if instance.docstatus == WaterWashDone.DocStatus.SUBMITTED:
        _advance_job_card_status(instance.job_card, JobCard.ServiceStatus.WATER_WASH)


@receiver(post_save, sender=BayInCreation)
def on_bay_in_submitted(sender, instance, **kwargs):
    if instance.docstatus == BayInCreation.DocStatus.SUBMITTED:
        _advance_job_card_status(instance.job_card, JobCard.ServiceStatus.IN_BAY)


@receiver(post_save, sender=BayOutCreation)
def on_bay_out_submitted(sender, instance, **kwargs):
    if instance.docstatus == BayOutCreation.DocStatus.SUBMITTED:
        _advance_job_card_status(instance.job_card, JobCard.ServiceStatus.IN_PROGRESS)


@receiver(post_save, sender=OutworkEntryIssue)
def on_outwork_issue_submitted(sender, instance, **kwargs):
    if instance.docstatus == OutworkEntryIssue.DocStatus.SUBMITTED:
        _advance_job_card_status(instance.job_card, JobCard.ServiceStatus.OUTWORK)


@receiver(post_save, sender=OutworkEntryReturn)
def on_outwork_return_submitted(sender, instance, **kwargs):
    if instance.docstatus == OutworkEntryReturn.DocStatus.SUBMITTED and not instance.rework:
        _advance_job_card_status(instance.job_card, JobCard.ServiceStatus.FINAL_INSPECTION)


@receiver(post_save, sender=FinalInspection)
def on_final_inspection_submitted(sender, instance, **kwargs):
    if instance.docstatus == FinalInspection.DocStatus.SUBMITTED:
        status = JobCard.ServiceStatus.FINAL_INSPECTION if instance.rework else JobCard.ServiceStatus.READY
        _advance_job_card_status(instance.job_card, status)


class LabourWorkVehicleChild(models.Model):
    """Reference: 'Labour Work Vehicle Child' -- a Job Card link row, no
    confirmed parent Table field in the extracted spec (kept standalone).
    Tier 9 deep parity walk, docs/audit/TIER9_DEEP_PARITY_FINDINGS.md."""
    vehicle = models.ForeignKey('customers.VehicleStock', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.vehicle) if self.vehicle_id else f"Labour Work Vehicle Child #{self.pk}"


class ServiceCustomer(models.Model):
    """Reference: 'Service Customer' -- a full customer+vehicle snapshot
    record scoped to the service flow, distinct from customers.Customer/
    VehicleStock (which already model the general-purpose versions). Kept
    as its own record to match the reference 1:1, not deduplicated against
    the general Customer model -- the reference itself treats them as
    separate doctypes with no Link between them."""
    class GSTCategory(models.TextChoices):
        UNREGISTERED       = 'unregistered',        'Unregistered'
        REGISTERED_REGULAR = 'registered_regular',   'Registered Regular'

    customer_name = models.CharField(max_length=200)
    vehicle_code = models.ForeignKey('customers.BikeModel', on_delete=models.PROTECT, related_name='+', verbose_name='Vehicle Code')
    color = models.CharField(max_length=50)
    km = models.PositiveIntegerField(default=0, verbose_name='KM')
    chasis_no = models.CharField(max_length=100, verbose_name='Chasis No')
    register_no = models.CharField(max_length=100, blank=True, verbose_name='Register No')
    engine_no = models.CharField(max_length=100, blank=True, verbose_name='Engine No')
    address_line_1 = models.CharField(max_length=255, verbose_name='Address Line 1')
    address_line_2 = models.CharField(max_length=255, verbose_name='Address Line 2')
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    phone_no = models.CharField(max_length=20, verbose_name='Phone No')
    phone_no_2 = models.CharField(max_length=20, blank=True, verbose_name='Phone No 2')
    email = models.EmailField(blank=True)
    gst_category = models.CharField(max_length=20, choices=GSTCategory.choices, default=GSTCategory.UNREGISTERED)
    gstin = models.CharField(max_length=20, blank=True, verbose_name='GSTIN')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer_name} — {self.chasis_no}"

    class Meta:
        ordering = ['customer_name']


# ---------------------------------------------------------------------------
# Tier 9b main-nav findings: reference's 'Job Card Updated Approve Form' and
# 'Job Card Creation Pre Service Child Items'. See docs/audit/DEVIATIONS.md.
# ---------------------------------------------------------------------------

class JobCardUpdateApproval(DocStatusMixin, models.Model):
    """Reference: 'Job Card Updated Approve Form' -- an approval record for a
    customer contact/address change requested against an existing Job Card,
    keeping the old and new values side by side for audit."""
    job_card         = models.ForeignKey(JobCard, on_delete=models.PROTECT, related_name='update_approvals')
    old_phone_number = models.CharField(max_length=20, blank=True)
    new_phone_number = models.CharField(max_length=20, blank=True)
    old_address      = models.TextField(blank=True)
    address_line_1   = models.CharField(max_length=200, blank=True)
    address_line_2   = models.CharField(max_length=200, blank=True)
    city             = models.CharField(max_length=100, blank=True)
    state            = models.CharField(max_length=100, blank=True)
    pincode          = models.CharField(max_length=10, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def submit(self, user):
        """Reference (Job Card Updated Approve Form.before_submit via
        `permission_approve_jobcard`): approving the change applies it.

        Phase 3k gated the request on the job card and Phase 3m added the
        collision check, but nothing ever wrote the new details onto the
        customer -- the approval was a dead record. The same collision check
        runs here too: an approval sitting in draft while another customer
        takes that number must not go through on submit.
        """
        from customers.models import Customer

        customer = self.job_card.customer_vehicle.customer if self.job_card_id else None
        if customer is None:
            super().submit(user)
            return

        if self.new_phone_number:
            clash = Customer.objects.filter(phone=self.new_phone_number).exclude(
                pk=customer.pk).exists()
            if clash:
                raise ValueError(
                    'That phone number already belongs to another customer.'
                )

        super().submit(user)

        fields = []
        if self.new_phone_number:
            customer.phone = self.new_phone_number
            fields.append('phone')
        # The reference keeps address as separate lines; customers.Customer has
        # one address field, so the approved lines are joined rather than
        # dropped. Blank parts are skipped so an approval that only changes the
        # pincode does not blank the street.
        parts = [p for p in (self.address_line_1, self.address_line_2, self.city,
                             self.state, self.pincode) if p]
        if parts:
            customer.address = ', '.join(parts)
            fields.append('address')
        if fields:
            customer.save(update_fields=fields)

    def __str__(self):
        return f"JCUPD-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Job Card Update Approvals'


class JobCardPreServiceItem(models.Model):
    """Reference: 'Job Card Creation Pre Service Child Items' -- the per-topic
    pre-service inspection checklist row on a Job Card. The reference models
    each verdict as its own independent Check box (a vehicle part can be both
    'ok' and 'mention_area', and a topic may legitimately have none ticked),
    so these are deliberately separate BooleanFields rather than one choice
    field."""
    job_card     = models.ForeignKey(JobCard, on_delete=models.CASCADE, related_name='pre_service_items')
    topic        = models.ForeignKey(
        'masters.JobCardPreServiceTopic', on_delete=models.PROTECT, related_name='+', verbose_name='Parent',
    )
    item         = models.CharField(max_length=200, verbose_name='Items')
    yes          = models.BooleanField(default=False)
    no           = models.BooleanField(default=False)
    ok           = models.BooleanField(default=False)
    high         = models.BooleanField(default=False)
    low          = models.BooleanField(default=False)
    good         = models.BooleanField(default=False)
    bad          = models.BooleanField(default=False)
    na           = models.BooleanField(default=False, verbose_name='N/A')
    mention_area = models.BooleanField(default=False)

    def __str__(self):
        return f"JC-{self.job_card_id} | {self.item}"

    class Meta:
        verbose_name_plural = 'Job Card Pre Service Items'


# ---------------------------------------------------------------------------
# Tier 9b round 17: the reference's vehicle-condition inspection checklist.
#
# The reference models this as EIGHT parallel child doctypes -- engine_table,
# brake_details, fork_details, lights, cables_details, bulb_details, others,
# supervisor_observation -- and repeats that whole set on FOUR parents (Job
# Card Creation, Used Vehicle Job Card, Insurance Claim, Insurance Estimation
# Master), plus Final Inspection. That is 8 x 5 = 40 near-identical tables
# differing only in which section they belong to.
#
# Collapsed here into ONE table with a `section` discriminator and nullable
# parent FKs -- the same shape this codebase already uses for
# vas.VASStockLedger (which collapses the reference's 3 parallel "X Stock"
# doctypes) and used_vehicles.UsedVehicleComplaintDetail (which is already
# shared across two parents by nullable FK). Same capability, one table.
#
# See docs/audit/DEVIATIONS.md.
# ---------------------------------------------------------------------------

class VehicleConditionItem(models.Model):
    class Section(models.TextChoices):
        ENGINE                 = 'engine',                 'Engine'
        BRAKE                  = 'brake',                  'Brake Details'
        FORK                   = 'fork',                   'Fork Details'
        LIGHTS                 = 'lights',                 'Lights'
        CABLES                 = 'cables',                 'Cables Details'
        BULBS                  = 'bulbs',                  'Bulb Details'
        OTHERS                 = 'others',                 'Others'
        SUPERVISOR_OBSERVATION = 'supervisor_observation', 'Supervisor Observation'

    class Condition(models.TextChoices):
        OK      = 'ok',      'OK'
        NOT_OK  = 'not_ok',  'Not OK'
        NA      = 'na',      'N/A'

    # Exactly one parent is set in practice, determined by which inline
    # formset the row is created through -- deliberately not a clean()
    # check, for the same reason documented on
    # used_vehicles.UsedVehicleComplaintDetail: Django assigns an inline
    # formset child's FK only at save() time, after is_valid() has run, so a
    # clean()-level check would reject every legitimate new row.
    job_card             = models.ForeignKey(
        JobCard, on_delete=models.CASCADE, null=True, blank=True, related_name='condition_items',
    )
    used_vehicle_job_card = models.ForeignKey(
        'used_vehicles.UsedVehicleJobCard', on_delete=models.CASCADE, null=True, blank=True,
        related_name='condition_items',
    )
    insurance_claim      = models.ForeignKey(
        'InsuranceClaim', on_delete=models.CASCADE, null=True, blank=True, related_name='condition_items',
    )
    insurance_estimation = models.ForeignKey(
        'InsuranceEstimation', on_delete=models.CASCADE, null=True, blank=True, related_name='condition_items',
    )
    final_inspection     = models.ForeignKey(
        'FinalInspection', on_delete=models.CASCADE, null=True, blank=True, related_name='condition_items',
    )

    section    = models.CharField(max_length=30, choices=Section.choices)
    item_name  = models.CharField(max_length=200)
    condition  = models.CharField(max_length=10, choices=Condition.choices, blank=True)
    remarks    = models.TextField(blank=True)

    def __str__(self):
        return f"{self.get_section_display()} — {self.item_name}"

    class Meta:
        verbose_name_plural = 'Vehicle Condition Items'


@receiver(post_save, sender=OutworkEntryIssue)
def on_outwork_issue_stock(sender, instance, **kwargs):
    """Reference (Outwork Entry Issue.before_submit -> stock_count_update): spares handed to an
    outwork vendor leave the godown.

    Same shape as sales.on_vehicle_fittings_stock, including its stock_posted /
    stock_reversed guards -- this document is saved several times across its
    lifecycle and each save would otherwise decrement again.

    A missing godown moves nothing rather than blocking the submit: the field is
    nullable, and refusing to record work that has physically happened because a
    warehouse was not chosen would be the wrong trade.
    """
    from decimal import Decimal as _D

    from django.db.models import F

    from spares.models import StockLedger

    if not instance.godown_id:
        return

    def _move(sign):
        for line in instance.outwork_spares.all():
            if not line.item_id:
                continue
            ledger, _ = StockLedger.objects.get_or_create(
                item=line.item, warehouse=instance.godown,
                rack=getattr(line, "rack", None), bin=getattr(line, "bin", None),
                defaults={'quantity': 0},
            )
            StockLedger.objects.filter(pk=ledger.pk).update(
                quantity=F('quantity') + sign * _D(line.quantity or 0))

    if instance.docstatus == OutworkEntryIssue.DocStatus.SUBMITTED and not instance.stock_posted:
        _move(-1)
        OutworkEntryIssue.objects.filter(pk=instance.pk).update(stock_posted=True)
        instance.stock_posted = True
    elif (instance.docstatus == OutworkEntryIssue.DocStatus.CANCELLED
            and instance.stock_posted and not instance.stock_reversed):
        _move(+1)
        OutworkEntryIssue.objects.filter(pk=instance.pk).update(stock_reversed=True)
        instance.stock_reversed = True
