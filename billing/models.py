from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import DocStatusMixin


def _voucher_type(name):
    """Resolve a Voucher Type master row by name, creating it on first use.

    The General Ledger's party and voucher-type filters read
    JournalEntry.customer / .supplier / .voucher_type. Auto-posting never set
    any of the three, so both filters matched nothing on real data -- the
    report came back empty and looked broken. Tests never caught it because
    they assert on ledger totals, not on filtering by party.
    """
    from masters.models import VoucherTypeMaster
    obj, _ = VoucherTypeMaster.objects.get_or_create(type_name=name)
    return obj


def split_gst(gst_amount, customer=None):
    """Split a GST amount into (cgst, sgst, igst).

    Interstate-aware: if `customer` is given and its `.state` is set and
    differs (case-insensitively) from `CompanySettings.state`, this is an
    interstate sale — the whole `gst_amount` goes to IGST and CGST/SGST are
    both zero. Otherwise (customer is None, customer.state is blank, or it
    matches the company's state) this is the pre-existing intrastate
    behaviour: split across CGST/SGST using the company's actual rates
    instead of assuming an even 50/50 split.

    `customer` is optional and defaults to None so existing callers that
    haven't been updated yet keep getting the old intrastate-only behaviour
    (backward compatible) rather than breaking outright — but every call
    site in this codebase has been updated to pass the customer through.
    """
    from decimal import Decimal
    from accounts.models import CompanySettings
    settings_ = CompanySettings.get_instance()

    if customer is not None:
        customer_state = (getattr(customer, 'state', '') or '').strip()
        company_state  = (settings_.state or '').strip()
        if customer_state and company_state and customer_state.lower() != company_state.lower():
            igst = gst_amount.quantize(Decimal('0.01'))
            return Decimal('0.00'), Decimal('0.00'), igst

    rate_total = (settings_.cgst_rate or 0) + (settings_.sgst_rate or 0)
    if rate_total:
        cgst = (gst_amount * settings_.cgst_rate / rate_total).quantize(Decimal('0.01'))
        sgst = (gst_amount * settings_.sgst_rate / rate_total).quantize(Decimal('0.01'))
    else:
        cgst = sgst = (gst_amount / Decimal('2')).quantize(Decimal('0.01'))
    return cgst, sgst, Decimal('0.00')


