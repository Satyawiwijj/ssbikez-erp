"""Payments can be collected against documents, not just invoices.

The reference ERP puts a "Make Payment" button on several documents that are not
invoices. `billing.Payment.invoice` was a mandatory FK, so nothing could attach
to them: each carried a `pending_amount` an operator typed by hand, which no
code derived or decremented. Collect the money and the figure on screen stayed
exactly where it was. That single cause accounted for nine of the fourteen
blocking behavioural deviations in BEHAVIOUR_MATRIX.csv.

A payment now attaches EITHER to an invoice OR to a document, identified by
(reference_doctype, reference_docname) -- the same idiom JournalEntry already
uses, rather than eight nullable foreign keys or Django's ContentType framework.

Scope, deliberately: collections only. Documents where money flows OUT need a
running party balance that does not exist here yet (the accounts-payable gap in
DEVIATIONS.md), and posting an outgoing payment as an incoming one would be
worse than not posting it at all. RTO Expenses Creation is therefore untouched.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import Branch
from billing.models import Invoice, JournalEntry, Payment
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, ModeOfPayment, Supplier
from rto.models import (NumberOrderEntryCreation, NumberReceiptEntryCreation,
                        RegistrationArea)
from sales.models import VehicleSalesOrder


class PaymentAgainstADocumentTests(TestCase):
    def setUp(self):
        self.mode = ModeOfPayment.objects.create(name='PC Cash')
        self.customer = Customer.objects.create(full_name='PC Cust', phone='9876577777')
        bike = BikeModel.objects.create(
            brand='PC', model_name='PC Model', ex_showroom_price=Decimal('60000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='PCCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=stock, total_amount=Decimal('60000'),
            delivery_date=date(2026, 9, 1))
        agent = Supplier.objects.create(supplier_name='PC Agent')
        oe = NumberOrderEntryCreation.objects.create(sales_order=self.order, agent=agent)
        self.doc = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'),
            pay_mode=self.mode,
            registration_area=RegistrationArea.objects.create(name='PC Area'),
            invoice_no='PC-01', rate=Decimal('1000'))
        # NumberReceiptEntryCreation.save() DERIVES `total` from `rate` plus
        # company GST -- setting `total` directly is overwritten. Read back what
        # the model actually computed and assert against that, so this test
        # tracks the real arithmetic instead of a number hardcoded here.
        self.doc.refresh_from_db()
        self.total = self.doc.total
        assert self.total > 0, 'fixture failed to produce a collectable total'

    def _pay(self, amount, status=Payment.PaymentStatus.COMPLETED):
        doctype, docname = self.doc.payment_reference
        return Payment.objects.create(
            reference_doctype=doctype, reference_docname=docname,
            pay_mode=self.mode, amount=Decimal(amount), payment_status=status,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())

    def test_a_payment_attaches_to_a_document(self):
        p = self._pay('400')
        self.assertIsNone(p.invoice_id)
        self.assertEqual(p.reference_doctype, 'rto.NumberReceiptEntryCreation')
        self.assertEqual(list(self.doc.payments()), [p])

    def test_pending_is_derived_from_what_was_actually_received(self):
        self.assertEqual(self.doc.recalculate_pending(), self.total)
        self._pay('400')
        self.assertEqual(self.doc.recalculate_pending(), self.total - Decimal('400'))
        self._pay(self.total - Decimal('400'))
        self.assertEqual(self.doc.recalculate_pending(), Decimal('0'))

    def test_the_derived_value_is_persisted(self):
        self._pay('250')
        self.doc.recalculate_pending()
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.pending_amount, self.total - Decimal('250'))

    def test_a_pending_payment_does_not_reduce_the_balance(self):
        """It has not been banked. Counting it would understate what is owed."""
        self._pay('400', status=Payment.PaymentStatus.PENDING)
        self.assertEqual(self.doc.amount_received, Decimal('0'))
        self.assertEqual(self.doc.recalculate_pending(), self.total)

    def test_over_collection_clamps_at_zero_rather_than_going_negative(self):
        self._pay(self.total + Decimal('500'))
        self.assertEqual(self.doc.recalculate_pending(), Decimal('0'))

    def test_completing_a_payment_posts_a_general_ledger_entry(self):
        p = self._pay('400')
        entry = JournalEntry.objects.get(source_payment=p)
        lines = list(entry.lines.all())
        self.assertEqual(len(lines), 2)
        self.assertEqual(sum(l.debit for l in lines), sum(l.credit for l in lines))
        self.assertEqual(sum(l.debit for l in lines), Decimal('400'))
        self.assertIn('rto.NumberReceiptEntryCreation', entry.description)

    def test_gl_posting_is_idempotent(self):
        p = self._pay('400')
        p.save()
        p.save()
        self.assertEqual(JournalEntry.objects.filter(source_payment=p).count(), 1)


class PaymentAttachmentRulesTests(TestCase):
    def setUp(self):
        self.mode = ModeOfPayment.objects.create(name='PA Cash')
        self.customer = Customer.objects.create(full_name='PA Cust', phone='9876588888')

    def _invoice(self):
        return Invoice.objects.create(
            invoice_number='PA-INV-1', customer=self.customer,
            subtotal=Decimal('1000'), final_amount=Decimal('1000'),
            invoice_date=date(2026, 8, 1))

    def test_a_payment_attached_to_nothing_is_rejected(self):
        p = Payment(pay_mode=self.mode, amount=Decimal('100'),
                    payment_method=Payment.Method.CASH)
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        # Deliberately a NON-FIELD error. Keying it to 'invoice' made Django
        # raise "has no field named 'invoice'" on any form that does not declare
        # that field -- which the collect-payment form does not, since the view
        # sets the attachment rather than the operator. A rule about the record
        # as a whole belongs on the record.
        self.assertIn('__all__', ctx.exception.message_dict)

    def test_a_payment_attached_to_both_is_rejected(self):
        """Otherwise the money counts twice -- once against the invoice and
        once against the document."""
        p = Payment(invoice=self._invoice(), reference_doctype='rto.RegpayCreation',
                    reference_docname='1', pay_mode=self.mode, amount=Decimal('100'),
                    payment_method=Payment.Method.CASH)
        with self.assertRaises(ValidationError):
            p.full_clean()

    def test_an_invoice_payment_still_works_unchanged(self):
        """Regression: making `invoice` nullable must not disturb the existing
        invoice payment path, which posts Dr Cash / Cr Accounts Receivable."""
        inv = self._invoice()
        p = Payment.objects.create(
            invoice=inv, pay_mode=self.mode, amount=Decimal('600'),
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())
        p.full_clean()
        entry = JournalEntry.objects.get(source_payment=p)
        self.assertIn('PA-INV-1', entry.description)
        inv.recalculate_balance()
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('400.00'))
