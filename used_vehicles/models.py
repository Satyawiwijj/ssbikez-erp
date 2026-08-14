from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import DocStatusMixin, PaymentCollectionMixin


# ---------------------------------------------------------------------------
# Masters
# ---------------------------------------------------------------------------

class ManufacturingCompany(models.Model):
    """Reference: 'Manufacturing Company' master, linked from Add Used Vehicle."""
    name = models.CharField(max_length=200, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Manufacturing Companies'


class UsedVehicleSubGroup(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Used Vehicle Sub Groups'


class UsedVehicleColor(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Used Vehicle Colors'


class UsedVehicleModel(models.Model):
    """Reference doctype: 'Add Used Vehicle' -- the used-bike model catalog
    (analogous to customers.BikeModel, but for pre-owned vehicles)."""
    class VehicleCategory(models.TextChoices):
        MOTORCYCLE = 'motorcycle', 'Motor Cycle'
        SCOOTER    = 'scooter',    'Scooter'
        MOPED      = 'moped',      'Moped'
        OTHER      = 'other',      'Other'

    disabled          = models.BooleanField(default=False)
    code              = models.CharField(max_length=50, unique=True, verbose_name='Used Vehicle Code')
    manufacturer      = models.ForeignKey(ManufacturingCompany, on_delete=models.PROTECT, related_name='used_vehicle_models')
    vehicle_category  = models.CharField(max_length=20, choices=VehicleCategory.choices, default=VehicleCategory.MOTORCYCLE)
    used_vehicle_name = models.CharField(max_length=200)
    model             = models.CharField(max_length=100, blank=True)
    sub_group         = models.ForeignKey(UsedVehicleSubGroup, on_delete=models.PROTECT, related_name='used_vehicle_models')
    created_at        = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.code} — {self.used_vehicle_name}"

    class Meta:
        ordering = ['used_vehicle_name']


class UsedVehicleRegisterNo(models.Model):
    """Reference: 'Used Vehicle Register No Master' -- per-unit pre-owned stock,
    analogous to customers.VehicleStock for new vehicles."""
    class StockStatus(models.TextChoices):
        AVAILABLE = 'available', 'Available'
        RESERVED  = 'reserved',  'Reserved'
        SOLD      = 'sold',      'Sold'

    class WarehouseStatus(models.TextChoices):
        NOT_READY      = 'not_ready',      'Not Ready'
        MAINTENANCE    = 'maintenance',    'Maintenance'
        READY_FOR_SALE = 'ready_for_sale', 'Ready for Sale'

    class UnusedUsedStatus(models.TextChoices):
        UNUSED = 'unused', 'Unused'
        USED   = 'used',   'Used'

    class VehicleStatus(models.TextChoices):
        USED_VEHICLE     = 'used_vehicle',     'Used Vehicle'
        EXCHANGE_VEHICLE = 'exchange_vehicle', 'Exchange Vehicle'

    registration_no = models.CharField(max_length=50, unique=True)
    used_vehicle    = models.ForeignKey(UsedVehicleModel, on_delete=models.PROTECT, related_name='stock')
    color           = models.ForeignKey(UsedVehicleColor, on_delete=models.SET_NULL, null=True, blank=True)
    chassis_no      = models.CharField(max_length=100, blank=True)
    engine_no       = models.CharField(max_length=100, blank=True)
    branch          = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_stock')
    stock_status    = models.CharField(max_length=20, choices=StockStatus.choices, default=StockStatus.AVAILABLE, db_index=True)
    purchase_date   = models.DateField(null=True, blank=True)
    # Phase 8d — reference field-completeness. These are genuinely distinct
    # axes from stock_status (a sale-pipeline state), not renames of it: a
    # separate maintenance-readiness pipeline, a simple prior-use flag, and a
    # how-this-unit-entered-inventory flag.
    warehouse_status = models.CharField(max_length=20, choices=WarehouseStatus.choices, blank=True)
    status            = models.CharField(max_length=20, choices=UnusedUsedStatus.choices, blank=True, verbose_name='Unused/Used Status')
    vehicle_status     = models.CharField(max_length=20, choices=VehicleStatus.choices, blank=True)
    customer           = models.CharField(max_length=200, blank=True, help_text="Reference types this as free text (Data), not a Link -- preserved as-is")
    created_at      = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.registration_no} — {self.used_vehicle} ({self.stock_status})"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Register Numbers'


# ---------------------------------------------------------------------------
# Purchase
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Phase 10 -- Purchase Order -> Purchase Receipt stage documents. Reference runs a 3-stage
# cycle (PO -> Receipt -> Invoice); Django previously only had the flat Invoice. Both new
# stages are DocStatusMixin, matching the reference's is_submittable=1 on both, and neither
# has a stock side effect of its own -- that still happens exclusively on Invoice submit,
# unchanged.
# ---------------------------------------------------------------------------

class UsedVehiclePurchaseOrder(DocStatusMixin, models.Model):
    _amend_reset_number_field = 'po_number'

    po_number      = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    supplier       = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='used_vehicle_purchase_orders')
    required_date  = models.DateField()
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchase_orders')
    target_warehouse = models.CharField(max_length=200, blank=True,
                                         help_text="Reference types this as free text (Data) on the PO stage, unlike the real "
                                                    "Warehouse Link used later on Receipt/Invoice -- preserved as-is")
    total_quantity = models.IntegerField(default=0, blank=True)
    total_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    discount       = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True)
    grand_total    = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.po_number:
            with transaction.atomic():
                last = UsedVehiclePurchaseOrder.objects.select_for_update().order_by('-id').values_list('po_number', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.po_number = f'USED-VEH-PUR-ORD-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.po_number

    def cancel(self, user):
        # Phase-11 downstream-reference guard: don't let a PO be cancelled out from
        # under a Receipt/Invoice that's already submitted against it.
        submitted_receipt = self.receipts.filter(docstatus=UsedVehiclePurchaseReceipt.DocStatus.SUBMITTED).first()
        if submitted_receipt:
            raise ValueError(
                f"Cannot cancel: a submitted Purchase Receipt ({submitted_receipt}) already references this Purchase Order."
            )
        submitted_invoice = UsedVehiclePurchaseInvoice.objects.filter(
            purchase_receipt__purchase_order=self,
            docstatus=UsedVehiclePurchaseInvoice.DocStatus.SUBMITTED,
        ).first()
        if submitted_invoice:
            raise ValueError(
                f"Cannot cancel: a submitted Purchase Invoice ({submitted_invoice}) already references this Purchase Order."
            )
        super().cancel(user)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Purchase Orders'


class UsedVehiclePurchaseOrderItem(models.Model):
    order           = models.ForeignKey(UsedVehiclePurchaseOrder, on_delete=models.CASCADE, related_name='purchase_items')
    item_code       = models.CharField(max_length=100, blank=True)
    register_number = models.CharField(max_length=50, blank=True)
    engine_number   = models.CharField(max_length=100, blank=True)
    chasis_number   = models.CharField(max_length=100, blank=True)
    color           = models.ForeignKey('UsedVehicleColor', on_delete=models.SET_NULL, null=True, blank=True)
    quantity        = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    uom             = models.CharField(max_length=20, default='Nos', blank=True)
    rate            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    noc             = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True, verbose_name='NOC')
    insurance       = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True)
    to_received     = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True, verbose_name='T.O. Received')
    model           = models.CharField(max_length=200, blank=True)
    rc_book_number  = models.CharField(max_length=100, blank=True)
    customer        = models.CharField(max_length=200, blank=True)
    sub_group       = models.ForeignKey('UsedVehicleSubGroup', on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return f"{self.item_code} — {self.chasis_number or '—'}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Purchase Order Items'


class UsedVehiclePurchaseReceipt(DocStatusMixin, models.Model):
    _amend_reset_number_field = 'receipt_number'

    receipt_number = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    purchase_order  = models.ForeignKey(UsedVehiclePurchaseOrder, on_delete=models.PROTECT, related_name='receipts')
    supplier        = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='used_vehicle_purchase_receipts')
    branch          = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchase_receipts')
    required_date   = models.DateField()
    target_warehouse = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchase_receipts')
    total_quantity  = models.IntegerField(default=0, blank=True)
    total_amount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    discount        = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True)
    grand_total     = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    payment_bending_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            with transaction.atomic():
                last = UsedVehiclePurchaseReceipt.objects.select_for_update().order_by('-id').values_list('receipt_number', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.receipt_number = f'USED-VEH-REC-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.receipt_number

    def cancel(self, user):
        # Same class of downstream-reference guard as UsedVehiclePurchaseOrder.cancel().
        submitted_invoice = self.invoices.filter(docstatus=UsedVehiclePurchaseInvoice.DocStatus.SUBMITTED).first()
        if submitted_invoice:
            raise ValueError(
                f"Cannot cancel: a submitted Purchase Invoice ({submitted_invoice}) already references this Purchase Receipt."
            )
        super().cancel(user)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Purchase Receipts'


class UsedVehiclePurchaseReceiptItem(models.Model):
    receipt         = models.ForeignKey(UsedVehiclePurchaseReceipt, on_delete=models.CASCADE, related_name='purchase_items')
    item_code       = models.CharField(max_length=100, blank=True)
    register_number = models.CharField(max_length=50, blank=True)
    engine_number   = models.CharField(max_length=100, blank=True)
    chasis_number   = models.CharField(max_length=100, blank=True)
    color           = models.CharField(max_length=50, blank=True,
                                        help_text='Reference types this row\'s color as free text (Data) here, unlike the PO row\'s real Link -- confirmed live, preserved as-is')
    quantity        = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    uom             = models.CharField(max_length=20, default='Nos', blank=True)
    rate            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    rc_book_number  = models.CharField(max_length=100, blank=True)
    to_received     = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True, verbose_name='T.O. Received')
    noc             = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True, verbose_name='NOC')
    insurance       = models.CharField(max_length=5, choices=[('', '—'), ('yes', 'Yes'), ('no', 'No')], blank=True)
    model           = models.CharField(max_length=200, blank=True)
    customer        = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"{self.item_code} — {self.chasis_number or '—'}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Purchase Receipt Items'