class Invoice(DocStatusMixin, models.Model):
    class PaymentType(models.TextChoices):
        CASH   = 'cash',   'Cash'
        BANK   = 'bank',   'Bank'

    class Status(models.TextChoices):
        UNPAID = 'unpaid', 'Unpaid'
        PAID   = 'paid',   'Paid'

    # A plain ForeignKey (not OneToOne): docstatus/amend means an order can
    # accumulate a cancelled invoice + its amended replacement over time.
    # Use VehicleSalesOrder.current_invoice for "the active one".
    # Nullable since 2026-08-01: the reference bridges several non-order
    # documents (Counter Sale, Vehicle Fittings, Inspay/Regpay Creation) into
    # accounting by raising a Sales Invoice on submit. Those have no sales
    # order, so one revenue path requires this to be optional. `clean()` below
    # still refuses an invoice with neither a sales order nor a customer.
    sales_order     = models.ForeignKey(
        'sales.VehicleSalesOrder',
        on_delete=models.PROTECT,
        related_name='invoices',
        null=True, blank=True,
    )
    # Direct customer for invoices raised without a sales order. Prefer
    # `effective_customer` when reading -- it falls back to the order.
    customer        = models.ForeignKey(
        'customers.Customer', on_delete=models.PROTECT,
        related_name='direct_invoices', null=True, blank=True,
    )
    invoice_number  = models.CharField(max_length=100, unique=True)
    subtotal        = models.DecimalField(max_digits=10, decimal_places=2)
    gst_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    gst_category    = models.CharField(max_length=30, blank=True, help_text='Snapshot at issue time')
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    final_amount    = models.DecimalField(max_digits=10, decimal_places=2)
    invoice_date    = models.DateField(db_index=True)
    payment_type    = models.CharField(max_length=10, choices=PaymentType.choices, blank=True)
    payment_due_date = models.DateField(null=True, blank=True)

    # MD approval workflow — a separate gate from the delivery-stage
    # Manager/Finance approval on VehicleDelivery
    md_approval_requested = models.BooleanField(default=False)
    md_approved           = models.BooleanField(default=False)
    md_approved_by        = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    md_approved_at        = models.DateTimeField(null=True, blank=True)

    # Tier 9b round 16 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md): reference's
    # 'Generate GST Bill' screen writes these onto the invoice itself.
    generate_gst_bill            = models.BooleanField(default=False)
    branch                       = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    warehouse                    = models.ForeignKey('masters.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    # Totals cluster
    total_quantity              = models.IntegerField(default=0, blank=True)
    finance_amount               = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    actual_refund_amount         = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    customer_refund_amount       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    delivery_discount            = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    sales_order_discount_amount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    refund_from_account          = models.CharField(max_length=200, blank=True)
    exchange_vehicle_amount      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    number_plate_amount          = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    advance_amount               = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    balance_payment              = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    # Tier 9b behaviour pass: the reference's manager override for the
    # outstanding-balance submit gate. An earlier round of this audit
    # mis-classified this as a UI-only toggle; it is load-bearing.
    allow_permission = models.BooleanField(
        default=False, verbose_name='Allow Permission (override balance gate)',
    )

    status                       = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)

    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-invoice_date']
        verbose_name_plural = 'Invoices'

    @property
    def effective_customer(self):
        """The customer this invoice bills, whether it came from a sales order
        or was raised directly (counter sale, fittings, RTO fees)."""
        if self.customer_id:
            return self.customer
        if self.sales_order_id:
            return self.sales_order.customer
        return None

    def recalculate_balance(self, save=True):
        """Derive `balance_payment` from the invoice total, the advance and the
        payments actually received.

        Reference (New Vehicle Sales Order.after_save via `balance_count`): the
        balance is computed, not typed. Django had the field on the form, in the
        model, and read by the submit gate -- and nothing computed it anywhere,
        so `Invoice.submit()`'s outstanding-balance gate passed by default on
        every invoice where nobody filled it in.

        Only COMPLETED payments count. Money not yet received is not money
        received, and treating a pending payment as settled is how the gate
        would have been talked around.
        """
        from decimal import Decimal
        received = Decimal('0')
        credited = Decimal('0')
        if self.pk:
            received = sum(
                (p.amount or Decimal('0')) for p in
                self.payments.filter(payment_status=Payment.PaymentStatus.COMPLETED)
            ) or Decimal('0')
            # A submitted Sales Invoice Return is a credit note: goods came
            # back, so that much of this invoice is no longer owed. Subtracted
            # here rather than written onto balance_payment by the return,
            # because this method recomputes from scratch on every payment and
            # would overwrite anything typed in.
            credited = self.returns.filter(
                docstatus=DocStatusMixin.DocStatus.SUBMITTED
            ).aggregate(t=models.Sum('total_amount'))['t'] or Decimal('0')
        balance = ((self.final_amount or Decimal('0'))
                   - (self.advance_amount or Decimal('0')) - received - credited)
        if self.balance_payment == balance:
            return balance
        self.balance_payment = balance
        if save and self.pk:
            # update() rather than save() -- this is called FROM save() and from
            # the Payment signal, and re-entering save() would recurse.
            Invoice.objects.filter(pk=self.pk).update(balance_payment=balance)
        return balance

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.recalculate_balance()

    def clean(self):
        from django.core.exceptions import ValidationError
        if not self.sales_order_id and not self.customer_id:
            raise ValidationError(
                'An invoice needs either a sales order or a direct customer.'
            )
        # Reference (New Vehicle Sales Invoice.before_save): "Apply Invoice
        # Discount the same way as Delivery Discount." A discount promised at
        # delivery that never reaches the invoice is one the customer was told
        # about and then billed for anyway.
        if (self.delivery_discount or 0) > 0 and not (self.discount_amount or 0):
            raise ValidationError({
                'discount_amount': 'Apply the invoice discount the same way as the '
                                   'delivery discount.'
            })

    def __str__(self):
        return f"{self.invoice_number} — Rs.{self.final_amount}"

    def submit(self, user):
        """Draft -> Submitted, then auto-post the sales-recognition entry to
        the General Ledger. GL posting only happens on a *real* submit
        (never for Draft/Cancelled invoices) because DocStatusMixin.submit()
        itself raises ValueError unless docstatus is currently Draft."""
        # Reference (New Vehicle Sales Invoice.before_submit): refuse to submit
        # while balance_payment is non-zero, unless allow_permission overrides.
        # Blocks on negative too -- an over-payment is just as unreconciled.
        if self.balance_payment and self.balance_payment != 0 and not self.allow_permission:
            raise ValueError(
                'Please pay the pending amount before submitting this invoice '
                f'(balance {self.balance_payment}).'
            )
        super().submit(user)
        self.post_journal_entry(user)
        self.apply_customer_advances(user)

    def apply_customer_advances(self, user=None):
        """Reference: `add_customer_refunds` on New Vehicle Sales Invoice submit.

        Settle the customer's pending advances against this invoice. Django
        recorded advances but applied none, so a customer could hold a paid
        advance and still read as owing the full amount.

        Only `advance` rows are touched -- a `refund` is money we owe *them*,
        the opposite direction -- and only rows not already tied to another
        invoice, so submitting invoice B never steals an advance already
        applied to invoice A.
        """
        customer = self.effective_customer
        if customer is None:
            return 0
        return RefundAdvance.objects.filter(
            customer=customer,
            transaction_type=RefundAdvance.TransactionType.ADVANCE,
            status=RefundAdvance.Status.PENDING,
            reference_invoice__isnull=True,
        ).update(
            reference_invoice=self,
            status=RefundAdvance.Status.PROCESSED,
            processed_by=user,
        )

    def cancel(self, user):
        """Submitted -> Cancelled, then reverse the GL entry this invoice
        posted on submit (if any). Without this, a cancelled invoice leaves
        its Accounts Receivable/Sales Revenue entries live forever, silently
        overstating both — an accounting-correctness gap independent of
        reference-server parity, previously accepted as a known limitation
        (see CLIENT_GUIDE.md, Known limitations). Idempotent the same way
        post_journal_entry is: reverse_journal_entry no-ops if already run."""
        super().cancel(user)
        self.reverse_journal_entry(user)

    def post_journal_entry(self, user=None):
        """Auto-create the balanced JournalEntry for this invoice:
        Dr Accounts Receivable / Cr Sales Revenue, both for final_amount.

        Idempotency guard mirrors VASStockMovement's source_* OneToOneField
        pattern in vas/models.py: JournalEntry.source_invoice is a OneToOne
        back-reference, so `hasattr(self, 'journal_entry')` is True once a
        line has been posted for this invoice, and a second call is a no-op.
        Simplification: this posts subtotal/GST as a single lump sum against
        two accounts rather than breaking GST out into its own GL line(s) —
        deliberately kept simple per the brief.
        """
        if hasattr(self, 'journal_entry'):
            return self.journal_entry
        entry = JournalEntry.objects.create(
            entry_date=self.invoice_date,
            description=f'Auto-posted on submit: Sales Invoice {self.invoice_number}',
            reference=self.invoice_number,
            reference_doctype='billing.Invoice',
            reference_docname=str(self.pk),
            created_by=user,
            source_invoice=self,
            customer=self.effective_customer,
            voucher_type=_voucher_type('Sales Invoice'),
            # System auto-posting, not a manual voucher -- the approval gate
            # (JournalEntry.submit()) is for journal_entry_create only.
            approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
        )
        from masters.models import Account
        receivable, _ = Account.objects.get_or_create(name='Accounts Receivable')
        sales_revenue, _ = Account.objects.get_or_create(name='Sales Revenue')
        JournalEntryLine.objects.create(entry=entry, account=receivable, debit=self.final_amount)
        JournalEntryLine.objects.create(entry=entry, account=sales_revenue, credit=self.final_amount)
        return entry

    # Marker written to JournalEntry.reference_number on a reversal entry so
    # it can be told apart from the original post_journal_entry entry even
    # though both share reference_doctype='billing.Invoice' and the same
    # reference_docname (the original never sets reference_number).
    _REVERSAL_REFERENCE_NUMBER = 'CANCEL-REVERSAL'

    def reverse_journal_entry(self, user=None):
        """Post the mirror-image JournalEntry of post_journal_entry's
        Dr Accounts Receivable / Cr Sales Revenue, net-zeroing this
        invoice's GL impact on cancel. Tagged with the same
        reference_doctype/reference_docname as the original entry (so both
        show up together against this invoice in the GL); idempotency uses
        reference_number as a distinguishing marker instead, since an
        Invoice can only be cancelled once — DocStatusMixin.cancel already
        raises ValueError on a second call — but this guard keeps
        reverse_journal_entry safe to call standalone, e.g. from a future
        data-fix script."""
        if not hasattr(self, 'journal_entry'):
            return None
        if JournalEntry.objects.filter(
            reference_doctype='billing.Invoice', reference_docname=str(self.pk),
            reference_number=self._REVERSAL_REFERENCE_NUMBER,
        ).exists():
            return None
        original = self.journal_entry
        entry = JournalEntry.objects.create(
            entry_date=self.cancelled_at.date() if self.cancelled_at else self.invoice_date,
            description=f'Reversal on cancel: Sales Invoice {self.invoice_number}',
            reference=self.invoice_number,
            reference_doctype='billing.Invoice',
            reference_docname=str(self.pk),
            reference_number=self._REVERSAL_REFERENCE_NUMBER,
            created_by=user,
            customer=self.effective_customer,
            voucher_type=_voucher_type('Sales Invoice'),
            approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
        )
        for line in original.lines.all():
            JournalEntryLine.objects.create(
                entry=entry, account=line.account,
                debit=line.credit, credit=line.debit,
            )
        return entry

    def recompute_totals(self):
        """Sum InvoiceItem.total across this invoice's items and re-derive
        subtotal/gst_amount/final_amount from the result — mirrors the
        InvoiceForm.clean() cascade formula exactly so the two paths never
        disagree. Called after the items formset is saved — see
        billing/views.py invoice_create/invoice_update."""
        from decimal import Decimal
        from accounts.models import CompanySettings
        from accounts.utils import recompute_total_from_items

        self.subtotal = recompute_total_from_items(self, 'items', 'total')
        if self.subtotal > Decimal('0'):
            try:
                rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
            except Exception:
                rate = Decimal('18')
            self.gst_amount = (self.subtotal * rate / Decimal('100')).quantize(Decimal('0.01'))
        else:
            self.gst_amount = Decimal('0')
        self.final_amount = self.subtotal + self.gst_amount - (self.discount_amount or Decimal('0'))
        self.save(update_fields=['subtotal', 'gst_amount', 'final_amount'])


class InvoiceItem(models.Model):
    """Priced line items on the invoice — matches reference "Items" table."""
    invoice   = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items')
    item_code = models.CharField(max_length=100, blank=True)
    # Added 2026-08-13 for Sales Invoice Return: the return gate has to compare
    # what is being credited against "what was invoiced", and that had no number
    # to read -- Invoice carried only a header total_quantity. Defaults to 1 so
    # every line written before today, and every line the invoice screen writes,
    # keeps its existing total (quantity 1 x rate - discount == rate - discount).
    quantity  = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    rate      = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    discount  = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    total     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        if self.discount and self.rate and self.discount > self.rate:
            raise ValidationError({'discount': 'Discount cannot exceed the rate.'})

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Invoice Items'

    def __str__(self):
        return f"{self.item_code} — Rs.{self.total}"

    def save(self, *args, **kwargs):
        # Defensive guard: rate/discount are blank=True DecimalFields with no
        # null=True (so the DB column is NOT NULL), so a partially-filled
        # invoice item row can reach here with either set to None
        # (form-level clean_rate/clean_discount on InvoiceItemLineForm should
        # already coerce blank -> 0, but guard here too in case any other
        # caller constructs/saves an InvoiceItem directly with None).
        if self.rate is None:
            self.rate = 0
        if self.discount is None:
            self.discount = 0
        if self.quantity is None:
            self.quantity = 1
        # quantity x rate - discount, in that order, because that is the order
        # static/js/erp-calc.js already computes on screen. Screen and server
        # disagreeing about a line total is how figures change on save.
        self.total = self.quantity * self.rate - self.discount
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Sales Invoice Return (credit note)
#
# Client review 13-Aug-2026 scored "Sales & Returns" at 5%; for the return half
# the honest figure was 0 -- no model, no view, no URL, no template. Taking a
# vehicle or a part back had nowhere to be recorded, so the reversal happened by
# hand in the ledger or not at all.
#
# Modelled as its own document rather than a negative Invoice: a credit note has
# to stay tellable-apart from a sale in every invoice-based report, and
# Invoice.invoice_number is unique, so a "negative invoice" would need a second
# number for the same commercial event.
# ---------------------------------------------------------------------------

