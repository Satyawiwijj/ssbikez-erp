"""An accepted supplier quote must become a purchase order.

Reference: Supplier Quote.before_submit calls `quote_to_purchase_order`. Both
models existed in Django and nothing converted one into the other --
`PurchaseOrder.objects.create` appeared in no non-test code, and
`PurchaseOrder.supplier_quote` was a foreign key nothing ever populated. The
buyer re-keyed every accepted quote by hand, which is both the slow way and the
way rates drift between what was quoted and what was ordered.

Recorded as a DEVIATION row (Supplier Quote :: before_submit) and in
DEVIATIONS.md as "Supplier Quote does not become a Purchase Order".
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from masters.models import Supplier, Warehouse
from spares.models import (PurchaseOrder, SparesItem, SupplierQuote,
                           SupplierQuoteItem)


class QuoteToPurchaseOrderTests(TestCase):
    def setUp(self):
        self.supplier = Supplier.objects.create(supplier_name='QO Supplier')
        self.warehouse = Warehouse.objects.create(name='QO Store')
        self.item = SparesItem.objects.create(item_name='QO Filter')
        self.quote = SupplierQuote.objects.create(
            supplier=self.supplier, date=date(2026, 8, 1),
            required_date=date(2026, 8, 20), warehouse=self.warehouse)
        SupplierQuoteItem.objects.create(
            quote=self.quote, item=self.item, quantity=Decimal('10'),
            rate=Decimal('250'))

    def test_converting_creates_a_purchase_order_for_the_same_supplier(self):
        order = self.quote.convert_to_purchase_order()
        self.assertEqual(order.supplier, self.supplier)
        self.assertEqual(order.supplier_quote, self.quote)
        self.assertTrue(order.po_no)

    def test_the_lines_carry_the_quoted_quantities_and_rates(self):
        """The whole point of converting rather than re-keying: what was quoted
        is what gets ordered."""
        order = self.quote.convert_to_purchase_order()
        line = order.items.get()
        self.assertEqual(line.item, self.item)
        self.assertEqual(line.quantity, Decimal('10.000'))
        self.assertEqual(line.rate, Decimal('250.00'))
        self.assertEqual(line.warehouse, self.warehouse)

    def test_the_quote_is_marked_ordered(self):
        self.quote.convert_to_purchase_order()
        self.quote.refresh_from_db()
        self.assertEqual(self.quote.status, 'ordered')

    def test_converting_twice_returns_the_same_order_rather_than_duplicating(self):
        """Ordering the same parts twice off one quote is a real and expensive
        mistake, so a second conversion hands back what already exists."""
        first = self.quote.convert_to_purchase_order()
        second = self.quote.convert_to_purchase_order()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(PurchaseOrder.objects.count(), 1)

    def test_an_empty_quote_is_refused(self):
        empty = SupplierQuote.objects.create(
            supplier=self.supplier, date=date(2026, 8, 1), warehouse=self.warehouse)
        with self.assertRaises(ValueError) as ctx:
            empty.convert_to_purchase_order()
        self.assertIn('no lines', str(ctx.exception).lower())

    def test_a_quote_with_no_warehouse_is_refused_with_a_clear_reason(self):
        """Purchase order lines require a warehouse. Refusing with the reason
        beats creating an order the operator then cannot save."""
        no_wh = SupplierQuote.objects.create(
            supplier=self.supplier, date=date(2026, 8, 1), warehouse=None)
        SupplierQuoteItem.objects.create(
            quote=no_wh, item=self.item, quantity=Decimal('1'), rate=Decimal('10'))
        with self.assertRaises(ValueError) as ctx:
            no_wh.convert_to_purchase_order()
        self.assertIn('warehouse', str(ctx.exception).lower())

    def test_a_cancelled_quote_cannot_be_ordered(self):
        self.quote.status = 'cancelled'
        self.quote.save(update_fields=['status'])
        with self.assertRaises(ValueError):
            self.quote.convert_to_purchase_order()