class UsedVehiclePurchaseInvoice(DocStatusMixin, models.Model):
    class PaymentType(models.TextChoices):
        ADJUSTMENT = 'adjustment', 'Adjustment'
        CASH       = 'cash',       'Cash'

    class PaymentStatus(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID   = 'paid',   'Paid'

    _amend_reset_number_field = 'invoice_number'

    own_purchase      = models.BooleanField(default=False)
    supplier_purchase = models.BooleanField(default=True)
    invoice_number    = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    supplier          = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchases')
    purchase_receipt  = models.ForeignKey(UsedVehiclePurchaseReceipt, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoices',
                                           help_text='Optional -- own-purchase trade-ins (no PO/Receipt stage) continue to work with this left blank')
    required_date     = models.DateField(null=True, blank=True)
    branch            = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchases')
    payment_type      = models.CharField(max_length=20, choices=PaymentType.choices, blank=True)
    invoice_no        = models.CharField(max_length=100, blank=True, verbose_name='Invoice No',
                                          help_text="Mandatory in the reference spec (06_Used_Vehicle_Purchase.md) -- the supplier's "
                                                     "own invoice number, distinct from this record's auto-generated invoice_number. "
                                                     "Left blank=True here for additive-migration safety; enforced required in the form.")
    cash_account      = models.CharField(max_length=100, blank=True,
                                          help_text='No Chart of Accounts model exists in Django -- free text, matching the '
                                                     'from_account/to_account free-text fallback convention used elsewhere '
                                                     '(e.g. UsedVehicleInsuranceUpdate)')
    invoice_date      = models.DateField()
    customer_name     = models.CharField(max_length=200, blank=True, help_text='For own-purchase (trade-in from a customer, not a supplier)')
    phone_number      = models.CharField(max_length=20, blank=True)
    address           = models.TextField(blank=True)
    target_warehouse  = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_purchases')
    vehicle_status    = models.CharField(max_length=50, default='Not Ready')
    total_quantity    = models.IntegerField(default=0, blank=True)
    total_amount      = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    discount          = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    grand_total       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    pending_amount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    payment_status    = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    created_at        = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            with transaction.atomic():
                last = UsedVehiclePurchaseInvoice.objects.select_for_update().order_by('-id').values_list('invoice_number', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.invoice_number = f'USED-PUR-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def recompute_totals(self):
        """grand_total used to be a plain stored field with no save()/clean()
        recompute tying it to total_amount - discount, so a stale value
        entered on the form (or left at its default) would silently diverge
        from the real total. pending_amount is left untouched here -- there's
        no amount_paid/Payment model on this record to derive it from."""
        from decimal import Decimal
        self.grand_total = (self.total_amount or Decimal('0')) - (self.discount or Decimal('0'))
        self.save(update_fields=['grand_total'])

    def submit(self, user):
        # on_used_vehicle_purchased (post_save signal) creates/rejects each
        # item's UsedVehicleRegisterNo row; without a transaction wrapping
        # this, one item's duplicate-registration rejection left earlier
        # items' rows committed (autocommit) alongside an already-persisted
        # docstatus flip -- a partial commit, not a clean reject. Same
        # pattern as UsedVehicleSale.submit() above.
        with transaction.atomic():
            super().submit(user)

    def clean(self):
        # Reference (Used Vehicle Purchase Invoice.before_save): payment type is mandatory on the bill
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.payment_type:
            errors['payment_type'] = 'Please select payment type.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.invoice_number

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Purchase Invoices'


class UsedVehiclePurchaseItem(models.Model):
    invoice         = models.ForeignKey(UsedVehiclePurchaseInvoice, on_delete=models.CASCADE, related_name='items')
    used_vehicle    = models.ForeignKey(UsedVehicleModel, on_delete=models.PROTECT)
    registration_no = models.CharField(max_length=50, blank=True, help_text='Assigned registration number for this unit')
    chassis_no      = models.CharField(max_length=100, blank=True)
    engine_no       = models.CharField(max_length=100, blank=True)
    color           = models.ForeignKey(UsedVehicleColor, on_delete=models.SET_NULL, null=True, blank=True)
    # Tier 9b round 16: reference marks these document-tracking fields
    # mandatory on this child row (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md).
    year            = models.CharField(max_length=10, blank=True)
    rc_book_number  = models.CharField(max_length=100, blank=True)
    to_received     = models.CharField(max_length=5, blank=True, choices=[('yes', 'Yes'), ('no', 'No')])
    noc             = models.CharField(max_length=5, blank=True, choices=[('yes', 'Yes'), ('no', 'No')])
    insurance       = models.CharField(max_length=5, blank=True, choices=[('yes', 'Yes'), ('no', 'No')])
    uom             = models.CharField(max_length=20, default='Nos', blank=True)
    challan_amount  = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    quantity        = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    rate            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    amount          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.used_vehicle} — {self.registration_no or '—'}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Purchase Items'


# ---------------------------------------------------------------------------
# Sale
# ---------------------------------------------------------------------------

class UsedVehicleSale(DocStatusMixin, PaymentCollectionMixin, models.Model):
    # The submit gate refuses while balance_amount is non-zero. Until this, that
    # field was TYPED by the operator and computed by nothing, so the gate
    # checked a self-declared number -- see DEVIATIONS.md.
    #
    # `sale_amount`, NOT `total`: total defaults to 0 and nothing populates it,
    # so deriving from it would make every sale look fully paid and silently
    # OPEN the very gate this is meant to make real.
    payment_total_field = 'sale_amount'
    payment_advance_field = 'advance_payment'
    payment_balance_field = 'balance_amount'
    class FinanceClosing(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    class SaleStatus(models.TextChoices):
        BOOKED    = 'booked',    'Booked'
        INVOICED  = 'invoiced',  'Invoiced'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'

    _amend_reset_number_field = 'sale_number'

    sale_number           = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    customer              = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='used_vehicle_sales')
    sales_executive       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_sales_handled')
    vehicle_number         = models.ForeignKey(UsedVehicleRegisterNo, on_delete=models.PROTECT, related_name='sales')
    branch                = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_sales')
    phone_number          = models.CharField(max_length=20, blank=True)
    gst_category          = models.CharField(max_length=30, blank=True)
    delivery_date         = models.DateField()
    vehicle_value         = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    sale_amount           = models.DecimalField(max_digits=12, decimal_places=2)
    vehicle_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    has_exchange          = models.BooleanField(default=False, verbose_name='Has Exchange')
    finance_closing       = models.CharField(max_length=5, choices=FinanceClosing.choices, blank=True)
    exchange_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    items_qty             = models.IntegerField(default=0, blank=True)
    total                 = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    tax_amount            = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    base_rate             = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    additional_discount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    advance_payment       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    balance_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    sale_status           = models.CharField(max_length=20, choices=SaleStatus.choices, default=SaleStatus.BOOKED, db_index=True)
    created_at            = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.sale_number:
            with transaction.atomic():
                last = UsedVehicleSale.objects.select_for_update().order_by('-id').values_list('sale_number', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.sale_number = f'USED-SALE-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.sale_number} | {self.customer} — {self.vehicle_number}"

    def check_ledger_accounts_exist(self):
        """Reference (Used Vehicle Sale.before_submit): refuse the submit unless
        the Chart of Accounts can actually record this sale.

        Two messages in the reference, reproduced:
          "Please Create Customer Account in Account Doctype"
          "Please Create Paid To Account Against Given Mode Of Payment"

        The point is that a sale which cannot be posted should not be submitted.
        Without a ledger head for the customer there is nowhere to carry what
        they owe, and without one for the mode tendered there is nowhere to
        record the money arriving.

        Accounts are NOT auto-created here. The reference makes an operator set
        them up deliberately and refuses until they have; quietly inventing one
        would turn a real control into a formality.
        """
        from masters.models import Account

        missing = []
        if not Account.for_customer(self.customer):
            missing.append(
                f'a ledger account for customer "{self.customer}" '
                '(create it under Masters > Accounts and set its Customer)')

        # The modes actually tendered against this sale, rather than a field on
        # the document -- a sale can be settled by several.
        modes = {p.pay_mode for p in self.payments() if p.pay_mode_id}
        for mode in sorted(modes, key=str):
            if not Account.for_mode_of_payment(mode):
                missing.append(
                    f'a paid-to account for mode of payment "{mode}" '
                    '(create it under Masters > Accounts and set its Mode of Payment)')

        if missing:
            raise ValueError(
                'Cannot submit this sale until the Chart of Accounts can record '
                'it. Missing: ' + '; '.join(missing) + '.')

    def submit(self, user):
        # Phase-11 stock-safety guard: the same physical vehicle must never be
        # claimed by two different submitted Sales. A Sale can only be submitted
        # while its vehicle is still Available; submitting it immediately reserves
        # the vehicle (distinct from fully Sold, which only happens at Delivery
        # submit -- see on_used_vehicle_delivered below), matching the existing
        # convention of a stock guard raised as ValueError (vas.AMCPackage.submit()).
        self.check_ledger_accounts_exist()
        with transaction.atomic():
            reg = UsedVehicleRegisterNo.objects.select_for_update().get(pk=self.vehicle_number_id)
            if reg.stock_status != UsedVehicleRegisterNo.StockStatus.AVAILABLE:
                raise ValueError(
                    f"{reg.registration_no} is not available for sale "
                    f"(current status: {reg.get_stock_status_display()})."
                )
            super().submit(user)
            reg.stock_status = UsedVehicleRegisterNo.StockStatus.RESERVED
            reg.save(update_fields=['stock_status'])

    def cancel(self, user):
        # Guard: block cancelling a Sale that already has a submitted Delivery
        # against it (Phase-11 downstream-reference guard, same class of bug as
        # UsedVehiclePurchaseOrder.cancel() below).
        if hasattr(self, 'delivery') and self.delivery.docstatus == UsedVehicleDelivery.DocStatus.SUBMITTED:
            raise ValueError(
                f"Cannot cancel: a submitted Delivery ({self.delivery}) already references this Sale."
            )
        with transaction.atomic():
            super().cancel(user)
            # sale_status was left stale on cancel before this fix -- reflect the
            # cancellation instead of leaving whatever booked/invoiced/delivered
            # value it last had.
            self.sale_status = self.SaleStatus.CANCELLED
            self.save(update_fields=['sale_status'])
            # Release the vehicle back to Available if this sale had reserved it
            # (a cancelled Sale should never leave stock stuck as Reserved).
            reg = self.vehicle_number
            if reg.stock_status == UsedVehicleRegisterNo.StockStatus.RESERVED:
                reg.stock_status = UsedVehicleRegisterNo.StockStatus.AVAILABLE
                reg.save(update_fields=['stock_status'])

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Sales'


class UsedVehicleFitting(models.Model):
    # Tier 9b round 18 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    rack          = models.ForeignKey('masters.Rack', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    bin           = models.ForeignKey('masters.Bin', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    balance_count = models.IntegerField(default=0, blank=True)
    uom           = models.CharField(max_length=20, default='Nos', blank=True)

    sale        = models.ForeignKey(UsedVehicleSale, on_delete=models.CASCADE, related_name='fittings')
    item_code   = models.CharField(max_length=100, blank=True)
    item_name   = models.CharField(max_length=200)
    quantity    = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    rate        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.item_name} — Rs.{self.amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Fittings'


class UsedVehicleSaleItem(models.Model):
    sale        = models.ForeignKey(UsedVehicleSale, on_delete=models.CASCADE, related_name='items')
    item_name   = models.CharField(max_length=200)
    rate        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    quantity    = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.item_name} — Rs.{self.amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Sale Items'


class UsedVehicleAdvancePayment(models.Model):
    # Tier 9b round 18 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    payment_entry_id      = models.CharField(max_length=100, blank=True)
    advance_entry_status  = models.CharField(max_length=50, blank=True)
    draft_type            = models.ForeignKey('masters.BankDraftType', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    swipe_charges         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    ref_no                = models.CharField(max_length=100, blank=True)
    ref_date              = models.DateField(null=True, blank=True)

    sale             = models.ForeignKey(UsedVehicleSale, on_delete=models.CASCADE, related_name='advance_payments')
    mode_of_payment  = models.CharField(max_length=100, blank=True)
    date             = models.DateField()
    amount           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    to_account       = models.CharField(max_length=200, blank=True)
    created_at       = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.mode_of_payment} — Rs.{self.amount}"

    class Meta:
        ordering = ['-date']
        verbose_name_plural = 'Used Vehicle Advance Payments'


class UsedVehicleFinanceLoan(DocStatusMixin, models.Model):
    """Mirrors billing.FinanceLoan (Phase 1) -- reference: Used Vehicle Sales
    Finance + Used Vehicle Sales Finance Entry, collapsed into one model with
    the same HP-workflow fields already established.

    DocStatusMixin added 2026-07-29 (DEVIATIONS.md: reference is
    is_submittable=1, this was a plain models.Model). Scoped down from the
    reference's full shape: no dedicated create/detail/submit/cancel UI was
    built this pass (none previously existed beyond a bare create form) --
    the docstatus lifecycle exists on the model and is directly usable via
    submit()/cancel(), same as every other DocStatusMixin model in this
    codebase, but wiring a UI for it is separate follow-up work. The
    reference's before_submit finance-account check has no meaningful
    Django equivalent yet either -- there's no Chart of Accounts (see
    DEVIATIONS.md's separate, larger accounts-payable/COA gap) to check
    against; bank_name being non-blank (already required) is the closest
    honest substitute."""
    class LoanStatus(models.TextChoices):
        ACTIVE   = 'active',   'Active'
        CLOSED   = 'closed',   'Closed'
        REJECTED = 'rejected', 'Rejected'

    HP_STATUS_CHOICES = [
        ('not_applicable', 'Not Applicable'),
        ('pending',         'Pending'),
        ('submitted',       'Submitted'),
        ('endorsed',        'Endorsed'),
        ('released',        'Released'),
    ]

    sale              = models.OneToOneField(UsedVehicleSale, on_delete=models.PROTECT, related_name='loan')
    bank_name         = models.CharField(max_length=100)
    loan_amount       = models.DecimalField(max_digits=12, decimal_places=2)
    interest_rate     = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    tenure_months     = models.IntegerField(null=True, blank=True)
    emi_amount        = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    loan_status       = models.CharField(max_length=20, choices=LoanStatus.choices, default=LoanStatus.ACTIVE)
    sanctioned_date   = models.DateField(null=True, blank=True)
    first_emi_date    = models.DateField(null=True, blank=True)
    hp_status         = models.CharField(max_length=20, choices=HP_STATUS_CHOICES, default='not_applicable')
    hp_bank_name      = models.CharField(max_length=200, blank=True)
    hp_submission_date  = models.DateField(null=True, blank=True)
    hp_endorsement_date = models.DateField(null=True, blank=True)
    hp_release_date     = models.DateField(null=True, blank=True)
    disbursement_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True,
        help_text='Amount actually disbursed by the bank -- cannot exceed loan_amount.',
    )
    finance_account   = models.ForeignKey(
        'masters.Account', on_delete=models.PROTECT, null=True, blank=True, related_name='+',
        help_text='Reference: before_submit finance-account check -- now enforceable via masters.Account (Chart of Accounts).',
    )
    created_at        = models.DateTimeField(auto_now_add=True)

    def clean(self):
        from django.core.exceptions import ValidationError
        # Financial-integrity gap: nothing previously enforced the core rule
        # that disbursement can't exceed what's actually owed on the loan --
        # a crafted or mistyped disbursement figure could silently record
        # the bank paying out more than the sanctioned loan amount.
        if self.disbursement_amount is not None and self.loan_amount is not None:
            if self.disbursement_amount > self.loan_amount:
                raise ValidationError({
                    'disbursement_amount': f'Cannot exceed the sanctioned loan amount (₹{self.loan_amount}).'
                })
        # Reference's before_save guard also caps disbursement against the
        # linked Sale's balance_amount, not just loan_amount -- disbursing
        # more than what's actually still owed on the sale is wrong even if
        # it's within the sanctioned loan amount.
        if self.disbursement_amount is not None and self.sale_id:
            if self.disbursement_amount > self.sale.balance_amount:
                raise ValidationError({
                    'disbursement_amount': f"Cannot exceed the sale's outstanding balance (₹{self.sale.balance_amount})."
                })


    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def submit(self, user):
        # Reference: before_submit finance-account check -- a loan can't be
        # submitted without resolving which ledger account the disbursement
        # posts against.
        if not self.finance_account_id:
            raise ValueError('Finance Account is required before this loan can be submitted.')
        super().submit(user)

    def __str__(self):
        return f"Loan for {self.sale} — {self.bank_name}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Finance Loans'


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------

class UsedVehicleDelivery(DocStatusMixin, PaymentCollectionMixin, models.Model):
    # The submit gate on this document refuses while balance_amount is
    # non-zero. That field was TYPED and computed by nothing, so the gate
    # checked a self-declared number -- see DEVIATIONS.md. Derived now.
    # It must be balance_amount, NOT pending_amount: pointing the derivation at
    # a different field would leave the gate reading the typed one and look
    # fixed while changing nothing.
    payment_total_field = 'total_amount'
    payment_advance_field = 'advance_payment'
    payment_balance_field = 'balance_amount'
    class PaymentStatus(models.TextChoices):
        UNPAID    = 'unpaid',    'Unpaid'
        COMPLETED = 'completed', 'Completed'

    sale                        = models.OneToOneField(UsedVehicleSale, on_delete=models.PROTECT, related_name='delivery')
    delivery_date               = models.DateField()
    delivered_by                = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    remarks                     = models.TextField(blank=True)
    checklist_rc_book           = models.BooleanField(default=False)
    checklist_warranty          = models.BooleanField(default=False)
    checklist_toolkit           = models.BooleanField(default=False)
    checklist_accessories       = models.BooleanField(default=False)
    issue_gate_pass             = models.BooleanField(default=False)
    manager_approval_requested  = models.BooleanField(default=False)
    manager_approved            = models.BooleanField(default=False)
    finance_approved            = models.BooleanField(default=False)
    total_amount                = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    payment_status              = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID)
    created_at                  = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- warehouse/gst/exchange snapshot, petrol offer, totals cluster
    # (round-3 sweep: reference's Used Vehicle Delivery has all of these, none existed here)
    warehouse            = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    gst_category          = models.CharField(max_length=30, blank=True)
    has_exchange           = models.BooleanField(default=False)
    finance_closing        = models.CharField(max_length=5, choices=[('no', 'No'), ('yes', 'Yes')], blank=True)
    exchange_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    offer_petrol            = models.BooleanField(default=False)
    petrol_type             = models.CharField(max_length=10, choices=[('litre', 'Litre'), ('amount', 'Amount')], blank=True)
    petrol_litre             = models.IntegerField(null=True, blank=True)
    petrol_amount            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    item_qty                = models.IntegerField(default=0, blank=True)
    finance_amount           = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    delivery_discount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    base_rate                = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    additional_discount      = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    advance_payment          = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    balance_amount           = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    # Tier 9b behaviour pass: the reference's manager override for the
    # outstanding-balance submit gate. An earlier round of this audit
    # mis-classified this as a UI-only toggle; it is load-bearing.
    allow_permission = models.BooleanField(
        default=False, verbose_name='Allow Permission (override balance gate)',
    )

    def submit(self, user):
        # Reference (Used Vehicle Delivery.before_submit): block while a
        # balance is outstanding, unless allow_permission overrides.
        if self.balance_amount and self.balance_amount != 0 and not self.allow_permission:
            raise ValueError(
                'Please pay the balance amount before submitting this delivery '
                f'(balance {self.balance_amount}).'
            )
        super().submit(user)


    def __str__(self):
        return f"Delivery for {self.sale}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Deliveries'


