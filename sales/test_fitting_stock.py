"""Fitting lines move stock -- closing the last open item in DEVIATIONS.md.

The gap, as recorded: Phase 2c gave Vehicle Fittings its revenue posting, so a
fitting is billed on submit, but nothing decremented stock for it and nothing
checked stock before committing it. The mirror of the Counter Sale defect this
audit opened with, pointing the other way -- revenue moved, stock did not.

The cause was that no fitting line identified a stock item.
`VehicleFittingsItem.item_code` is a FK to `customers.BikeModel` -- a vehicle
model, not a part -- and the two sales-order fitting tables carry free text. So
there was no `spares.SparesItem` to look up and no `StockLedger` row to read.

Fixed additively: an `item` FK to `spares.SparesItem` sits alongside the
existing columns rather than replacing them. Existing rows keep working with
`item` NULL and simply do not move stock, which is what they do today; nothing
is retroactively broken and no free-text row has to be guessed at during a
migration. Stock moves for the lines that identify a real part.

Movement follows `spares.on_counter_sale_status_changed` exactly: decrement on
submit, give it back on cancel, guarded by `stock_posted`/`stock_reversed` so
repeated saves cannot double-post.

The reference's three `Vehicle Fittings.before_save` rules are stock-availability
gates against a `balance_count` per row. With a real item FK that count is
`StockLedger`, so the gates are written against live stock instead of a
hand-typed number that would have meant nothing.
"""
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer
from masters.models import OrderFormSeries, Warehouse
from sales.models import VehicleFittings, VehicleFittingsItem
from spares.models import SparesCategory, SparesItem, StockLedger


def _customer(suffix):
    return Customer.objects.create(full_name=f'Fit Cust {suffix}', phone='9876500000')


class VehicleFittingsStockTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fitstock', email='fitstock@example.com', password='Test-Pass-123!')
        self.warehouse = Warehouse.objects.create(name='Fit Godown')
        self.branch = Branch.objects.create(branch_name='Fit Branch')
        self.order_form = OrderFormSeries.objects.create(
            order_form_no='FITSTOCK-1', branch=self.branch)
        self.bike = BikeModel.objects.create(
            brand='Fit Brand', model_name='Fit Model', ex_showroom_price=Decimal('75000'))
        self.category = SparesCategory.objects.create(name='Fit Category')
        self.part = SparesItem.objects.create(
            item_name='Crash Guard', category=self.category, uom='Nos',
            standard_selling_rate=Decimal('1200'))
        StockLedger.objects.create(
            item=self.part, warehouse=self.warehouse, quantity=Decimal('10'))

    def _doc(self):
        return VehicleFittings.objects.create(
            order_form=self.order_form,
            date='2026-08-03', branch=self.branch, warehouse=self.warehouse,
            vehicle_name=self.bike, customer=_customer('a'),
            total_qty=2, total_amount=Decimal('2400'))

    def _on_hand(self):
        return StockLedger.objects.get(item=self.part, warehouse=self.warehouse).quantity

    def test_submit_decrements_stock(self):
        doc = self._doc()
        VehicleFittingsItem.objects.create(
            fitting=doc, item_code=self.bike, item=self.part, item_name='Crash Guard',
            quantity=2, rate=Decimal('1200'))
        doc.submit(self.user)
        self.assertEqual(self._on_hand(), Decimal('8.000'))

    def test_cancel_gives_the_stock_back(self):
        doc = self._doc()
        VehicleFittingsItem.objects.create(
            fitting=doc, item_code=self.bike, item=self.part, item_name='Crash Guard',
            quantity=2, rate=Decimal('1200'))
        doc.submit(self.user)
        doc.cancel(self.user)
        self.assertEqual(self._on_hand(), Decimal('10.000'))

    def test_stock_is_not_posted_twice(self):
        """The document is saved several times across its lifecycle. Without the
        stock_posted guard each save would decrement again."""
        doc = self._doc()
        VehicleFittingsItem.objects.create(
            fitting=doc, item_code=self.bike, item=self.part, item_name='Crash Guard',
            quantity=2, rate=Decimal('1200'))
        doc.submit(self.user)
        doc.save()
        doc.save()
        self.assertEqual(self._on_hand(), Decimal('8.000'))

    def test_submit_is_refused_when_stock_is_short(self):
        """The reference's before_save rule: a row cannot exceed its
        balance_count. Here balance_count is the real StockLedger figure."""
        doc = self._doc()
        VehicleFittingsItem.objects.create(
            fitting=doc, item_code=self.bike, item=self.part, item_name='Crash Guard',
            quantity=25, rate=Decimal('1200'))
        with self.assertRaises(ValueError) as ctx:
            doc.submit(self.user)
        self.assertIn('Crash Guard', str(ctx.exception))
        self.assertEqual(self._on_hand(), Decimal('10.000'))
        doc.refresh_from_db()
        self.assertEqual(doc.docstatus, VehicleFittings.DocStatus.DRAFT)

    def test_two_rows_of_the_same_item_are_checked_together(self):
        """The reference's third rule -- the two fitting tables combined cannot
        exceed balance_count for the same item code. Two rows of 6 are each
        under the 10 on hand but 12 together, so the submit must fail."""
        doc = self._doc()
        for _ in range(2):
            VehicleFittingsItem.objects.create(
                fitting=doc, item_code=self.bike, item=self.part, item_name='Crash Guard',
                quantity=6, rate=Decimal('1200'))
        with self.assertRaises(ValueError):
            doc.submit(self.user)
        self.assertEqual(self._on_hand(), Decimal('10.000'))

    def test_line_without_a_stock_item_neither_gates_nor_moves(self):
        """Rows predating the `item` FK carry NULL. They must keep submitting
        exactly as they do today -- the field is additive, not a new gate on
        existing data."""
        doc = self._doc()
        VehicleFittingsItem.objects.create(
            fitting=doc, item_code=self.bike, item_name='Legacy free-text row',
            quantity=99, rate=Decimal('10'))
        doc.submit(self.user)
        doc.refresh_from_db()
        self.assertEqual(doc.docstatus, VehicleFittings.DocStatus.SUBMITTED)
        self.assertEqual(self._on_hand(), Decimal('10.000'))