class SalesInvoiceReturn(DocStatusMixin, models.Model):
    return_number = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    invoice       = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='returns')
    return_date   = models.DateField(db_index=True)
    reason        = models.TextField(blank=True)
    subtotal      = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    gst_amount    = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    # Snapshot of the split at credit time, the same three-way split
    # `split_gst` gives the sale. Stored rather than recomputed on read so a
    # later change to the company's rates cannot restate an issued credit note.
    cgst_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    sgst_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    igst_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    total_amount  = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_by    = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-return_date', '-created_at']
        verbose_name_plural = 'Sales Invoice Returns'

    def __str__(self):
        return f"{self.return_number or f'SRET-{self.pk}'} — Rs.{self.total_amount}"

    def save(self, *args, **kwargs):
        if not self.return_number:
            from django.db import transaction
            with transaction.atomic():
                last = SalesInvoiceReturn.objects.select_for_update().order_by('-id').values_list(
                    'return_number', flat=True).first()
                next_seq = 1
                if last and last.startswith('SRET-'):
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.return_number = f'SRET-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def clean(self):
        # Keyed to 'invoice', which SalesInvoiceReturnForm declares -- a model
        # error keyed to a field the form does not carry is a 500, not a
        # validation message (see accounts.forms.RemapUnknownFieldErrorsMixin).
        if self.invoice_id and not self.invoice.is_submitted:
            raise ValidationError({
                'invoice': 'Only a submitted invoice can be returned against. A draft '
                           'invoice has recognised no revenue to credit back, and a '
                           'cancelled one has already had its revenue reversed.'
            })

    @property
    def gl_reference_number(self):
        """Distinguishes this credit note's journal entry from the invoice's own.

        The entry is filed under the invoice (reference_doctype/docname), so
        sale and credit note read together in the General Ledger; post_gl_entry
        keys idempotency on the triple including reference_number, so this is
        what stops it colliding with the invoice's original posting (which
        leaves reference_number blank) or its cancel reversal.
        """
        return f'SALES-RETURN-{self.pk}'

    def recompute_totals(self, save=True):
        """Derive subtotal/GST/total from the child rows, by the same cascade
        Invoice.recompute_totals uses, so a credit note can never value the
        same goods differently from the sale it credits."""
        from decimal import Decimal
        from accounts.models import CompanySettings
        from accounts.utils import recompute_total_from_items

        self.subtotal = recompute_total_from_items(self, 'items', 'total')
        if self.subtotal > Decimal('0'):
            try:
                rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
            except Exception:
                rate = Decimal('18')
            self.gst_amount = (self.subtotal * rate / Decimal('100')).quantize(Decimal('0.01'))
        else:
            self.gst_amount = Decimal('0')
        self.cgst_amount, self.sgst_amount, self.igst_amount = split_gst(
            self.gst_amount, self.invoice.effective_customer if self.invoice_id else None)
        self.total_amount = self.subtotal + self.gst_amount
        if save and self.pk:
            self.save(update_fields=['subtotal', 'gst_amount', 'cgst_amount',
                                     'sgst_amount', 'igst_amount', 'total_amount'])
        return self.total_amount

    def already_returned_quantity(self, invoice_item_id):
        """How much of one invoice line other SUBMITTED returns have credited.

        Drafts do not count: nothing has been refunded until submit, and
        counting them would let an abandoned draft block a legitimate return.
        Cancelled ones do not count either -- a cancelled credit note has had
        its ledger entry reversed, so the quantity is genuinely back.
        """
        return SalesInvoiceReturnItem.objects.filter(
            invoice_item_id=invoice_item_id,
            sales_return__invoice_id=self.invoice_id,
            sales_return__docstatus=self.DocStatus.SUBMITTED,
        ).exclude(sales_return_id=self.pk).aggregate(t=models.Sum('quantity'))['t'] or 0

    def validate_quantities(self):
        """Refuse to credit more of a line than was ever sold.

        Grouped by invoice line rather than checked row by row, so neither two
        rows inside this return nor two separate half-returns against the same
        line can add up past what was invoiced -- which is how a customer gets
        refunded twice for one item.
        """
        rows = self.items.filter(invoice_item__isnull=False).values(
            'invoice_item').annotate(qty=models.Sum('quantity'))
        for row in rows:
            item = InvoiceItem.objects.filter(pk=row['invoice_item']).first()
            if item is None:
                continue
            if item.invoice_id != self.invoice_id:
                raise ValueError(
                    f'Line "{item.item_code}" belongs to a different invoice.')
            already = self.already_returned_quantity(item.pk)
            if already + (row['qty'] or 0) > (item.quantity or 0):
                raise ValueError(
                    f'Cannot return {row["qty"]} of "{item.item_code}": '
                    f'{item.quantity} were invoiced and {already} '
                    f'{"has" if already == 1 else "have"} already been returned.'
                )

    def submit(self, user):
        from decimal import Decimal
        from django.db import transaction
        if not self.invoice.is_submitted:
            raise ValueError(
                'Only a submitted invoice can be returned against '
                f'({self.invoice.invoice_number} is '
                f'{self.invoice.get_docstatus_display()}).')
        if not self.items.exists():
            raise ValueError('Add at least one line to this return before submitting it.')
        with transaction.atomic():
            # Recomputed rather than trusted: the stored totals were derived
            # when the rows were saved, and the refund posted below has to match
            # the rows as they stand now, not as they once were.
            self.recompute_totals()
            if (self.total_amount or Decimal('0')) <= Decimal('0'):
                raise ValueError('A return worth nothing credits nothing — '
                                 'give at least one line a quantity and a rate.')
            self.validate_quantities()
            super().submit(user)
            self.post_journal_entry(user)
            self.invoice.recalculate_balance()

    def cancel(self, user):
        from django.db import transaction
        with transaction.atomic():
            super().cancel(user)
            self.reverse_journal_entry(user)
            self.invoice.recalculate_balance()

    def post_journal_entry(self, user=None):
        """The mirror image of Invoice.post_journal_entry: a sale debits
        Accounts Receivable and credits Sales Revenue, so a credit note against
        it does exactly the opposite."""
        return post_gl_entry(
            self.invoice, 'billing.Invoice', 'Sales Revenue', 'Accounts Receivable',
            self.total_amount,
            f'Auto-posted on submit: Sales Return {self.return_number} against '
            f'{self.invoice.invoice_number}',
            entry_date=self.return_date, user=user,
            reference=self.invoice.invoice_number,
            reference_number=self.gl_reference_number,
        )

    def reverse_journal_entry(self, user=None):
        """Net-zero this credit note on cancel. Not `reverse_gl_entry`: that
        helper finds the original by reference_number='', which for
        reference_doctype='billing.Invoice' is the invoice's own sale entry."""
        from django.utils import timezone
        return post_gl_entry(
            self.invoice, 'billing.Invoice', 'Accounts Receivable', 'Sales Revenue',
            self.total_amount,
            f'Reversal on cancel: Sales Return {self.return_number}',
            entry_date=(self.cancelled_at.date() if self.cancelled_at else timezone.localdate()),
            user=user, reference=self.invoice.invoice_number,
            reference_number=f'{self.gl_reference_number}-REVERSAL',
        )