class UsedVehicleDeliveryItem(models.Model):
    delivery          = models.ForeignKey(UsedVehicleDelivery, on_delete=models.CASCADE, related_name='delivery_items')
    item_code         = models.CharField(max_length=100, blank=True)
    warranty_rsa_amc  = models.CharField(max_length=50, blank=True,
                                          help_text='Reference uses a Dynamic Link here; no generic Django equivalent -- free text instead')
    rate              = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.item_code} — Rs.{self.rate}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Delivery Items'


class UsedVehicleDeliveryAdvancePayment(models.Model):
    delivery         = models.ForeignKey(UsedVehicleDelivery, on_delete=models.CASCADE, related_name='advance_payments')
    mode_of_payment  = models.CharField(max_length=100, blank=True)
    date             = models.DateField()
    amount           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    to_account       = models.CharField(max_length=200, blank=True)
    draft_type       = models.CharField(max_length=100, blank=True,
                                         help_text='Reference links to Bank Draft Type Master; no Django equivalent -- free text instead')

    def __str__(self):
        return f"{self.mode_of_payment} — Rs.{self.amount}"

    class Meta:
        ordering = ['-date']
        verbose_name_plural = 'Used Vehicle Delivery Advance Payments'


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------

class UsedVehicleInvoice(DocStatusMixin, PaymentCollectionMixin, models.Model):
    # Same self-declared balance as UsedVehicleSale; final_amount is this
    # document's total.
    payment_total_field = 'final_amount'
    payment_advance_field = 'advance_payment'
    payment_balance_field = 'balance_amount'
    class PaymentType(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    class Status(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID   = 'paid',   'Paid'

    _amend_reset_number_field = 'invoice_number'

    class FinanceClosing(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    sale                  = models.ForeignKey(UsedVehicleSale, on_delete=models.PROTECT, related_name='invoices')
    invoice_number        = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    # exchange-closing + financial-breakdown fields the reference stores on
    # the invoice itself.
    has_exchange          = models.BooleanField(default=False)
    finance_closing       = models.CharField(max_length=10, choices=FinanceClosing.choices, blank=True)
    exchange_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    item_qty              = models.IntegerField(default=0, blank=True)
    base_rate             = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    additional_discount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    delivery_discount     = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    advance_payment       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    finance_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    invoice_paid_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    balance_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    subtotal              = models.DecimalField(max_digits=12, decimal_places=2)
    gst_amount            = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    gst_category          = models.CharField(max_length=30, blank=True)
    discount_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    final_amount          = models.DecimalField(max_digits=12, decimal_places=2, blank=True)
    invoice_date          = models.DateField()
    payment_type          = models.CharField(max_length=10, choices=PaymentType.choices, blank=True)
    payment_due_date      = models.DateField(null=True, blank=True)
    md_approval_requested = models.BooleanField(default=False)
    md_approved           = models.BooleanField(default=False)
    md_approved_by        = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    md_approved_at        = models.DateTimeField(null=True, blank=True)
    status                = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)
    created_at            = models.DateTimeField(auto_now_add=True)

    # Tier 9b behaviour pass: reference's manager override for the
    # outstanding-balance submit gate (see UsedVehicleDelivery).
    allow_permission = models.BooleanField(
        default=False, verbose_name='Allow Permission (override balance gate)',
    )

    def submit(self, user):
        # Reference (Used Vehicle Invoice.before_submit): block while a balance
        # is outstanding, unless allow_permission overrides.
        if self.balance_amount and self.balance_amount != 0 and not self.allow_permission:
            raise ValueError(
                'Please pay the balance amount before submitting this invoice '
                f'(balance {self.balance_amount}).'
            )
        super().submit(user)

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            with transaction.atomic():
                last = UsedVehicleInvoice.objects.select_for_update().order_by('-id').values_list('invoice_number', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.invoice_number = f'USED-INV-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def recompute_totals(self):
        """Re-derive gst_amount/final_amount from subtotal via billing.split_gst()
        so interstate customers get IGST instead of the flat-rate CGST/SGST
        split UsedVehicleInvoiceForm.clean() used to apply (same bug shape
        billing.Invoice had before e79e25f). subtotal is a directly-entered
        form field here, not summed from items -- UsedVehicleInvoiceItem rows
        have no per-item GST fields of their own, so there's nothing to
        re-derive it from. gst_amount stays a single collapsed field; the
        cgst/sgst/igst split is computed but summed back into it rather than
        stored separately, matching this model's existing schema."""
        from decimal import Decimal
        from accounts.models import CompanySettings
        from billing.models import split_gst

        if self.subtotal > Decimal('0'):
            company_settings = CompanySettings.get_instance()
            gst_rate = (company_settings.cgst_rate or Decimal('0')) + (company_settings.sgst_rate or Decimal('0'))
            gst_total = (self.subtotal * gst_rate / Decimal('100')).quantize(Decimal('0.01'))
        else:
            gst_total = Decimal('0')
        cgst, sgst, igst = split_gst(gst_total, customer=self.sale.customer)
        self.gst_amount = cgst + sgst + igst
        self.final_amount = self.subtotal + self.gst_amount - (self.discount_amount or Decimal('0'))
        self.save(update_fields=['gst_amount', 'final_amount'])

    def __str__(self):
        return self.invoice_number

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Invoices'


class UsedVehicleInvoiceItem(models.Model):
    invoice   = models.ForeignKey(UsedVehicleInvoice, on_delete=models.CASCADE, related_name='items')
    item_code = models.CharField(max_length=100, blank=True)
    rate      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    discount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.item_code} — Rs.{self.total}"

    class Meta:
        ordering = ['-created_at']


class UsedVehicleInvoiceAdvancePayment(models.Model):
    """Reference's 'advance_payment_details' child table on Used Vehicle
    Invoice -- one row per advance already collected against the sale."""
    invoice      = models.ForeignKey(UsedVehicleInvoice, on_delete=models.CASCADE, related_name='advance_payment_details')
    payment_date = models.DateField(null=True, blank=True)
    payment_mode = models.CharField(max_length=50, blank=True)
    reference_no = models.CharField(max_length=100, blank=True)
    amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.invoice} | advance Rs.{self.amount}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Invoice Advance Payments'


# ---------------------------------------------------------------------------
# RC handover / issue
# ---------------------------------------------------------------------------

class UsedVehicleRCHandOver(DocStatusMixin, models.Model):
    """Reference: 'Used Vehicle RC Hand Over' -- tracks the original RC book
    handover from the trade-in/previous owner side of the sale.

    Round-4 sweep: reference declares this is_submittable=1 (Draft/Submitted/
    Cancelled + amended_from), matching the DocStatusMixin pattern already used
    by the sibling Purchase Order/Receipt/Invoice/Sale/Delivery/Invoice docs in
    this same file. `status` is kept unchanged as an independent sub-state field
    (Pending/Handed Over describing the physical handover, same relationship as
    UsedVehicleInvoice.status tracking payment independently of docstatus) --
    docstatus is the new document lifecycle, not a replacement for it. No
    _amend_reset_number_field: this doc has no auto-numbered field."""
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        HANDED_OVER = 'handed_over', 'Handed Over'

    YES_NO_CHOICES = [('', '—'), ('yes', 'Yes'), ('no', 'No')]

    sale        = models.ForeignKey(UsedVehicleSale, on_delete=models.CASCADE, related_name='rc_hand_overs')
    rc_number   = models.CharField(max_length=100, blank=True, help_text='Also serves as the reference\'s "RC Book Number" field')
    handover_date = models.DateField(null=True, blank=True)
    handed_over_by = models.CharField(max_length=200, blank=True)
    status      = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    notes       = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- reference tracks these as 4 independent Yes/No checklist items rather than
    # one collapsed status enum; added purely additively, `status` above is kept unchanged.
    rc_book_received = models.CharField(max_length=5, choices=YES_NO_CHOICES, blank=True)
    noc               = models.CharField(max_length=5, choices=YES_NO_CHOICES, blank=True, verbose_name='NOC')
    vehicle_received  = models.CharField(max_length=5, choices=YES_NO_CHOICES, blank=True)
    to_received       = models.CharField(max_length=5, choices=YES_NO_CHOICES, blank=True, verbose_name='T.O. Received')

    def clean(self):
        # Reference (Used Vehicle RC Hand Over.before_save): identical rule to
        # rto.RCHandOver.clean -- received means a book number must be recorded.
        from django.core.exceptions import ValidationError
        if self.rc_book_received == 'yes' and not self.rc_number:
            raise ValidationError(
                {'rc_number': 'RC book number is required when the RC book is received.'}
            )

    def __str__(self):
        return f"RC Hand Over for {self.sale}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle RC Hand Overs'


class UsedVechileRCBookIssue(DocStatusMixin, models.Model):
    # Tier 9b round 18: issue routing, mirroring rto.NumberPlateIssue.IssueType.
    class IssueType(models.TextChoices):
        CUSTOMER   = 'customer',   'Issue to Customer'
        SUB_DEALER = 'sub_dealer', 'Issue to Sub Dealer'
        BRANCH     = 'branch',     'Issue to Branch'

    issue_type      = models.CharField(max_length=20, choices=IssueType.choices, default=IssueType.CUSTOMER)
    from_branch     = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    to_branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    sub_dealer_name = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    """Reference: 'Used Vechile RC Book Issue' (sic, reference's own spelling) --
    tracks issuing the NEW RC book to the buyer after RTO transfer.

    Round-4 sweep: same DocStatusMixin restructure as UsedVehicleRCHandOver above --
    see that model's docstring for the status-vs-docstatus rationale."""
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ISSUED  = 'issued',  'Issued'

    sale        = models.ForeignKey(UsedVehicleSale, on_delete=models.CASCADE, related_name='rc_book_issues')
    rc_number   = models.CharField(max_length=100, blank=True)
    issue_date  = models.DateField(null=True, blank=True)
    issued_to   = models.CharField(max_length=200, blank=True)
    status      = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    notes       = models.TextField(blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"RC Book Issue for {self.sale}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle RC Book Issues'


# ---------------------------------------------------------------------------
# Phase 3b — Used Vehicle Job Card service pipeline (mirrors service.JobCard +
# stage documents from Phase 2, minus the Water Wash stage which the
# reference doesn't have for used vehicles).
# ---------------------------------------------------------------------------

class UsedVehicleJobCard(DocStatusMixin, models.Model):
    class ServiceStatus(models.TextChoices):
        PENDING          = 'pending',          'Pending'
        IN_BAY           = 'in_bay',           'In Bay'
        IN_PROGRESS      = 'in_progress',      'In Progress'
        OUTWORK          = 'outwork',          'Outwork'
        FINAL_INSPECTION = 'final_inspection', 'Final Inspection'
        READY            = 'ready',            'Ready'
        INVOICED         = 'invoiced',         'Invoiced'

    register_no          = models.ForeignKey(UsedVehicleRegisterNo, on_delete=models.PROTECT, related_name='job_cards')
    branch               = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    service_advisor      = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_job_cards_as_advisor')
    km                   = models.IntegerField(default=0, blank=True)
    customer_name        = models.CharField(max_length=200, blank=True)
    phone_no             = models.CharField(max_length=20, blank=True)
    email                = models.EmailField(blank=True)
    address              = models.TextField(blank=True)
    super_visor          = models.CharField(max_length=200, blank=True, verbose_name='Supervisor')
    service_status       = models.CharField(max_length=30, choices=ServiceStatus.choices, default=ServiceStatus.PENDING, db_index=True)
    created_at           = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- header fields confirmed live on the reference, missing here entirely
    date                 = models.DateField(null=True, blank=True)
    frame_no             = models.CharField(max_length=100, blank=True)
    model                = models.CharField(max_length=200, blank=True)
    vehicle_name         = models.CharField(max_length=200, blank=True)
    service              = models.CharField(max_length=200, blank=True)
    engine_no            = models.CharField(max_length=100, blank=True)
    colour               = models.ForeignKey(UsedVehicleColor, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    total_estimated_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    opening_time         = models.TimeField(null=True, blank=True)
    in_time              = models.TimeField(null=True, blank=True)
    closing_time         = models.TimeField(null=True, blank=True)
    e_cost               = models.CharField(max_length=50, blank=True, verbose_name='Estimation Cost',
                                             help_text="Reference types this as free text (Data), not a rate -- preserved as-is")
    p_date               = models.DateField(null=True, blank=True)
    p_time                = models.TimeField(null=True, blank=True)

    def __str__(self):
        return f"UJC-{self.pk} | {self.register_no} — {self.service_status}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Job Cards'


def _advance_used_vehicle_job_card_status(job_card, new_status):
    if job_card.service_status != new_status:
        job_card.service_status = new_status
        job_card.save(update_fields=['service_status'])


class UsedVehicleBayIn(DocStatusMixin, models.Model):
    job_card     = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='bay_in_entries')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    mechanic     = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_bay_in_entries')
    vehicle_name = models.CharField(max_length=200, blank=True)
    register_no  = models.CharField(max_length=50, blank=True)
    date         = models.DateTimeField()
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"UBAYIN-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Used Vehicle Bay In'
        verbose_name_plural = 'Used Vehicle Bay Ins'


class UsedVehicleBayOut(DocStatusMixin, models.Model):
    job_card       = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='bay_out_entries')
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    mechanic       = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_bay_out_entries')
    vehicle_name   = models.CharField(max_length=200, blank=True)
    vehicle_number = models.CharField(max_length=50, blank=True)
    remarks        = models.TextField()
    date           = models.DateField()
    created_at     = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"UBAYOUT-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Used Vehicle Bay Out'
        verbose_name_plural = 'Used Vehicle Bay Outs'


class UsedVehicleFinalInspection(DocStatusMixin, models.Model):
    job_card                 = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='final_inspections')
    rework                   = models.BooleanField(default=False)
    vehicle_name             = models.CharField(max_length=200, blank=True)
    chasis_number            = models.CharField(max_length=100, blank=True)
    mechanic_name            = models.CharField(max_length=200, blank=True)
    register_number          = models.CharField(max_length=50, blank=True)
    final_inspection_remarks = models.TextField()
    created_at               = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- reference is a full rollup with its own complaints/supervisor/labor-charge/
    # spares-issue child tables plus outwork remarks; none of that existed here before.
    out_work_charge_form = models.CharField(max_length=100, blank=True)
    out_work_remarks     = models.CharField(max_length=255, blank=True, verbose_name='Bay Out Remarks',
                                             help_text="Reference types this as free text (Data) despite the name -- preserved as-is")

    def submit(self, user):
        # Reference (Used Vehicle Final Inspection.before_submit): mirror of
        # service.FinalInspection.submit. Complaints hang off this document
        # directly here (UsedVehicleComplaintDetail.final_inspection), not off
        # the job card, so the check reads `complaints_table`.
        if self.rework:
            raise ValueError(
                'Uncheck the Rework checkbox before submitting -- rework is still outstanding.'
            )
        open_complaints = self.complaints_table.exclude(status='completed').count()
        if open_complaints:
            raise ValueError(
                f'All complaints must be completed before submitting ({open_complaints} still open).'
            )
        super().submit(user)

    def __str__(self):
        return f"UFI-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Final Inspections'


