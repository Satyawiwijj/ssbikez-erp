"""Behaviour parity Phase 3o (2026-08-02): the fuel-supplier payment posting.

Of the 66 remaining lifecycle rules, one creates an accounting document that
Django did not: `Fuel Supplier Payment.before_submit` calls `fuel_payment_entry`
to settle a batch of fuel vouchers with the bunk.

Django recorded the payment and posted nothing, so fuel purchases accumulated
as a payable that was never discharged -- the same shape as the supplier-invoice
gap Phase 2d closed, one step further down the chain.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from billing.models import JournalEntry
from masters.models import Account, Supplier


def _user(s):
    return User.objects.create_user(username=f'g3o_{s}', email=f'g3o{s}@example.com',
                                    password='Test-Pass-123!')


def _entry(obj):
    return JournalEntry.objects.filter(reference_doctype='accounts.FuelSupplierPayment',
                                       reference_docname=str(obj.pk)).first()


class FuelSupplierPaymentTests(TestCase):
    def _payment(self, tag, total='5000', payment_type='cash'):
        from accounts.models import FuelSupplierPayment
        return FuelSupplierPayment.objects.create(
            supplier=Supplier.objects.create(supplier_name=f'G3O Bunk {tag}'),
            payment_date=date(2026, 8, 1), payment_type=payment_type,
            from_account=Account.objects.create(name=f'G3O Acct {tag}'),
            total_amount=Decimal(total),
        )

    def test_submitting_discharges_the_payable(self):
        p = self._payment('1')
        p.submit(_user('fsp1'))
        entry = _entry(p)
        self.assertIsNotNone(entry, 'a fuel supplier payment must reach the ledger')
        self.assertEqual(entry.lines.get(account__name='Accounts Payable').debit,
                         Decimal('5000.00'))
        self.assertEqual(entry.lines.get(account__name='Cash').credit, Decimal('5000.00'))

    def test_a_bank_payment_credits_bank(self):
        p = self._payment('2', '3000', payment_type='bank')
        p.submit(_user('fsp2'))
        self.assertEqual(_entry(p).lines.get(account__name='Bank').credit,
                         Decimal('3000.00'))

    def test_posting_is_idempotent(self):
        p = self._payment('3')
        p.submit(_user('fsp3'))
        p.post_journal_entry()
        self.assertEqual(JournalEntry.objects.filter(
            reference_doctype='accounts.FuelSupplierPayment',
            reference_docname=str(p.pk)).count(), 1)

    def test_a_zero_payment_posts_nothing(self):
        p = self._payment('4', '0')
        p.submit(_user('fsp4'))
        self.assertIsNone(_entry(p))
