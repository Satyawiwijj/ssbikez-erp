"""
Behaviour-parity pass 2 (2026-08-01): the reference's "don't submit with money
outstanding" gates, plus Counter Sale's zero-quantity gate.

These four all sat at ENFORCEMENT-FOUND in the first behaviour pass -- meaning
enforcement code existed somewhere near the model. Reading the actual reference
conditions showed none of them implements THIS rule. That is exactly why
"enforcement found" was recorded as a signal, not a verdict.

Reference conditions (see docs/audit/BEHAVIOUR_MATRIX.csv):
    Counter Sale.before_save          total_qty <= 0            -> block
    Used Vehicle Delivery.before_submit  balance_amount != 0    -> block unless allow_permission
    Used Vehicle Invoice.before_submit   balance_amount != 0    -> block unless allow_permission
    New Vehicle Sales Invoice.before_submit balance_payment != 0 -> block unless allow_permission

`allow_permission` is the reference's manager override. An earlier round of this
audit mis-classified it as "a UI toggle, not stored business state" -- it is in
fact load-bearing, and that judgment is corrected here.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customers.models import Customer
from sales.models import VehicleSalesOrder


def _order(sfx):
    c = Customer.objects.create(full_name=f'BG {sfx}', phone=f'977000{sfx}')
    return VehicleSalesOrder.objects.create(
        customer=c, booking_amount=Decimal('1000'), total_amount=Decimal('70000'),
    )


def _user(sfx):
    return User.objects.create_user(
        username=f'bg_{sfx}', email=f'bg{sfx}@example.com', password='Test-Pass-123!',
    )


class CounterSaleQuantityGateTests(TestCase):
    """Reference: `if(parseInt(frm.doc.total_qty) <= 0) frappe.validated = false`."""

    def _sale(self, qty):
        from masters.models import Warehouse
        from spares.models import CounterSale
        return CounterSale.objects.create(
            godown=Warehouse.objects.create(name=f'BG WH {qty}'),
            date=date(2026, 8, 1), total_qty=Decimal(qty),
        )

    def test_zero_quantity_sale_cannot_be_submitted(self):
        sale = self._sale('0')
        with self.assertRaises(ValueError) as ctx:
            sale.submit(_user('cs1'))
        self.assertIn('quantity', str(ctx.exception).lower())

    def test_negative_quantity_sale_cannot_be_submitted(self):
        sale = self._sale('-1')
        with self.assertRaises(ValueError):
            sale.submit(_user('cs2'))

    def test_positive_quantity_sale_submits(self):
        sale = self._sale('2')
        sale.submit(_user('cs3'))
        sale.refresh_from_db()
        self.assertEqual(sale.status, 'submitted')


class NewVehicleInvoiceBalanceGateTests(TestCase):
    """Reference: block submit while balance_payment != 0, unless allow_permission."""

    def _invoice(self, sfx, paid='0'):
        """Build the invoice by paying it, not by typing a balance.

        Phase 3r made `balance_payment` derived (Invoice.recalculate_balance),
        so setting it directly no longer means anything -- it is recomputed on
        save. These fixtures now create the real condition: an invoice for 1000
        with `paid` actually received against it.
        """
        from billing.models import Invoice, Payment
        from masters.models import ModeOfPayment
        inv = Invoice.objects.create(
            sales_order=_order(sfx), invoice_number=f'BG-INV-{sfx}',
            subtotal=Decimal('1000'), final_amount=Decimal('1000'),
            invoice_date=date(2026, 8, 1),
        )
        if Decimal(paid):
            Payment.objects.create(
                invoice=inv, amount=Decimal(paid), payment_method='cash',
                pay_mode=ModeOfPayment.objects.create(name=f'BG Mode {sfx}'),
                payment_status=Payment.PaymentStatus.COMPLETED,
                payment_date=date(2026, 8, 1),
            )
            inv.refresh_from_db()
        return inv

    def test_outstanding_balance_blocks_submit(self):
        inv = self._invoice('10', paid='500')          # 500 of 1000 received
        with self.assertRaises(ValueError) as ctx:
            inv.submit(_user('inv1'))
        self.assertIn('pending', str(ctx.exception).lower())

    def test_negative_balance_also_blocks(self):
        # The reference blocks on balance_payment < 0 too -- an over-payment is
        # just as much an unreconciled invoice as an under-payment. Now built
        # by actually over-paying rather than by typing a negative balance.
        inv = self._invoice('11', paid='1250')         # 1250 against 1000
        with self.assertRaises(ValueError):
            inv.submit(_user('inv2'))

    def test_allow_permission_overrides_the_gate(self):
        inv = self._invoice('12', paid='500')
        inv.allow_permission = True
        inv.save()
        inv.submit(_user('inv3'))
        inv.refresh_from_db()
        self.assertEqual(inv.docstatus, inv.DocStatus.SUBMITTED)

    def test_zero_balance_submits_normally(self):
        inv = self._invoice('13', paid='1000')
        inv.submit(_user('inv4'))
        inv.refresh_from_db()
        self.assertEqual(inv.docstatus, inv.DocStatus.SUBMITTED)


class UsedVehicleBalanceGateTests(TestCase):
    """Same rule on the used-vehicle Delivery and Invoice."""

    def _sale(self, sfx):
        from service.test_tier9b_batch import _register_no
        from used_vehicles.models import UsedVehicleSale
        return UsedVehicleSale.objects.create(
            vehicle_number=_register_no(f'6{sfx}'),
            customer=Customer.objects.create(full_name=f'BGU {sfx}', phone=f'978000{sfx}'),
            sale_amount=Decimal('50000'), delivery_date=date(2026, 8, 1),
        )

    def test_delivery_blocked_while_balance_outstanding(self):
        from used_vehicles.models import UsedVehicleDelivery
        d = UsedVehicleDelivery.objects.create(
            sale=self._sale('1'), delivery_date=date(2026, 8, 1),
            balance_amount=Decimal('1000'),
        )
        with self.assertRaises(ValueError) as ctx:
            d.submit(_user('uvd1'))
        self.assertIn('balance', str(ctx.exception).lower())

    def test_delivery_allow_permission_overrides(self):
        from used_vehicles.models import UsedVehicleDelivery
        d = UsedVehicleDelivery.objects.create(
            sale=self._sale('2'), delivery_date=date(2026, 8, 1),
            balance_amount=Decimal('1000'), allow_permission=True,
        )
        d.submit(_user('uvd2'))
        d.refresh_from_db()
        self.assertEqual(d.docstatus, d.DocStatus.SUBMITTED)

    def test_invoice_blocked_while_balance_outstanding(self):
        from used_vehicles.models import UsedVehicleInvoice
        inv = UsedVehicleInvoice.objects.create(
            sale=self._sale('3'), subtotal=Decimal('50000'),
            final_amount=Decimal('50000'), invoice_date=date(2026, 8, 1),
            balance_amount=Decimal('2000'),
        )
        with self.assertRaises(ValueError) as ctx:
            inv.submit(_user('uvi1'))
        self.assertIn('balance', str(ctx.exception).lower())

    def test_invoice_zero_balance_submits(self):
        from used_vehicles.models import UsedVehicleInvoice
        inv = UsedVehicleInvoice.objects.create(
            sale=self._sale('4'), subtotal=Decimal('50000'),
            final_amount=Decimal('50000'), invoice_date=date(2026, 8, 1),
            balance_amount=Decimal('0'),
        )
        inv.submit(_user('uvi2'))
        inv.refresh_from_db()
        self.assertEqual(inv.docstatus, inv.DocStatus.SUBMITTED)