class UsedVehicleFinalInspectionLaborCharge(models.Model):
    final_inspection = models.ForeignKey(UsedVehicleFinalInspection, on_delete=models.CASCADE, related_name='labor_charges')
    date             = models.DateField(null=True, blank=True)
    labor_work       = models.ForeignKey('masters.LabourWork', on_delete=models.SET_NULL, null=True, blank=True)
    quantity         = models.IntegerField(default=0, blank=True)
    amount           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    sgst             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    cgst             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.labor_work} — Rs.{self.total}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Final Inspection Labor Charges'


class UsedVehicleFinalInspectionSpareItem(models.Model):
    final_inspection = models.ForeignKey(UsedVehicleFinalInspection, on_delete=models.CASCADE, related_name='spares_lists')
    item             = models.ForeignKey('spares.SparesItem', on_delete=models.SET_NULL, null=True, blank=True)
    item_name        = models.CharField(max_length=200, blank=True)
    qty              = models.IntegerField(default=1, blank=True)
    rate             = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    amount           = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def save(self, *args, **kwargs):
        if self.item_id and not self.item_name:
            self.item_name = self.item.item_name
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.item_name} — Rs.{self.amount}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Final Inspection Spare Items'


class UsedVehicleOutworkEntryIssue(DocStatusMixin, models.Model):
    class GatePass(models.TextChoices):
        YES = 'yes', 'Yes'
        NO  = 'no',  'No'

    job_card    = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='outwork_issues')
    branch      = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    vendor_name = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='used_vehicle_outwork_issues')
    godown      = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_outwork_issues')
    gate_pass   = models.CharField(max_length=5, choices=GatePass.choices, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"UOWI-{self.pk} | JC-{self.job_card_id} — {self.vendor_name}"

    # Guards for the stock movement below: this document is saved several times
    # across its lifecycle, and without them each save would decrement again.
    stock_posted   = models.BooleanField(default=False, editable=False)
    stock_reversed = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Outwork Entry Issues'

    @property
    def total_amount(self):
        from django.db.models import Sum
        from decimal import Decimal
        return self.work_details.aggregate(t=Sum('total_amount'))['t'] or Decimal('0.00')


class UsedVehicleOutworkWorkDetail(models.Model):
    outwork_issue = models.ForeignKey(UsedVehicleOutworkEntryIssue, on_delete=models.CASCADE, related_name='work_details')
    work_name     = models.CharField(max_length=200, blank=True)
    quantity      = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.work_name} — Rs.{self.total_amount}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Outwork Work Details'