class SalesInvoiceReturnItem(models.Model):
    sales_return = models.ForeignKey(
        SalesInvoiceReturn, on_delete=models.CASCADE, related_name='items')
    # Nullable so a credit note can still carry a free-text line for something
    # billed outside the items table; the quantity gate simply has nothing to
    # check for such a row, which is why validate_quantities() skips it.
    invoice_item = models.ForeignKey(
        InvoiceItem, on_delete=models.PROTECT, related_name='return_items',
        null=True, blank=True, verbose_name='Invoice Line')
    item_code    = models.CharField(max_length=100, blank=True)
    quantity     = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    rate         = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, blank=True, validators=[MinValueValidator(0)])
    total        = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['pk']
        verbose_name_plural = 'Sales Invoice Return Items'

    def __str__(self):
        return f"{self.item_code or self.invoice_item} x{self.quantity} — Rs.{self.total}"

    def save(self, *args, **kwargs):
        if self.quantity is None:
            self.quantity = 0
        if self.rate is None:
            self.rate = 0
        if not self.item_code and self.invoice_item_id:
            self.item_code = self.invoice_item.item_code
        self.total = self.quantity * self.rate
        super().save(*args, **kwargs)


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH   = 'cash',   'Cash'
        CARD   = 'card',   'Card'
        UPI    = 'upi',    'UPI'
        NEFT   = 'neft',   'NEFT'
        CHEQUE = 'cheque', 'Cheque'

    class PaymentStatus(models.TextChoices):
        PENDING   = 'pending',   'Pending'
        COMPLETED = 'completed', 'Completed'
        FAILED    = 'failed',    'Failed'

    # Nullable since 2026-08-12. The reference puts a "Make Payment" button on
    # eight documents that are not invoices -- Used Vehicle Delivery, Used
    # Vehicle Invoice, New Vehicle Delivery Note, Inspay Creation, Regpay
    # Creation, Number Receipt Entry Creation, RTO Expenses Creation and
    # Exchange Dealer Payment. While this FK was mandatory nothing could attach
    # to them, so their `pending_amount` was typed by hand and never reconciled.
    # See BEHAVIOUR_MATRIX.csv: nine blocking deviations, one cause.
    invoice               = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name='payments',
        null=True, blank=True,
    )
    # The document this payment was collected against, when it is not an
    # Invoice. Same (doctype, docname) idiom JournalEntry already uses for
    # exactly this purpose, rather than eight nullable foreign keys or Django's
    # ContentType framework -- the codebase avoids both.
    reference_doctype     = models.CharField(
        max_length=100, blank=True, db_index=True,
        help_text='e.g. "rto.NumberReceiptEntryCreation" when this payment is '
                  'collected against a document rather than an invoice.',
    )
    reference_docname     = models.CharField(max_length=50, blank=True, db_index=True)
    payment_number        = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    branch                = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    pay_mode              = models.ForeignKey(
        'masters.ModeOfPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text="Reference: mandatory Link, distinct from payment_method.",
    )
    bank_name             = models.CharField(max_length=200, blank=True, help_text="eval:doc.payment_type === 'Bank' in the reference.")
    bank_ref_no           = models.CharField(max_length=100, blank=True)
    bank_ref_date         = models.DateField(null=True, blank=True)
    payment_default_account = models.CharField(max_length=200, blank=True)
    payment_method        = models.CharField(
        max_length=50,
        choices=Method.choices,
    )
    transaction_reference = models.CharField(max_length=255, blank=True, null=True)
    amount                = models.DecimalField(max_digits=10, decimal_places=2)
    payment_status        = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
        db_index=True,
    )
    payment_date          = models.DateTimeField(blank=True, null=True)
    created_at            = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date']
        verbose_name_plural = 'Payments'

    def clean(self):
        # Reference (Customer Payment.before_save): a receipt with no mode of payment cannot be banked
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.pay_mode:
            errors['pay_mode'] = 'Please select pay mode.'
        # A payment must be attached to exactly one thing. Both would make the
        # money count twice -- once against the invoice and once against the
        # document; neither leaves it reconciling nothing.
        has_doc = bool(self.reference_doctype and self.reference_docname)
        # Raised as a NON-FIELD error on purpose. Keying it to 'invoice' made
        # Django blow up with "has no field named 'invoice'" on any form that
        # does not declare that field -- which the collect-payment form does
        # not, because the view sets the attachment rather than the operator.
        # That is the same defect found and fixed in RTOPaymentForm earlier in
        # this audit; a rule about the record as a whole belongs on the record,
        # not on one of its fields.
        attachment_error = None
        if self.invoice_id and has_doc:
            attachment_error = (
                'A payment belongs either to an invoice or to a document, not both.')
        elif not self.invoice_id and not has_doc:
            attachment_error = (
                'Attach this payment to an invoice, or to another document.')
        if errors:
            raise ValidationError(errors)
        if attachment_error:
            raise ValidationError(attachment_error)

    @property
    def attached_to(self):
        """What this payment settles, for display -- an invoice number or the
        document reference."""
        if self.invoice_id:
            return self.invoice.invoice_number
        if self.reference_doctype:
            return f'{self.reference_doctype}#{self.reference_docname}'
        return 'unattached'

    def __str__(self):
        return (f"{self.payment_number or f'PAY-{self.pk}'} | {self.attached_to} "
                f"— {self.payment_method} Rs.{self.amount}")

    def save(self, *args, **kwargs):
        # Same is_new-then-super().save()-then-post-effects shape as
        # VASStockMovement.save() in vas/models.py, but the post_journal_entry()
        # trigger itself no longer depends on is_new (see post_journal_entry
        # docstring) -- any save() that leaves this Payment COMPLETED attempts
        # to post, and post_journal_entry()'s own idempotency guard makes
        # repeated saves (or a Pending -> Completed transition) safe.
        if not self.payment_number:
            # CUS-PAY- prefix: this model only ever represents a payment
            # received FROM a customer -- there's no Supplier Payment model
            # yet (see DEVIATIONS.md accounts-payable gap), so SUP-PAY- has
            # no call site to use it today.
            from django.db import transaction
            with transaction.atomic():
                last = Payment.objects.select_for_update().order_by('-id').values_list('payment_number', flat=True).first()
                next_seq = 1
                if last and last.startswith('CUS-PAY-'):
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.payment_number = f'CUS-PAY-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)
        if self.payment_status == self.PaymentStatus.COMPLETED:
            self.post_journal_entry()

    def post_journal_entry(self):
        """Auto-create the balanced JournalEntry for this completed payment:
        Dr Cash/Bank / Cr Accounts Receivable, both for `amount`.

        Fires on ANY save() that leaves payment_status COMPLETED -- a Payment
        created already-Completed, or one that starts Pending and is later
        transitioned to Completed (e.g. via the payment_reconciliation view
        in billing/_gap14_31_views.py, which now saves each Payment instance
        individually instead of a bulk QuerySet.update() so this hook fires).
        Previously this only fired for a Payment created already-COMPLETED,
        which meant a reconciled payment could show as "Completed" in the UI
        with no corresponding General Ledger entry ever posted -- the same
        class of bug as the Invoice.cancel() GL-reversal gap fixed earlier
        in this audit. Fixed as part of the Tier 2 (Billing/GL) parity walk.

        Account choice: 'Cash' for the Cash method, 'Bank' for every other
        (electronic/instrument) method -- Card/UPI/NEFT/Cheque/blank -- since
        none of those are physical cash into the till.

        Idempotency guard: same source_* OneToOneField pattern as Invoice
        (and as VASStockMovement in vas/models.py) via JournalEntry.source_payment.
        """
        if hasattr(self, 'journal_entry'):
            return self.journal_entry
        from django.utils import timezone
        entry_date = timezone.localdate()
        if self.payment_date:
            if hasattr(self.payment_date, 'date'):
                # A real datetime (the normal case via form-validated input).
                entry_date = self.payment_date.date()
            else:
                # payment_date arrived as a plain string/date -- e.g. a direct
                # Payment.objects.create(payment_date='2026-08-01', ...) call
                # that bypassed form validation's datetime coercion.
                from django.utils.dateparse import parse_date, parse_datetime
                parsed = parse_datetime(str(self.payment_date)) or parse_date(str(self.payment_date))
                if parsed:
                    entry_date = parsed.date() if hasattr(parsed, 'date') else parsed
        from masters.models import Account
        cash_or_bank_name = 'Cash' if self.payment_method == self.Method.CASH else 'Bank'
        cash_or_bank, _ = Account.objects.get_or_create(name=cash_or_bank_name)
        receivable, _ = Account.objects.get_or_create(name='Accounts Receivable')
        entry = JournalEntry.objects.create(
            entry_date=entry_date,
            description=f'Auto-posted on payment: {self.attached_to}',
            reference=self.transaction_reference or f'PAY-{self.pk}',
            reference_doctype='billing.Payment',
            reference_docname=str(self.pk),
            source_payment=self,
            customer=self.invoice.effective_customer if self.invoice_id else None,
            voucher_type=_voucher_type('Payment Entry'),
            approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
        )
        JournalEntryLine.objects.create(entry=entry, account=cash_or_bank, debit=self.amount)
        JournalEntryLine.objects.create(entry=entry, account=receivable, credit=self.amount)
        return entry


