"""Money paid OUT against a document, derived rather than typed.

The payables mirror of billing/test_payment_collection.py. RTO Expenses Creation
pays an RTO agent: there is no purchase invoice behind it, so
SupplierPaymentAllocation -- which pointed only at a PurchaseInvoice -- could not
record it, and `pending_amount` stayed a number an operator typed.

The allocation now also carries reference_doctype / reference_docname, matching
how Payment attaches on the collection side and how the reference's own Dynamic
Link works.

The two directions are deliberately kept apart. A collection mixin and a
payables mixin, never one that nets them: a document that both received and paid
money has two balances, and adding them together would hide both.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Branch, User
from billing.models import SupplierPayment, SupplierPaymentAllocation
from masters.models import Account, ModeOfPayment, Supplier
from rto.models import RTOPayment


class RTOExpenseDisbursementTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='apuser', email='ap@example.com', password='Test-Pass-123!')
        self.supplier = Supplier.objects.create(supplier_name='AP Agent')
        self.branch = Branch.objects.create(branch_name='AP Branch')
        self.account = Account.objects.create(
            name='AP Bank', account_type=Account.AccountType.ASSET)
        self.mode = ModeOfPayment.objects.create(name='AP Bank Transfer')
        self.doc = RTOPayment.objects.create(
            direction=RTOPayment.Direction.EXPENSE, entry_date=date(2026, 8, 1),
            agent=self.supplier, pay_mode=self.mode, total_amount=Decimal('5000'))

    def _disburse(self, amount, submit=True):
        payment = SupplierPayment.objects.create(
            supplier=self.supplier, branch=self.branch, account=self.account,
            payment_date=date(2026, 8, 2), amount=Decimal(amount))
        doctype, docname = self.doc.payment_reference
        SupplierPaymentAllocation.objects.create(
            payment=payment, reference_doctype=doctype, reference_docname=docname,
            allocated_amount=Decimal(amount))
        if submit:
            payment.submit(self.user)
        return payment

    def test_the_payable_starts_at_the_document_total(self):
        self.assertEqual(self.doc.recalculate_payable(), Decimal('5000'))

    def test_a_submitted_disbursement_reduces_the_payable(self):
        self._disburse('2000')
        self.assertEqual(self.doc.recalculate_payable(), Decimal('3000'))

    def test_a_draft_disbursement_does_not(self):
        """It has not left the bank. Counting it would understate what is
        still owed to the agent."""
        self._disburse('2000', submit=False)
        self.assertEqual(self.doc.amount_disbursed, Decimal('0'))
        self.assertEqual(self.doc.recalculate_payable(), Decimal('5000'))

    def test_the_derived_value_is_persisted(self):
        self._disburse('1500')
        self.doc.recalculate_payable()
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.pending_amount, Decimal('3500'))

    def test_over_payment_clamps_at_zero(self):
        self._disburse('9000')
        self.assertEqual(self.doc.recalculate_payable(), Decimal('0'))

    def test_several_disbursements_accumulate(self):
        self._disburse('2000')
        self._disburse('1000')
        self.assertEqual(self.doc.recalculate_payable(), Decimal('2000'))

    def test_collection_and_payable_are_never_netted(self):
        """RTOPayment uses the payables mixin only. If it also carried the
        collection mixin the two directions could be added together, and a
        document that both received and paid money would show one meaningless
        figure instead of two real ones."""
        self.assertFalse(hasattr(self.doc, 'amount_received'))
        self.assertTrue(hasattr(self.doc, 'amount_disbursed'))


class AllocationAttachmentRulesTests(TestCase):
    def setUp(self):
        self.supplier = Supplier.objects.create(supplier_name='AR Supp')
        self.account = Account.objects.create(name='AR Bank')
        self.payment = SupplierPayment.objects.create(
            supplier=self.supplier, branch=Branch.objects.create(branch_name='AR B'),
            account=self.account, payment_date=date(2026, 8, 2), amount=Decimal('100'))

    def test_an_allocation_attached_to_nothing_is_rejected(self):
        alloc = SupplierPaymentAllocation(
            payment=self.payment, allocated_amount=Decimal('100'))
        with self.assertRaises(ValidationError):
            alloc.full_clean()

    def test_an_allocation_attached_to_both_is_rejected(self):
        from spares.models import PurchaseInvoice
        inv = PurchaseInvoice.objects.create(supplier=self.supplier, date=date(2026, 8, 1))
        alloc = SupplierPaymentAllocation(
            payment=self.payment, purchase_invoice=inv,
            reference_doctype='rto.RTOPayment', reference_docname='1',
            allocated_amount=Decimal('100'))
        with self.assertRaises(ValidationError):
            alloc.full_clean()

    def test_the_purchase_invoice_path_still_works(self):
        """Regression: making the FK nullable must not disturb the existing
        invoice-settlement path."""
        from spares.models import PurchaseInvoice
        inv = PurchaseInvoice.objects.create(supplier=self.supplier, date=date(2026, 8, 1))
        alloc = SupplierPaymentAllocation(
            payment=self.payment, purchase_invoice=inv, allocated_amount=Decimal('100'))
        alloc.full_clean()
        alloc.save()
        self.assertIn(str(inv), alloc.settles)