class UsedVehicleOutworkSpareItem(models.Model):
    outwork_issue = models.ForeignKey(UsedVehicleOutworkEntryIssue, on_delete=models.CASCADE, related_name='outwork_spares')
    item          = models.ForeignKey('spares.SparesItem', on_delete=models.PROTECT)
    quantity      = models.DecimalField(max_digits=10, decimal_places=3, default=1, blank=True)
    rate          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def clean(self):
        # Reference (Used Vehicle Outwork Entry Issue.before_save): "Given Item
        # Stock Have Less Count". Mirror of the spares-side check, and the same
        # improvement on it -- the reference compares against a stock_balance
        # copied onto the row when the item was picked, Django reads the live
        # StockLedger, so a stale snapshot cannot slip through.
        from django.core.exceptions import ValidationError

        from spares.models import _stock_on_hand

        if not self.item_id or self.quantity is None or not self.outwork_issue_id:
            return
        godown = self.outwork_issue.godown
        if godown is None:
            return
        available = _stock_on_hand(self.item, godown)
        if available < self.quantity:
            raise ValidationError({
                'quantity': f'Given item stock has less count -- available {available}, '
                            f'requested {self.quantity}.'
            })

    def __str__(self):
        return f"{self.item} x {self.quantity}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Outwork Spare Items'


class UsedVehicleOutworkEntryReturn(DocStatusMixin, models.Model):
    class PaymentType(models.TextChoices):
        ADJUSTMENT = 'adjustment', 'Adjustment'
        CASH       = 'cash',       'Cash'

    outwork_issue  = models.ForeignKey(UsedVehicleOutworkEntryIssue, on_delete=models.PROTECT, related_name='returns')
    entry_date     = models.DateField(null=True, blank=True, verbose_name='Date')
    pay_mode       = models.ForeignKey('masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    cash_account   = models.ForeignKey('masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='From Account')
    job_card       = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='outwork_returns')
    branch         = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    rework         = models.BooleanField(default=False)
    payment_type   = models.CharField(max_length=20, choices=PaymentType.choices, blank=True)
    supplier       = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_outwork_returns')
    actual_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    billing_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pending_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- same class of total-computation gap Phase 9a fixed on the new-vehicle side,
    # but this doctype's confirmed live field set is genuinely simpler (no issue_spares_amount).
    invoice_no       = models.CharField(max_length=50, blank=True)
    total            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    discount         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    updated_total    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    payment_status   = models.CharField(max_length=30, blank=True,
                                         help_text="Reference types this as free text (Data), not a Select -- preserved as-is")

    def save(self, *args, **kwargs):
        self.total = (self.actual_amount or 0) + (self.billing_amount or 0)
        self.updated_total = self.total - (self.discount or 0)
        super().save(*args, **kwargs)

    def clean(self):
        # Reference (Used Vehicle Outwork Return.before_save): payment type is
        # mandatory. Mirror of service.OutworkEntryReturn.clean (Phase 3e).
        from django.core.exceptions import ValidationError
        if not self.payment_type:
            raise ValidationError({'payment_type': 'Please select payment type.'})

    def __str__(self):
        return f"UOWR-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Outwork Entry Returns'


class UsedVehicleOutworkReturnDetail(models.Model):
    outwork_return = models.ForeignKey(UsedVehicleOutworkEntryReturn, on_delete=models.CASCADE, related_name='bill_details')
    work_name      = models.CharField(max_length=200, blank=True)
    quantity       = models.DecimalField(max_digits=10, decimal_places=2, default=1, blank=True)
    amount         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.work_name} — Rs.{self.amount}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Outwork Return Details'