class PaymentAllocation(models.Model):
    """Reference: Customer Payment's 'customer_items' child table --
    ref_docname/allocate_amount/balance_amount per line, letting one
    receipt allocate across several outstanding invoices. DEVIATIONS.md:
    billing.Payment.invoice was a single mandatory FK to exactly one
    Invoice, with no way to record one payment against multiple invoices
    or a partial allocation split across documents.

    Additive, not a restructure of Payment: Payment.invoice/.amount
    remain the payment's primary invoice and total amount received
    (unchanged behavior, GL posting untouched) -- this table records any
    ADDITIONAL invoices the same lump-sum payment also settles. A cashier
    collecting one amount against several open invoices for the same
    customer records Payment against the first invoice, then adds a
    PaymentAllocation row per additional invoice covered.
    """
    payment          = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name='additional_allocations')
    invoice          = models.ForeignKey('Invoice', on_delete=models.PROTECT, related_name='payment_allocations')
    allocated_amount = models.DecimalField(max_digits=10, decimal_places=2)
    # Tier 9b round 16: the reference addresses the settled document through a
    # generic ref_doctype/ref_docname Dynamic Link pair; Django uses the
    # concrete invoice FK above -- stronger typing, same capability. These are
    # the reference's real snapshot/selection fields.
    total_amount     = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    balance_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    is_selected      = models.BooleanField(default=True, verbose_name='Select')

    def clean(self):
        from decimal import Decimal
        from django.core.exceptions import ValidationError
        if self.invoice_id and self.payment_id and self.invoice_id == self.payment.invoice_id:
            raise ValidationError({
                'invoice': "This is already the payment's primary invoice -- no separate allocation row needed."
            })
        if self.payment_id:
            already_allocated = self.payment.additional_allocations.exclude(pk=self.pk).aggregate(
                t=models.Sum('allocated_amount')
            )['t'] or Decimal('0')
            if already_allocated + (self.allocated_amount or Decimal('0')) > self.payment.amount:
                raise ValidationError({
                    'allocated_amount': f"Total allocated (₹{already_allocated + (self.allocated_amount or Decimal('0'))}) "
                                        f"cannot exceed the payment's total amount (₹{self.payment.amount})."
                })

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.payment} → {self.invoice} — Rs.{self.allocated_amount}"

    class Meta:
        verbose_name_plural = 'Payment Allocations'


class InsurancePolicy(models.Model):
    sales_order    = models.ForeignKey(
        'sales.VehicleSalesOrder',
        on_delete=models.PROTECT,
        related_name='insurance_policies'
    )
    provider_name  = models.CharField(max_length=255)
    policy_number  = models.CharField(max_length=100, unique=True)
    premium_amount = models.DecimalField(max_digits=10, decimal_places=2)
    start_date     = models.DateField()
    end_date       = models.DateField()
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Insurance Policies'

    def __str__(self):
        return f"{self.policy_number} | {self.provider_name} — Rs.{self.premium_amount}"


class FinanceLoan(DocStatusMixin, models.Model):
    """DocStatusMixin added 2026-07-29 (Tier 9b main-nav findings: reference's
    'Sales Finance' is is_submittable=1 with a mandatory naming_series/
    amended_from, this was a plain models.Model -- mirrors the same
    conversion already done for used_vehicles.UsedVehicleFinanceLoan.
    reference_erp_spec/18_Sales_Form.md:2340-2364."""
    class LoanStatus(models.TextChoices):
        ACTIVE   = 'active',   'Active'
        CLOSED   = 'closed',   'Closed'
        REJECTED = 'rejected', 'Rejected'

    sales_order     = models.OneToOneField(
        'sales.VehicleSalesOrder',
        on_delete=models.PROTECT,
        related_name='loan'
    )
    entry_date      = models.DateField(null=True, blank=True, verbose_name='Date')
    order_form      = models.ForeignKey(
        'masters.OrderFormSeries', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Order Form ID',
    )
    customer_name   = models.ForeignKey(
        'customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    vehicle_name    = models.ForeignKey(
        'customers.BikeModel', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    branch          = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    edit_finance_name = models.BooleanField(default=False, verbose_name='Edit Finance')
    finance_name    = models.ForeignKey(
        'masters.FinanceCompany', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='Finance Name',
    )
    bank_name       = models.CharField(max_length=100)
    loan_amount     = models.DecimalField(max_digits=10, decimal_places=2)
    interest_rate   = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    tenure_months   = models.IntegerField(null=True, blank=True)
    emi_amount      = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    emi_months      = models.IntegerField(default=0, blank=True)
    pfdc_amount     = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True, verbose_name='PF/DC Amount')
    disbursement_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, blank=True,
        help_text='Amount actually disbursed by the finance company -- if PF/DC amount exists, the reference reduces it before applying.',
    )
    approval_date   = models.DateField(null=True, blank=True)
    approval_no     = models.CharField(max_length=100, blank=True)
    loan_status     = models.CharField(
        max_length=20,
        choices=LoanStatus.choices,
        default=LoanStatus.ACTIVE
    )
    sanctioned_date = models.DateField(null=True, blank=True)
    first_emi_date  = models.DateField(null=True, blank=True)

    # GAP 29 — Hypothecation workflow
    HP_STATUS_CHOICES = [
        ('not_applicable', 'Not Applicable'),
        ('pending',        'HP Pending'),
        ('submitted',      'Submitted to RTO'),
        ('endorsed',       'HP Endorsed on RC'),
        ('released',       'HP Released'),
    ]
    hp_status            = models.CharField(
        max_length=20, choices=HP_STATUS_CHOICES, default='not_applicable'
    )
    hp_bank_name         = models.CharField(max_length=200, blank=True)
    hp_submission_date   = models.DateField(null=True, blank=True)
    hp_endorsement_date  = models.DateField(null=True, blank=True)
    hp_release_date      = models.DateField(null=True, blank=True)

    created_at      = models.DateTimeField(auto_now_add=True)


    def submit(self, user):
        """Reference (Sales Finance.before_submit -> finance_account_check):
        refuses the submit unless the financier has a ledger head.

        Gated only when a financier is actually named. A loan with none has no
        party to check, and blocking on that here would be a different rule from
        the one the reference states -- a missing financier is the mandatory-field
        question, not the chart-of-accounts one.

        The account is never auto-created: the whole point of the check is that
        somebody decided this financier is one the dealership settles with.
        """
        from masters.models import Account

        financier = self.finance_name
        if financier is not None and Account.for_finance_company(financier) is None:
            raise ValueError(
                f'{financier} has no ledger account. Create one under Accounts '
                f'(set its Finance Company) before submitting this finance record.')
        super().submit(user)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Finance Loans'

    def __str__(self):
        return f"LOAN-{self.pk} | {self.bank_name} — Rs.{self.loan_amount}"

    @property
    def loan_end_date(self):
        """Calculate loan end date from first EMI date + tenure."""
        if self.first_emi_date and self.tenure_months:
            from dateutil.relativedelta import relativedelta
            try:
                return self.first_emi_date + relativedelta(months=self.tenure_months)
            except Exception:
                pass
        return None

    @property
    def total_payable(self):
        """Simple interest estimate of total repayment."""
        from decimal import Decimal
        if self.loan_amount and self.interest_rate and self.tenure_months:
            years    = Decimal(str(self.tenure_months)) / Decimal('12')
            interest = self.loan_amount * (self.interest_rate / Decimal('100')) * years
            return self.loan_amount + interest
        return None


from django.conf import settings


# ---------------------------------------------------------------------------
# Supplier Payment / Accounts Payable (DEVIATIONS.md 2026-07-29)
#
# Reference's Supplier Payment doctype tracks payments made TO suppliers
# against outstanding purchase documents (Supplier Pay Child allocation
# table, cash/bank split, account resolution). Nothing on the Django side
# recorded or tracked what's actually been paid to a supplier against
# spares.PurchaseInvoice -- there was no accounts-payable ledger at all.
# ---------------------------------------------------------------------------

