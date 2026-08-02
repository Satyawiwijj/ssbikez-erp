"""Behaviour parity Phase 3r (2026-08-02): make the balance gate mean something.

`Invoice.submit()` has refused to submit while `balance_payment != 0` since
Phase 0, and `service/test_balance_gates.py` proves it does. But
`balance_payment` was **hand-entered** -- it appears on the form, in the model
and in that gate, and nothing anywhere computed it. The gate was therefore only
as good as whoever typed the number, and passed by default on every invoice
where nobody typed one.

The reference derives it: `New Vehicle Sales Order.after_save` calls
`balance_count`, which sets `balance_payment` from the totals. Django now does
the same on `Invoice.save()`.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from customers.models import Customer


def _invoice(tag, final='90000', advance='0'):
    from billing.models import Invoice
    return Invoice.objects.create(
        customer=Customer.objects.create(full_name=f'G3R {tag}', phone=f'95500{tag}'),
        invoice_number=f'G3R-{tag}', subtotal=Decimal(final),
        final_amount=Decimal(final), advance_amount=Decimal(advance),
        invoice_date=date(2026, 8, 1),
    )


def _pay(invoice, amount, status='completed'):
    from billing.models import Payment
    from masters.models import ModeOfPayment
    return Payment.objects.create(
        invoice=invoice, amount=Decimal(amount), payment_method='cash',
        pay_mode=ModeOfPayment.objects.create(name=f'G3R Mode {invoice.pk}{amount}'),
        payment_status=status, payment_date=date(2026, 8, 1),
    )


class BalanceDerivationTests(TestCase):
    def test_a_fresh_invoice_owes_its_full_amount(self):
        inv = _invoice('1')
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('90000.00'))

    def test_an_advance_reduces_the_balance(self):
        inv = _invoice('2', advance='10000')
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('80000.00'))

    def test_a_completed_payment_reduces_the_balance(self):
        inv = _invoice('3')
        _pay(inv, '40000')
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('50000.00'))

    def test_a_pending_payment_does_not(self):
        """Money not yet received is not money received."""
        inv = _invoice('4')
        _pay(inv, '40000', status='pending')
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('90000.00'))

    def test_paying_in_full_clears_the_balance_and_unblocks_submit(self):
        from accounts.models import User
        inv = _invoice('5')
        _pay(inv, '90000')
        inv.refresh_from_db()
        self.assertEqual(inv.balance_payment, Decimal('0.00'))
        user = User.objects.create_user(username='g3r_u', email='g3r@example.com',
                                        password='Test-Pass-123!')
        inv.submit(user)          # the Phase 0 gate must now pass on real data
        inv.refresh_from_db()
        self.assertEqual(inv.docstatus, inv.DocStatus.SUBMITTED)

    def test_an_unpaid_invoice_is_blocked_by_the_derived_balance(self):
        """The point of the change: the gate now fires without anyone typing a
        balance in. Before this, an untouched balance_payment defaulted to 0
        and the gate waved every invoice through."""
        from accounts.models import User
        inv = _invoice('6')
        user = User.objects.create_user(username='g3r_v', email='g3rv@example.com',
                                        password='Test-Pass-123!')
        with self.assertRaises(ValueError) as ctx:
            inv.submit(user)
        self.assertIn('pending amount', str(ctx.exception).lower())