class UsedVehicleLaborCharge(DocStatusMixin, models.Model):
    job_card     = models.ForeignKey(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='labor_charges')
    branch       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    labour_name  = models.ForeignKey('masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='used_vehicle_labor_charges', verbose_name='Labor Name (Spares Used Mechanic)')
    created_at   = models.DateTimeField(auto_now_add=True)

    # Phase 10 -- header totals confirmed live on the reference; updated_total is recomputed in
    # the view after formset save, same convention as SparesPurchaseEstimationMaster (Phase 7b)
    discount       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    updated_total  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"ULC-{self.pk} | JC-{self.job_card_id}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Labor Charges'

    @property
    def total_amount(self):
        from django.db.models import Sum
        from decimal import Decimal
        return self.labor_details.aggregate(t=Sum('total'))['t'] or Decimal('0.00')


class UsedVehicleLaborChargeRemoveItem(models.Model):
    """Reference: 'Labor Charge Removes' -- labor-work rows removed from the charge during
    editing. Genuinely typed as free text (Data), not a Link, unlike the main labor_details
    table's real Labour Work FK -- preserved faithfully."""
    charge     = models.ForeignKey(UsedVehicleLaborCharge, on_delete=models.CASCADE, related_name='labor_charge_removes')
    labor_work = models.CharField(max_length=200, blank=True)
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    sgst       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    cgst       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.labor_work} — Rs.{self.total}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Labor Charge Removed Items'


class UsedVehicleLaborDetailLine(models.Model):
    charge     = models.ForeignKey(UsedVehicleLaborCharge, on_delete=models.CASCADE, related_name='labor_details')
    labor_work = models.ForeignKey('masters.LabourWork', on_delete=models.PROTECT)
    quantity   = models.IntegerField(default=0, blank=True)
    amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    sgst       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    cgst       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.labor_work} — Rs.{self.total}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Labor Detail Lines'


class UsedVehicleLaborSpareItem(models.Model):
    charge   = models.ForeignKey(UsedVehicleLaborCharge, on_delete=models.CASCADE, related_name='spares_used')
    item     = models.ForeignKey('spares.SparesItem', on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=3, default=1, blank=True)
    rate     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    total    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.item} x {self.quantity}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Labor Spare Items'


class UsedVehicleServiceInvoice(DocStatusMixin, models.Model):
    job_card        = models.OneToOneField(UsedVehicleJobCard, on_delete=models.PROTECT, related_name='service_invoice')
    branch          = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # Tier 9b main-nav findings: the reference snapshots customer/vehicle info
    # onto the invoice; Django otherwise derives it through job_card. Added
    # additively -- same snapshot-field treatment already applied to
    # service.ServiceInvoice. The reference's itemized billing_details/
    # spares_list child tables are deliberately NOT duplicated (totals stay
    # computed from the labor/spares/outwork sources), same acknowledged
    # boundary as service.ServiceInvoice. See docs/audit/DEVIATIONS.md.
    warehouse_status = models.CharField(max_length=50, blank=True)
    vehicle_no      = models.CharField(max_length=50, blank=True)
    vehicle_name    = models.CharField(max_length=200, blank=True)
    party_name      = models.ForeignKey('customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    email           = models.EmailField(blank=True)
    labor_total     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    spares_total    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    outwork_total   = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    subtotal        = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    gst_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    final_amount    = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    invoice_date    = models.DateField()
    created_at      = models.DateTimeField(auto_now_add=True)

    def calculate_totals(self):
        from decimal import Decimal
        subtotal = (self.labor_total or Decimal('0')) + (self.spares_total or Decimal('0')) + (self.outwork_total or Decimal('0'))
        self.subtotal = subtotal
        gst_rate = Decimal('18')
        try:
            from accounts.models import CompanySettings
            gst_rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
        except Exception:
            pass
        self.gst_amount = (subtotal * gst_rate / Decimal('100')).quantize(Decimal('0.01'))
        self.final_amount = subtotal + self.gst_amount - (self.discount_amount or Decimal('0'))
        self.save(update_fields=['subtotal', 'gst_amount', 'final_amount'])

    def __str__(self):
        return f"USINV-{self.pk} | JC-{self.job_card_id} — Rs.{self.final_amount}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Service Invoices'


# ---------------------------------------------------------------------------
# Phase 4 — Used Vehicle Job Card inspection-checklist child tables (embedded
# directly in Job Card Creation, mirroring service/models.py's New Vehicle set;
# no Table2/Table3 variants exist in the reference for used vehicles, and the
# 14 single-shape "<Part> Details Table" reference doctypes are collapsed into
# one UsedVehiclePartsCheckItem model with a `category` discriminator).
# ---------------------------------------------------------------------------

class UsedVehicleComplaintDetail(models.Model):
    class Status(models.TextChoices):
        PENDING   = 'pending',   'Pending'
        COMPLETED = 'completed', 'Completed'

    job_card           = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, null=True, blank=True, related_name='complaint_details')
    final_inspection   = models.ForeignKey('UsedVehicleFinalInspection', on_delete=models.CASCADE, null=True, blank=True, related_name='complaints_table',
                                            help_text='Phase 10 -- the reference reuses this same child doctype on Final Inspection. '
                                                       'Exactly one of job_card/final_inspection is set in practice -- enforced by which '
                                                       'inline formset a row is created through (see used_vehicles/forms.py), not a model '
                                                       'clean() check: Django sets an inline formset child\'s FK only at save() time, after '
                                                       'formset.is_valid() already ran, so a clean()-level exactly-one-set check would reject '
                                                       'every legitimate new row before the FK is ever assigned.')
    customer_complaint = models.ForeignKey('masters.JobcardComplaintMaster', on_delete=models.PROTECT, related_name='+')
    details             = models.TextField(blank=True)
    status               = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    complaint_check_box  = models.BooleanField(default=False)
    estimated_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.customer_complaint} (JC-{self.job_card_id or self.final_inspection_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Complaint Details'


class UsedVehicleSupervisorObservation(models.Model):
    job_card             = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, null=True, blank=True, related_name='supervisor_observations')
    final_inspection     = models.ForeignKey('UsedVehicleFinalInspection', on_delete=models.CASCADE, null=True, blank=True, related_name='supervisor_recomment',
                                              help_text='Phase 10 -- same dual-FK pattern as UsedVehicleComplaintDetail above, same reason '
                                                         'for not enforcing exactly-one-set via clean()')
    complaint            = models.ForeignKey('masters.JobcardSupervisorObservationMaster', on_delete=models.PROTECT, related_name='+')
    details              = models.TextField(blank=True)
    complaint_check_box  = models.BooleanField(default=False)
    estimated_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.complaint} (JC-{self.job_card_id or self.final_inspection_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Supervisor Observations'


class UsedVehicleEngineDetailRow(models.Model):
    job_card      = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, related_name='engine_details')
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

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Engine Detail Rows'


class UsedVehicleLightDetail(models.Model):
    job_card = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, related_name='light_details')
    items    = models.CharField(max_length=200, blank=True)
    yes      = models.BooleanField(default=False)
    no       = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Light Details'


class UsedVehicleChasisDetailRow(models.Model):
    job_card   = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, related_name='chasis_details')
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

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Chasis Detail Rows'