class SupplierPayment(DocStatusMixin, models.Model):
    payment_number = models.CharField(max_length=30, unique=True, blank=True, editable=False)
    supplier       = models.ForeignKey('masters.Supplier', on_delete=models.PROTECT, related_name='payments_made')
    branch         = models.ForeignKey(
        'accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    # Tier 9b round 17 (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)
    payment_type   = models.CharField(max_length=10, blank=True, choices=[('cash', 'Cash'), ('bank', 'Bank')])
    bank_name      = models.CharField(max_length=200, blank=True)
    bank_ref_no    = models.CharField(max_length=100, blank=True)
    bank_ref_date  = models.DateField(null=True, blank=True)
    reference_date = models.DateField(null=True, blank=True)
    payment_date   = models.DateField()
    account        = models.ForeignKey(
        'masters.Account', on_delete=models.PROTECT, related_name='supplier_payments',
        help_text='Cash/Bank account the payment was made from.',
    )
    amount         = models.DecimalField(max_digits=12, decimal_places=2)
    remarks        = models.TextField(blank=True)
    created_by     = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date', '-created_at']
        verbose_name_plural = 'Supplier Payments'

    def save(self, *args, **kwargs):
        if not self.payment_number:
            from django.db import transaction
            with transaction.atomic():
                last = SupplierPayment.objects.select_for_update().order_by('-id').values_list('payment_number', flat=True).first()
                next_seq = 1
                if last and last.startswith('SUP-PAY-'):
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.payment_number = f'SUP-PAY-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def submit(self, user):
        from decimal import Decimal
        from django.db import transaction
        with transaction.atomic():
            super().submit(user)
            self.post_journal_entry()
            # Only invoice-settling allocations mark an invoice paid. An
            # allocation against a document (RTO Expenses Creation and the like)
            # has no invoice to mark, and this loop assumed one always existed --
            # it raised AttributeError on None the moment the FK became nullable.
            for allocation in self.allocations.select_related(
                    'purchase_invoice').filter(purchase_invoice__isnull=False):
                invoice = allocation.purchase_invoice
                total_allocated = invoice.supplier_payment_allocations.aggregate(
                    t=models.Sum('allocated_amount')
                )['t'] or Decimal('0')
                if total_allocated >= invoice.grand_total:
                    invoice.payment_status = 'Paid'
                    invoice.save(update_fields=['payment_status'])

    def post_journal_entry(self):
        """Dr Accounts Payable / Cr Cash-or-Bank -- paying a supplier
        reduces both what we owe them (a liability) and our cash/bank
        (an asset). Same idempotency-guard pattern as Payment/Invoice."""
        if hasattr(self, 'journal_entry'):
            return self.journal_entry
        from masters.models import Account
        payable, _ = Account.objects.get_or_create(name='Accounts Payable')
        entry = JournalEntry.objects.create(
            entry_date=self.payment_date,
            description=f'Auto-posted: Supplier Payment {self.payment_number} to {self.supplier}',
            reference=self.payment_number,
            reference_doctype='billing.SupplierPayment',
            reference_docname=str(self.pk),
            source_supplier_payment=self,
            supplier=self.supplier,
            voucher_type=_voucher_type('Supplier Payment'),
            approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
        )
        JournalEntryLine.objects.create(entry=entry, account=payable, debit=self.amount)
        JournalEntryLine.objects.create(entry=entry, account=self.account, credit=self.amount)
        return entry

    def clean(self):
        # Reference (Supplier Payment.before_save): a payment with no type cannot be reconciled
        from django.core.exceptions import ValidationError
        errors = {}
        if not self.payment_type:
            errors['payment_type'] = 'Please select payment type.'
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.payment_number} | {self.supplier} — Rs.{self.amount}"


class SupplierPaymentAllocation(models.Model):
    """Reference: 'Supplier Pay Child' -- one purchase document per row,
    letting a single Supplier Payment settle several outstanding
    PurchaseInvoices at once (or partially settle one).

    Tier 9b round 16: the reference addresses the settled document through a
    generic ref_doctype/ref_docname Dynamic Link pair; Django uses a concrete
    purchase_invoice FK instead -- stronger typing, same capability. The
    snapshot/selection fields below are the reference's real ones."""
    payment          = models.ForeignKey(SupplierPayment, on_delete=models.CASCADE, related_name='allocations')
    # Nullable since 2026-08-13. The reference settles ANY purchase-side
    # document through its Dynamic Link, not only a Purchase Invoice -- RTO
    # Expenses Creation is the case that forced this, being money paid to an
    # agent with no purchase invoice behind it. The concrete FK stays for the
    # invoice case (stronger typing where the type is known); the generic pair
    # below carries everything else, matching how Payment attaches on the
    # collection side.
    purchase_invoice = models.ForeignKey('spares.PurchaseInvoice', on_delete=models.PROTECT,
                                         related_name='supplier_payment_allocations',
                                         null=True, blank=True)
    reference_doctype = models.CharField(max_length=100, blank=True, db_index=True)
    reference_docname = models.CharField(max_length=50, blank=True, db_index=True)
    invoice_no       = models.CharField(max_length=100, blank=True)
    invoice_date     = models.DateField(null=True, blank=True)
    total_amount     = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    balance_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    is_selected      = models.BooleanField(default=True, verbose_name='Select')
    allocated_amount = models.DecimalField(max_digits=12, decimal_places=2)

    def clean(self):
        # Settle exactly one thing. Both would allocate the same money twice;
        # neither would leave it settling nothing. Same rule as Payment.
        from django.core.exceptions import ValidationError
        has_ref = bool(self.reference_doctype and self.reference_docname)
        if self.purchase_invoice_id and has_ref:
            raise ValidationError(
                'An allocation settles a purchase invoice or a document, not both.')
        if not self.purchase_invoice_id and not has_ref:
            raise ValidationError(
                'Attach this allocation to a purchase invoice, or to another document.')

    @property
    def settles(self):
        if self.purchase_invoice_id:
            return str(self.purchase_invoice)
        if self.reference_doctype:
            return f'{self.reference_doctype}#{self.reference_docname}'
        return 'unattached'

    def __str__(self):
        return f"{self.payment} | {self.settles} — Rs.{self.allocated_amount}"

    class Meta:
        verbose_name_plural = 'Supplier Payment Allocations'


# ---------------------------------------------------------------------------
# GAP 18 — Refunds & Advances
# ---------------------------------------------------------------------------

class RefundAdvance(models.Model):
    class TransactionType(models.TextChoices):
        REFUND  = 'refund',  'Refund'
        ADVANCE = 'advance', 'Advance'

    class Status(models.TextChoices):
        PENDING   = 'pending',   'Pending'
        PROCESSED = 'processed', 'Processed'
        CANCELLED = 'cancelled', 'Cancelled'

    customer            = models.ForeignKey(
        'customers.Customer',
        on_delete=models.PROTECT, related_name='refunds_advances'
    )
    transaction_type    = models.CharField(max_length=20, choices=TransactionType.choices)
    amount              = models.DecimalField(max_digits=10, decimal_places=2)
    reference_invoice   = models.ForeignKey(
        Invoice, on_delete=models.SET_NULL, null=True, blank=True
    )
    reason              = models.TextField()
    payment_method      = models.CharField(max_length=50, blank=True)
    status              = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    processed_by        = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.transaction_type} — Rs.{self.amount} — {self.customer}"


# ---------------------------------------------------------------------------
# GAP 25 — Journal Entries / General Ledger
# ---------------------------------------------------------------------------