class UsedVehiclePartsCheckItem(models.Model):
    """Collapses 14 reference doctypes (Brake/Fork/Cables/Bulb/Indicator/
    Rubbers/Foot Rest/Oil Seals/Packing/Handle Bar and Mount/Number Plate/
    Chain/Clutch/Body Parts Details Table) into one model -- all 14 share the
    exact same 3 fields (spares, change_need_yes, change_need_no) in the
    reference; only the section/category differs."""
    class Category(models.TextChoices):
        BRAKE       = 'brake',       'Brake'
        FORK        = 'fork',        'Fork'
        CABLES      = 'cables',      'Cables'
        BULB        = 'bulb',        'Bulb'
        INDICATOR   = 'indicator',   'Indicator'
        RUBBERS     = 'rubbers',     'Rubbers'
        FOOT_REST   = 'foot_rest',   'Foot Rest'
        OIL_SEALS   = 'oil_seals',   'Oil Seals'
        PACKING     = 'packing',     'Packing'
        HANDLE_BAR  = 'handle_bar',  'Handle Bar and Mount'
        NUMBER_PLATE = 'number_plate', 'Number Plate'
        CHAIN       = 'chain',       'Chain'
        CLUTCH      = 'clutch',      'Clutch'
        BODY_PARTS  = 'body_parts',  'Body Parts'

    job_card         = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, related_name='parts_check_items')
    category         = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    spares           = models.CharField(max_length=200, blank=True)
    change_need_yes  = models.BooleanField(default=False)
    change_need_no   = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.get_category_display()}: {self.spares} (JC-{self.job_card_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Parts Check Items'


class UsedVehicleOthersDetail(models.Model):
    """Reference: 'Job Card Others Table' -- distinct shape from the 14
    collapsed parts-check categories above (which include an 'Others' category
    of their own, i.e. reference's 'Others Details Table')."""
    job_card         = models.ForeignKey(UsedVehicleJobCard, on_delete=models.CASCADE, related_name='others_details')
    items            = models.CharField(max_length=200, blank=True)
    others_check_box = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.items} (JC-{self.job_card_id})"

    class Meta:
        verbose_name_plural = 'Used Vehicle Others Details'


@receiver(post_save, sender=UsedVehicleBayIn)
def on_used_vehicle_bay_in_submitted(sender, instance, **kwargs):
    if instance.docstatus == UsedVehicleBayIn.DocStatus.SUBMITTED:
        _advance_used_vehicle_job_card_status(instance.job_card, UsedVehicleJobCard.ServiceStatus.IN_BAY)


@receiver(post_save, sender=UsedVehicleBayOut)
def on_used_vehicle_bay_out_submitted(sender, instance, **kwargs):
    if instance.docstatus == UsedVehicleBayOut.DocStatus.SUBMITTED:
        _advance_used_vehicle_job_card_status(instance.job_card, UsedVehicleJobCard.ServiceStatus.IN_PROGRESS)


@receiver(post_save, sender=UsedVehicleOutworkEntryIssue)
def on_used_vehicle_outwork_issue_submitted(sender, instance, **kwargs):
    if instance.docstatus == UsedVehicleOutworkEntryIssue.DocStatus.SUBMITTED:
        _advance_used_vehicle_job_card_status(instance.job_card, UsedVehicleJobCard.ServiceStatus.OUTWORK)


@receiver(post_save, sender=UsedVehicleOutworkEntryReturn)
def on_used_vehicle_outwork_return_submitted(sender, instance, **kwargs):
    if instance.docstatus == UsedVehicleOutworkEntryReturn.DocStatus.SUBMITTED and not instance.rework:
        _advance_used_vehicle_job_card_status(instance.job_card, UsedVehicleJobCard.ServiceStatus.FINAL_INSPECTION)


@receiver(post_save, sender=UsedVehicleFinalInspection)
def on_used_vehicle_final_inspection_submitted(sender, instance, **kwargs):
    if instance.docstatus == UsedVehicleFinalInspection.DocStatus.SUBMITTED:
        status = UsedVehicleJobCard.ServiceStatus.FINAL_INSPECTION if instance.rework else UsedVehicleJobCard.ServiceStatus.READY
        _advance_used_vehicle_job_card_status(instance.job_card, status)


# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------

@receiver(post_save, sender=UsedVehicleDelivery)
def on_used_vehicle_delivered(sender, instance, **kwargs):
    """Same convention as sales.models.on_delivery_created (Phase 1): advance
    the sale status and mark the register-no stock sold, gated on submit."""
    if instance.docstatus != UsedVehicleDelivery.DocStatus.SUBMITTED:
        return
    sale = instance.sale
    if sale.sale_status != UsedVehicleSale.SaleStatus.DELIVERED:
        sale.sale_status = UsedVehicleSale.SaleStatus.DELIVERED
        sale.save(update_fields=['sale_status'])
    reg = sale.vehicle_number
    if reg.stock_status != UsedVehicleRegisterNo.StockStatus.SOLD:
        reg.stock_status = UsedVehicleRegisterNo.StockStatus.SOLD
        reg.save(update_fields=['stock_status'])


@receiver(post_save, sender=UsedVehiclePurchaseReceipt)
def on_used_vehicle_received(sender, instance, **kwargs):
    """Reference calls `Used_vehicle_insert` from the Purchase Receipt as well as
    the Purchase Invoice, so vehicles become stock at whichever arrives first.
    Django wired only the invoice, so a dealer who received goods and invoiced
    later had those vehicles invisible to stock in between -- unallottable,
    unsellable, unreportable.

    The receipt line carries `item_code` as free text rather than a link, so the
    model is resolved against UsedVehicleModel.code, which is unique. A code that
    matches nothing is skipped rather than guessed at: a wrong vehicle model on a
    stock record is worse than a missing one, and the operator can still create
    it from the invoice.

    Never blocks the submit for a resolution failure -- the goods have physically
    arrived. It does keep the invoice side's sold/reserved guard, because
    overwriting a vehicle someone has already sold is data loss, not a mistype.
    """
    if instance.docstatus != UsedVehiclePurchaseReceipt.DocStatus.SUBMITTED:
        return
    from django.core.exceptions import ValidationError

    for item in instance.purchase_items.all():
        if not item.register_number:
            continue
        model = UsedVehicleModel.objects.filter(code=item.item_code).first()
        if model is None:
            continue
        existing = UsedVehicleRegisterNo.objects.filter(
            registration_no=item.register_number).first()
        if existing and existing.stock_status in (
            UsedVehicleRegisterNo.StockStatus.SOLD,
            UsedVehicleRegisterNo.StockStatus.RESERVED,
        ):
            raise ValidationError(
                f"Registration number {item.register_number} is already recorded as "
                f"{existing.get_stock_status_display()} — cannot re-receive a vehicle "
                f"still tied to an existing sold/reserved record."
            )
        UsedVehicleRegisterNo.objects.update_or_create(
            registration_no=item.register_number,
            defaults={
                'used_vehicle': model,
                'chassis_no': item.chasis_number,
                'engine_no': item.engine_number,
                'branch': instance.branch,
                'stock_status': UsedVehicleRegisterNo.StockStatus.AVAILABLE,
                'purchase_date': instance.required_date,
            },
        )


@receiver(post_save, sender=UsedVehiclePurchaseInvoice)
def on_used_vehicle_purchased(sender, instance, **kwargs):
    """Submitting a Purchase Invoice makes its line-item register numbers
    available stock, mirroring sales.VehicleAllotment's save()-side-effect
    convention from Phase 1. Rejects reusing a registration number that's
    already Sold or Reserved, to prevent silently overwriting an existing
    vehicle's stock record. An Available-status registration number is
    deliberately still freely re-touchable (see
    test_resubmitting_a_purchase_invoice_with_an_available_registration_no_still_updates_it
    in used_vehicles/tests.py) -- a genuine data-correction re-run."""
    if instance.docstatus != UsedVehiclePurchaseInvoice.DocStatus.SUBMITTED:
        return
    from django.core.exceptions import ValidationError
    for item in instance.items.all():
        if not item.registration_no:
            continue
        existing = UsedVehicleRegisterNo.objects.filter(registration_no=item.registration_no).first()
        if existing and existing.stock_status in (
            UsedVehicleRegisterNo.StockStatus.SOLD,
            UsedVehicleRegisterNo.StockStatus.RESERVED,
        ):
            raise ValidationError(
                f"Registration number {item.registration_no} is already recorded as "
                f"{existing.get_stock_status_display()} — cannot re-purchase a vehicle "
                f"still tied to an existing sold/reserved record."
            )
        UsedVehicleRegisterNo.objects.update_or_create(
            registration_no=item.registration_no,
            defaults={
                'used_vehicle': item.used_vehicle,
                'color': item.color,
                'chassis_no': item.chassis_no,
                'engine_no': item.engine_no,
                'branch': instance.branch,
                'stock_status': UsedVehicleRegisterNo.StockStatus.AVAILABLE,
                'purchase_date': instance.invoice_date,
            },
        )


# ---------------------------------------------------------------------------
# Phase 8c — Used Vehicle Master Settings: the used-vehicle counterpart of
# customers.VehicleMasterSettings. Submit creates real UsedVehicleRegisterNo
# rows -- the same confirmed-gap "batch intake" purpose, for used stock.
# ---------------------------------------------------------------------------

class UsedVehicleMasterSettings(DocStatusMixin, models.Model):
    master_no             = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    vehicle                = models.ForeignKey(UsedVehicleModel, on_delete=models.PROTECT, related_name='master_settings')
    has_exchange_vehicle   = models.BooleanField(default=False)
    service_settings       = models.ForeignKey(
        'service.VehicleServiceMaster', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text='Shared with the new-vehicle side -- reuses the existing service.VehicleServiceMaster '
                   'rather than a duplicate masters-app model'
    )
    exchange_vehicle_id    = models.ForeignKey(
        'sales.ExchangeVehicle', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text='Reference Link target is a standalone Exchange Vehicle Master, shared with the '
                   'new-vehicle side; Django has no such freestanding master, so this points '
                   'directly at sales.ExchangeVehicle'
    )
    created_at             = models.DateTimeField(auto_now_add=True)
    created_by             = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.master_no:
            with transaction.atomic():
                last = UsedVehicleMasterSettings.objects.select_for_update().order_by('-id').values_list('master_no', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.master_no = f'USED-VEH-MAS-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.master_no

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Master Settings'


class UsedVehicleMasterSettingsItem(models.Model):
    master          = models.ForeignKey(UsedVehicleMasterSettings, on_delete=models.CASCADE, related_name='items')
    vehicle_name    = models.ForeignKey(UsedVehicleModel, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    model           = models.CharField(max_length=200)
    register_number = models.CharField(max_length=50)
    chasis_no       = models.CharField(max_length=100, blank=True, verbose_name='Chasis No',
                                        help_text='Optional here, unlike the new-vehicle side -- used vehicles are identified primarily by registration number (reference-confirmed asymmetry)')
    engine          = models.CharField(max_length=100)
    color           = models.ForeignKey(UsedVehicleColor, on_delete=models.PROTECT, related_name='+')
    color_code      = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.master.master_no} | {self.register_number}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Master Settings Items'


@receiver(post_save, sender=UsedVehicleMasterSettings)
def on_used_vehicle_master_settings_submitted(sender, instance, **kwargs):
    if instance.docstatus != UsedVehicleMasterSettings.DocStatus.SUBMITTED:
        return
    for row in instance.items.all():
        if UsedVehicleRegisterNo.objects.filter(registration_no=row.register_number).exists():
            continue  # Duplicate registration number -- skip, don't crash on the unique constraint
        UsedVehicleRegisterNo.objects.create(
            registration_no=row.register_number,
            used_vehicle=instance.vehicle,
            color=row.color,
            chassis_no=row.chasis_no,
            engine_no=row.engine,
            stock_status=UsedVehicleRegisterNo.StockStatus.AVAILABLE,
        )


# ---------------------------------------------------------------------------
# Phase 8d — Used Vehicle Sales Setting (non-submittable config master).
# ---------------------------------------------------------------------------

class UsedVehicleSalesSetting(models.Model):
    setting_no  = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True,
                                       help_text='Reference marks this field hidden with no client-script consumer; kept as a real editable field here')
    created_at  = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.setting_no:
            with transaction.atomic():
                last = UsedVehicleSalesSetting.objects.select_for_update().order_by('-id').values_list('setting_no', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.setting_no = f'USED-VEH-SAL-SET-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.setting_no

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Sales Settings'


class UsedVehicleSalesSettingItem(models.Model):
    setting       = models.ForeignKey(UsedVehicleSalesSetting, on_delete=models.CASCADE, related_name='items')
    vehicle_no    = models.ForeignKey(UsedVehicleRegisterNo, on_delete=models.SET_NULL, null=True, blank=True)
    purchase_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True,
                                         help_text='Reference computes this via an unreadable server method; kept manually editable here')
    maintain_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True,
                                         help_text='Reference computes this via an unreadable server method; kept manually editable here')
    base_rate     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    gross_profit  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True,
                                         help_text='Computed as base_rate - (purchase_cost + maintain_cost), '
                                                    'matching the reference Client Script formula exactly')

    def save(self, *args, **kwargs):
        self.gross_profit = (self.base_rate or 0) - ((self.purchase_cost or 0) + (self.maintain_cost or 0))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.setting.setting_no} | {self.vehicle_no or '—'}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Sales Setting Items'


class UsedVehicleInsuranceUpdate(DocStatusMixin, models.Model):
    """Reference: 'Used Vehicle Insurance Update' -- purchasing/renewing insurance on a used
    vehicle that's in stock with no or expired cover. Found during the round-3 live-verification
    sweep (27_not_in_main_nav.md); a genuinely missing, cleanly-shaped document -- no unreadable
    server logic involved, unlike most of what's left in that bucket."""

    class InsuranceStatus(models.TextChoices):
        NO_INSURANCE = 'no_insurance', 'Vehicle with No Insurance'
        EXPIRED = 'expired', 'Vehicle with Expired Insurance'

    class PaymentMethod(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    _amend_reset_number_field = 'update_no'

    update_no        = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    register_no       = models.ForeignKey(UsedVehicleRegisterNo, on_delete=models.PROTECT, related_name='insurance_updates')
    insurance_status  = models.CharField(max_length=20, choices=InsuranceStatus.choices)
    insurance_name    = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='+')
    policy_number     = models.CharField(max_length=100)
    start_date        = models.DateField()
    end_date          = models.DateField()
    amount            = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    payment_method    = models.CharField(max_length=10, choices=PaymentMethod.choices)
    from_account      = models.CharField(max_length=100, blank=True,
                                          help_text='No Chart of Accounts model exists in Django -- free text, '
                                                     'matching the accounts_from/accounts_to precedent used throughout')
    to_account        = models.CharField(max_length=100, blank=True)
    ref_no            = models.CharField(max_length=100, blank=True)
    ref_date          = models.DateField(null=True, blank=True)
    created_at        = models.DateTimeField(auto_now_add=True)
    created_by        = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.update_no:
            with transaction.atomic():
                last = UsedVehicleInsuranceUpdate.objects.select_for_update().order_by('-id').values_list('update_no', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.update_no = f'UVIU-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.update_no

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Insurance Updates'


class VehicleTransferMaster(DocStatusMixin, models.Model):
    """Reference: 'Vehicle Transfer Master' -- transfers a used vehicle to a
    dealer or records it as the dealership's own purchase (Tier 9 deep
    parity walk, docs/audit/TIER9_DEEP_PARITY_FINDINGS.md). The reference's
    'loadVehicleDetail' onchange (auto-filling vehicle_name/engine_number/
    chasis_number/color/... from the selected registration_number) is
    replicated at save() time instead of a live client-side callback --
    same end result, populated once on create rather than on field-focus."""

    class TransferTo(models.TextChoices):
        DEALER       = 'dealer',       'Dealer'
        OWN_PURCHASE = 'own_purchase', 'Own Purchase'

    class RCBookStatus(models.TextChoices):
        PENDING   = 'pending',   'Pending'
        COMPLETED = 'completed', 'Completed'

    class YesNo(models.TextChoices):
        NO  = 'no',  'No'
        YES = 'yes', 'Yes'

    amended_from = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    date = models.DateField()
    registration_number = models.ForeignKey(UsedVehicleRegisterNo, on_delete=models.PROTECT, related_name='transfers')
    transfer_to = models.CharField(max_length=20, choices=TransferTo.choices)
    rc_book_status = models.CharField(max_length=20, choices=RCBookStatus.choices, blank=True)
    dealer_name = models.ForeignKey('customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='vehicle_transfers')
    engine_number = models.CharField(max_length=100, blank=True)
    vehicle_name = models.ForeignKey('customers.BikeModel', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    chasis_number = models.CharField(max_length=100, blank=True)
    manufactured_company = models.CharField(max_length=200, blank=True)
    party_name = models.CharField(max_length=200, blank=True)
    model_name = models.CharField(max_length=200, blank=True, verbose_name='Model')
    color = models.CharField(max_length=50, blank=True)
    rc_book_received = models.CharField(max_length=3, choices=YesNo.choices, blank=True)
    rc_book_number = models.CharField(max_length=100, blank=True)
    vehicle_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    noc = models.CharField(max_length=3, choices=YesNo.choices, blank=True, verbose_name='NOC')
    to_received = models.CharField(max_length=3, choices=YesNo.choices, blank=True, verbose_name='T.O Received')
    insurance = models.CharField(max_length=3, choices=YesNo.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.transfer_to == self.TransferTo.OWN_PURCHASE:
            self.dealer_name = None
        if self.registration_number_id and not self.chasis_number:
            self.chasis_number = self.registration_number.chassis_no
        if self.registration_number_id and not self.engine_number:
            self.engine_number = self.registration_number.engine_no
        super().save(*args, **kwargs)

    @property
    def naming_series(self):
        return 'VEH-TRAN-DEALER-' if self.transfer_to == self.TransferTo.DEALER else 'VEH-TRAN-PUR-'

    def __str__(self):
        return f"{self.naming_series}{self.pk}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Vehicle Transfer Masters'


# NOTE: 'Used Vehicle Spares Issue' was briefly (2026-07-29) modeled here as a
# new UsedVehicleSparesIssue/UsedVehicleSparesIssueItem doctype during the
# Tier 9b pass, based on an incomplete check that only looked in this file.
# It was removed the same day once spares.SparesIssueAlteration was found to
# already cover this exact capability: it has a `used_vehicle_job_card` FK
# (spares/models.py) alongside its new-vehicle `job_card` FK, a clean()
# validator enforcing exactly one is set, and is fully wired into real
# views/forms (spares/views.py, spares/forms.py) -- not a dangling field.
# See docs/audit/TIER9B_MAIN_NAV_FINDINGS.md for the correction record.


class UsedVehicleSalesFinanceEntry(DocStatusMixin, models.Model):
    """Reference: 'Used Vehicle Sales Finance Entry' -- the payment-receipt
    sibling of Used Vehicle Sales Finance (UsedVehicleFinanceLoan), mirroring
    billing.SalesFinanceEntry on the new-vehicle side. Tier 9b round 16."""
    class PaymentEntry(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    entry_date     = models.DateField(null=True, blank=True, verbose_name='Date')
    bank_name      = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    payment_entry  = models.CharField(max_length=10, choices=PaymentEntry.choices, blank=True)
    reference_no   = models.CharField(max_length=100, blank=True)
    reference_date = models.DateField(null=True, blank=True)
    total_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    def submit(self, user):
        # Reference (Used Vehicle Sales Finance Entry.before_save): "Please Give
        # Atleast One Data in Sales Finance Entry Child Table". Mirror of
        # billing.SalesFinanceEntry.submit -- the reference duplicates the
        # doctype for used vehicles, so the rule duplicates with it.
        if not self.items.exists():
            raise ValueError(
                'Add at least one row to the finance entry before submitting it.'
            )
        super().submit(user)
        # Reference (used_dis_amount_update / used_disbursment_amount_bank_type_update):
        # the used-vehicle twin of billing.SalesFinanceEntry.submit (Phase 2d).
        # Without it a financier could pay out against a used-vehicle sale and
        # nothing recorded it -- the loan still read as undisbursed and the
        # money never reached the ledger.
        from decimal import Decimal

        from billing.models import post_gl_entry

        total = Decimal(0)
        for item in self.items.select_related('finance_loan'):
            disbursed = Decimal(item.disbursement_amount or item.amount or 0)
            total += disbursed
            UsedVehicleFinanceLoan.objects.filter(pk=item.finance_loan_id).update(
                disbursement_amount=disbursed,
            )
            UsedVehicleSalesFinanceEntryItem.objects.filter(pk=item.pk).update(
                finance_entry_status='completed',
            )
        post_gl_entry(
            self, 'used_vehicles.UsedVehicleSalesFinanceEntry', 'Bank',
            'Accounts Receivable', total,
            f'Auto-posted on submit: used-vehicle finance disbursement {self.pk}',
            entry_date=self.entry_date, user=user,
        )

    def __str__(self):
        return f"UVSFE-{self.pk}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Used Vehicle Sales Finance Entries'


class UsedVehicleSalesFinanceEntryItem(models.Model):
    """Reference's 'sales_finance_entry' child table -- one approved
    UsedVehicleFinanceLoan per row within a disbursement batch."""
    entry        = models.ForeignKey(UsedVehicleSalesFinanceEntry, on_delete=models.CASCADE, related_name='items')
    finance_loan = models.ForeignKey(UsedVehicleFinanceLoan, on_delete=models.PROTECT, related_name='finance_entries')
    customer     = models.ForeignKey(
        'customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    # Mirrors billing.SalesFinanceEntryItem (Phase 2d). actual_amount is what
    # the loan sanctioned, disbursement_amount what the financier actually
    # released (they differ when DC/PF is deducted at source), dc_amount that
    # documentation charge.
    actual_amount        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    disbursement_amount  = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    dc_amount            = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    finance_entry_status = models.CharField(
        max_length=20, blank=True,
        choices=[('pending', 'Pending'), ('completed', 'Completed')], default='pending',
    )

    def __str__(self):
        return f"{self.entry} | {self.finance_loan}"

    class Meta:
        verbose_name_plural = 'Used Vehicle Sales Finance Entry Items'


@receiver(post_save, sender=UsedVehicleOutworkEntryIssue)
def on_uv_outwork_issue_stock(sender, instance, **kwargs):
    """Reference (Used Vehicle Outwork Entry Issue.before_submit -> stock_count_update): spares handed to an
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
                rack=None, bin=None,
                defaults={'quantity': 0},
            )
            StockLedger.objects.filter(pk=ledger.pk).update(
                quantity=F('quantity') + sign * _D(line.quantity or 0))

    if instance.docstatus == UsedVehicleOutworkEntryIssue.DocStatus.SUBMITTED and not instance.stock_posted:
        _move(-1)
        UsedVehicleOutworkEntryIssue.objects.filter(pk=instance.pk).update(stock_posted=True)
        instance.stock_posted = True
    elif (instance.docstatus == UsedVehicleOutworkEntryIssue.DocStatus.CANCELLED
            and instance.stock_posted and not instance.stock_reversed):
        _move(+1)
        UsedVehicleOutworkEntryIssue.objects.filter(pk=instance.pk).update(stock_reversed=True)
        instance.stock_reversed = True