class JournalEntry(DocStatusMixin, models.Model):
    """
    Double-entry journal voucher — a header with one or more JournalEntryLine
    rows (account + debit/credit). Total debit must equal total credit
    across the lines (see clean()), matching standard double-entry
    accounting and the reference ERP's Journal Entry document.

    DocStatusMixin + approve added 2026-07-29 (DEVIATIONS.md: reference's
    Ledger Creation is Submittable and its before_submit script throws
    unless the approve checkbox is set -- a manual voucher can't go live
    without an approval step, and general_ledger() now only counts
    Submitted lines, so an unapproved Draft entry genuinely doesn't affect
    reported balances, not just cosmetically). System auto-posted entries
    (Invoice/Payment GL postings, reversals -- see post_journal_entry()/
    reverse_journal_entry() below and Payment.post_journal_entry()) are
    created directly as already-Submitted+approved, since they're system
    truth, not a human-entered voucher needing review -- the approval gate
    is specifically for the manual journal_entry_create flow.
    """
    approve             = models.BooleanField(
        default=False,
        help_text='Reference before_submit gate: a manual voucher cannot be Submitted '
                   'without this checked.',
    )
    entry_date          = models.DateField()
    description         = models.TextField()
    reference            = models.CharField(max_length=200, blank=True)
    is_vehicle_purchase = models.BooleanField(default=False, verbose_name='Vehicle Purchase')
    company_gstin       = models.CharField(max_length=20, blank=True, verbose_name='Company GSTIN')
    # Tier 9b main-nav findings: reference's 'Ledger Creation' header fields --
    # ledger_name/voucher_type are mandatory Links to masters already built in
    # an earlier tier (LedgerNameList/VoucherTypeMaster) but never wired here.
    ledger_name         = models.ForeignKey('masters.LedgerNameList', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    voucher_type        = models.ForeignKey('masters.VoucherTypeMaster', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    supplier            = models.ForeignKey(
        'masters.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text="Reference: shown when voucher_type == 'Purchase Invoice'.",
    )
    customer            = models.ForeignKey(
        'customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text="Reference: shown when voucher_type == 'Sales Invoice'.",
    )
    voucher_name        = models.CharField(max_length=100, blank=True, help_text='Reference: linked Purchase Invoice name.')
    voucher_name_sales  = models.CharField(max_length=100, blank=True, verbose_name='Voucher Name (Sales)', help_text='Reference: linked Sales Invoice name.')
    payment_mode        = models.CharField(
        max_length=10, choices=[('cash', 'Cash'), ('bank', 'Bank')], blank=True,
    )
    bank_name           = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='To Account',
    )
    is_gst              = models.BooleanField(default=False, verbose_name='Is GST')
    from_account        = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text="Reference: shown once approve is checked.",
    )
    to_account          = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text="Reference: shown once approve is checked.",
    )
    reference_doctype   = models.CharField(max_length=100, blank=True)
    reference_docname   = models.CharField(max_length=100, blank=True)
    reference_number    = models.CharField(max_length=100, blank=True)
    reference_date      = models.DateField(null=True, blank=True)
    number_plate_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    multi_currency      = models.BooleanField(default=False)
    created_by          = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    # Idempotency links for auto-posted entries -- same OneToOneField
    # "source_*" pattern VASStockMovement uses in vas/models.py
    # (source_invoice_item / source_amc_package / ...) to guarantee a given
    # source document posts at most one GL entry. NULL for manually-created
    # journal entries (journal_entry_create view), which don't set these.
    source_invoice      = models.OneToOneField(
        'Invoice', on_delete=models.SET_NULL, null=True, blank=True, related_name='journal_entry'
    )
    source_payment       = models.OneToOneField(
        'Payment', on_delete=models.SET_NULL, null=True, blank=True, related_name='journal_entry'
    )
    source_supplier_payment = models.OneToOneField(
        'SupplierPayment', on_delete=models.SET_NULL, null=True, blank=True, related_name='journal_entry'
    )
    created_at          = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-entry_date', '-created_at']
        verbose_name_plural = 'Journal Entries'
        indexes = [
            # Every posting and every reversal looks an entry up by the document
            # that produced it, and always by both halves together -- see
            # post_gl_entry / reverse_gl_entry. This is the fastest-growing
            # table in the application (one or more rows per financial event,
            # never deleted), so the lookup is the one worth an index.
            models.Index(fields=['reference_doctype', 'reference_docname'],
                         name='je_reference_idx'),
            # The General Ledger report and every period close scan by date.
            models.Index(fields=['entry_date'], name='je_entry_date_idx'),
        ]

    @property
    def total_debit(self):
        from decimal import Decimal
        return self.lines.aggregate(t=models.Sum('debit'))['t'] or Decimal('0')

    @property
    def total_credit(self):
        from decimal import Decimal
        return self.lines.aggregate(t=models.Sum('credit'))['t'] or Decimal('0')

    @property
    def is_balanced(self):
        return self.total_debit == self.total_credit

    def clean(self):
        # Reference (Ledger Creation.before_save): "Date must be within the
        # last ${allowed_days} days up to today." The window comes from
        # accounts.LedgerCreationDateMaster, which has carried a note since
        # Tier 9b that it had no consumer -- this is the consumer.
        #
        # allowed_days defaults to 0 and 0 means no restriction. Any other
        # reading would retroactively invalidate every voucher ever posted.
        from django.core.exceptions import ValidationError
        from django.utils import timezone

        from accounts.models import LedgerCreationDateMaster

        if not self.entry_date:
            return
        allowed = LedgerCreationDateMaster.objects.filter(pk=1).values_list(
            'allowed_days', flat=True).first() or 0
        # localdate(), not now().date(). TIME_ZONE is Asia/Kolkata, so UTC is
        # 5.5 hours behind: between local midnight and 05:30 the UTC date is
        # still yesterday, and a voucher dated today would be rejected as being
        # "in the future". The user's today is the local today.
        today = timezone.localdate()
        if self.entry_date > today:
            raise ValidationError({'entry_date': 'The voucher date cannot be in the future.'})
        if allowed and (today - self.entry_date).days > allowed:
            raise ValidationError({
                'entry_date': f'Date must be within the last {allowed} days up to today.'
            })

    def submit(self, user):
        if not self.approve:
            raise ValueError('Check "Approve" before submitting this journal entry.')
        if not self.is_balanced:
            raise ValueError('Cannot submit an unbalanced journal entry.')
        super().submit(user)

    def __str__(self):
        return f"JE-{self.pk} | {self.entry_date} | Dr/Cr Rs.{self.total_debit}"


class JournalEntryLine(models.Model):
    entry      = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name='lines')
    account    = models.ForeignKey(
        'masters.Account', on_delete=models.PROTECT, related_name='journal_lines',
        help_text='Reference: a Link to the Chart of Accounts. Was a free-text CharField -- '
                   'a stray typo would silently split a ledger balance across two rows with '
                   'nothing catching it.',
    )
    party_type = models.CharField(max_length=100, blank=True)
    party      = models.CharField(max_length=200, blank=True)
    debit      = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    credit     = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ['pk']

    def __str__(self):
        return f"{self.account} | Dr {self.debit} / Cr {self.credit}"


# ---------------------------------------------------------------------------
# Sales Invoice child tables (Tier 9 deep parity walk, docs/audit/
# TIER9_DEEP_PARITY_FINDINGS.md) -- attached to the existing Invoice header,
# the closest matching document, since the reference's own "Sales Invoice"
# has no other confirmed field table of its own in the extracted spec beyond
# these three child tables.
# ---------------------------------------------------------------------------

class InvoiceBillDetail(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='bill_details')
    particulars = models.CharField(max_length=255, blank=True)
    bill_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    discount_percentage = models.CharField(max_length=20, blank=True, verbose_name='Discount %')
    discount_amount = models.CharField(max_length=20, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.particulars} — {self.total}"


class InvoiceComplaintDetail(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='complaint_details')
    complaint_date = models.CharField(max_length=20, blank=True, verbose_name='Date')
    customer_complaint = models.CharField(max_length=255, blank=True)
    details = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.customer_complaint or f"Complaint #{self.pk}"


class InvoiceSparesListItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='spares_list_items')
    item_code = models.CharField(max_length=100, blank=True)
    item_name = models.CharField(max_length=200, blank=True)
    qty = models.IntegerField(default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.item_name} x{self.qty}"


# ---------------------------------------------------------------------------
# Tier 9b main-nav findings: reference's 'Sales Finance Entry' -- the
# payment-receipt sibling of Sales Finance (billing.FinanceLoan). Records the
# finance company actually disbursing against one or more approved loans.
# reference_erp_spec/18_Sales_Form.md:7182. See docs/audit/DEVIATIONS.md.
# ---------------------------------------------------------------------------

class SalesFinanceEntry(DocStatusMixin, models.Model):
    class PaymentType(models.TextChoices):
        CASH = 'cash', 'Cash'
        BANK = 'bank', 'Bank'

    entry_date     = models.DateField(null=True, blank=True, verbose_name='Date')
    finance        = models.ForeignKey(
        'masters.FinanceCompany', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    bank_name      = models.ForeignKey(
        'masters.Account', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    payment_type   = models.CharField(max_length=10, choices=PaymentType.choices, blank=True)
    reference_no   = models.CharField(max_length=100, blank=True, verbose_name='Reference No (Transfer No)')
    reference_date = models.DateField(null=True, blank=True)
    payment_status = models.CharField(
        max_length=20, choices=[('unpaid', 'Unpaid'), ('completed', 'Completed')], default='unpaid',
    )
    total_amount   = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    def submit(self, user):
        """Reference: d_amount_update / disbursment_amount_bank_type_update /
        dc_amount_split on submit.

        A finance batch is the financier paying us on several customers' behalf.
        Two things follow, and Django did neither: each loan learns what was
        actually disbursed, and the money is recognised as received. Without the
        first, a financier could pay and the loan still read as undisbursed.

        The reference splits into a cash and a bank server method; the only
        difference is which account the receipt lands in, so that is a parameter
        here rather than two code paths.
        """
        # Reference (Sales Finance Entry.before_save): "Please Give Atleast One
        # Data in Sales Finance Entry Child Table". An empty batch posts a zero
        # journal entry and marks nothing -- always a mistake, never an intent.
        if not self.items.exists():
            raise ValueError(
                'Add at least one row to the finance entry before submitting it.'
            )
        super().submit(user)
        from decimal import Decimal
        total = Decimal(0)
        for item in self.items.select_related('finance_loan'):
            disbursed = Decimal(item.disbursement_amount or item.amount or 0)
            total += disbursed
            FinanceLoan.objects.filter(pk=item.finance_loan_id).update(
                disbursement_amount=disbursed,
            )
            SalesFinanceEntryItem.objects.filter(pk=item.pk).update(
                finance_entry_status='completed',
            )
        cash_or_bank = 'Cash' if self.payment_type == self.PaymentType.CASH else 'Bank'
        post_gl_entry(
            self, 'billing.SalesFinanceEntry', cash_or_bank, 'Accounts Receivable', total,
            f'Auto-posted on submit: finance disbursement SFE-{self.pk}',
            entry_date=self.entry_date, user=user,
        )

    def __str__(self):
        return f"SFE-{self.pk} | {self.finance}"

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Sales Finance Entries'


class SalesFinanceEntryItem(models.Model):
    """Reference's 'sales_finance_entry_child' table -- one approved Sales
    Finance (FinanceLoan) per row within a single disbursement batch."""
    entry        = models.ForeignKey(SalesFinanceEntry, on_delete=models.CASCADE, related_name='items')
    finance_loan = models.ForeignKey(FinanceLoan, on_delete=models.PROTECT, related_name='finance_entries')
    order_form   = models.ForeignKey(
        'masters.OrderFormSeries', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Order Form ID',
    )
    customer     = models.ForeignKey(
        'customers.Customer', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    # Reference `sales_finance_entry_child` fields. actual_amount is what the
    # loan sanctioned; disbursement_amount is what the financier actually paid
    # (they differ when DC/PF is deducted at source); dc_amount is that
    # documentation charge.
    finance_name = models.ForeignKey(
        'masters.FinanceCompany', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )
    actual_amount       = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    disbursement_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    dc_amount           = models.DecimalField(max_digits=12, decimal_places=2, default=0, blank=True)
    finance_entry_status = models.CharField(
        max_length=20, blank=True,
        choices=[('pending', 'Pending'), ('completed', 'Completed')], default='pending',
    )

    def __str__(self):
        return f"{self.entry} | {self.finance_loan}"

    class Meta:
        verbose_name_plural = 'Sales Finance Entry Items'


# ---------------------------------------------------------------------------
# Revenue bridge (behaviour parity, 2026-08-01)
#
# The reference brings its custom doctypes into accounting by calling a
# `*_sales_invoice` server method on submit -- counter_sale_sales_invoice,
# vehicle_fittings_sales_invoice, inspay_sales_invoice, ltrt_sales_invoice.
# Django already did this for VAS packages (vas._create_vas_invoice) and
# used-vehicle purchases, but not for the documents below, so counter trade
# moved stock without ever reaching the ledger.
#
# One shared helper rather than four near-copies: the posting rules (GST split,
# GL entry, idempotency) must not drift apart between document types.
# ---------------------------------------------------------------------------

def post_source_revenue(source, prefix, amount, customer=None, invoice_date=None,
                        gst_amount=None):
    """Raise an Invoice for a non-order document and post it to the GL.

    `source` must have a nullable `invoice` FK. Idempotent: a source that
    already carries an invoice is left alone, so re-saving or re-submitting
    never double-posts -- the same guard `_create_vas_invoice` uses.

    Returns the Invoice, or None when there is nothing to recognise.
    """
    from decimal import Decimal
    from django.utils import timezone

    if getattr(source, 'invoice_id', None):
        return source.invoice
    amount = Decimal(amount or 0)
    if amount <= 0:
        return None                      # nothing to recognise; not an error

    gst = Decimal(gst_amount or 0)
    invoice = Invoice.objects.create(
        customer=customer,
        invoice_number=f'{prefix}-{source.pk}',
        subtotal=amount - gst,
        gst_amount=gst,
        final_amount=amount,
        invoice_date=invoice_date or timezone.localdate(),
    )
    invoice.post_journal_entry()
    type(source).objects.filter(pk=source.pk).update(invoice=invoice)
    source.invoice_id = invoice.pk
    return invoice


# Marker on the reference_number of a reversal entry, so it shares the source's
# reference_doctype/docname without colliding with the original's idempotency key.
GL_REVERSAL_MARKER = 'CANCEL-REVERSAL'


def post_gl_entry(source, reference_doctype, debit_account, credit_account, amount,
                  description, entry_date=None, user=None, reference=None,
                  reference_number=''):
    """Post one balanced two-line JournalEntry against a source document.

    The generic form of what `Invoice.post_journal_entry` does for sales
    invoices. Used by the documents that ARE their own invoice (a service
    invoice, a purchase invoice) and so must not mint a second `Invoice` --
    that would double-count them in every invoice-based report.

    Idempotent on the (reference_doctype, reference_docname, reference_number)
    triple, the same guard `Invoice.reverse_journal_entry` uses, so a reversal
    can share the first two and still be told apart. A non-positive amount
    posts nothing and is not an error -- a zero-value document is legitimate.
    """
    from decimal import Decimal

    from django.utils import timezone

    from masters.models import Account

    amount = Decimal(amount or 0)
    if amount <= 0:
        return None
    existing = JournalEntry.objects.filter(
        reference_doctype=reference_doctype, reference_docname=str(source.pk),
        reference_number=reference_number,
    ).first()
    if existing:
        return existing
    entry = JournalEntry.objects.create(
        entry_date=entry_date or timezone.localdate(),
        description=description,
        reference=reference or f'{reference_doctype}-{source.pk}',
        reference_doctype=reference_doctype,
        reference_docname=str(source.pk),
        reference_number=reference_number,
        created_by=user,
        approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
    )
    debit, _ = Account.objects.get_or_create(name=debit_account)
    credit, _ = Account.objects.get_or_create(name=credit_account)
    JournalEntryLine.objects.create(entry=entry, account=debit, debit=amount)
    JournalEntryLine.objects.create(entry=entry, account=credit, credit=amount)
    return entry


def reverse_gl_entry(source, reference_doctype, description, entry_date=None, user=None):
    """Post the mirror image of `post_gl_entry`'s entry, net-zeroing it on cancel.

    Tagged with reference_number=REVERSAL so it shares the source's
    reference_doctype/docname (both show against the document in the GL) while
    staying distinguishable for the idempotency check.
    """
    original = JournalEntry.objects.filter(
        reference_doctype=reference_doctype, reference_docname=str(source.pk),
        reference_number='',
    ).first()
    if original is None:
        return None
    if JournalEntry.objects.filter(
        reference_doctype=reference_doctype, reference_docname=str(source.pk),
        reference_number=GL_REVERSAL_MARKER,
    ).exists():
        return None
    from django.utils import timezone
    entry = JournalEntry.objects.create(
        entry_date=entry_date or timezone.localdate(),
        description=description,
        reference=original.reference,
        reference_doctype=reference_doctype,
        reference_docname=str(source.pk),
        reference_number=GL_REVERSAL_MARKER,
        created_by=user,
        approve=True, docstatus=JournalEntry.DocStatus.SUBMITTED,
    )
    for line in original.lines.all():
        JournalEntryLine.objects.create(
            entry=entry, account=line.account, debit=line.credit, credit=line.debit,
        )
    return entry



@receiver(post_save, sender=Payment)
def refresh_invoice_balance(sender, instance, **kwargs):
    """A payment changes what the invoice still owes, so the derived balance has
    to follow it -- otherwise the submit gate reads a figure that was correct
    before the customer paid."""
    if instance.invoice_id:
        instance.invoice.recalculate_balance()
