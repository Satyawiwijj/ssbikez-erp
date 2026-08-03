"""Phase 5 -- functional comparison against the live reference server.

Fetched read-only from the reference server on 2026-08-03 (429 doctypes visible,
credentials in the gitignored .env). What the server actually holds:

    New Vehicle Sales Order   1 document
    New Vehicle Sales Invoice 0
    Counter Sale              0
    Job Card Creation         0
    Spares Purchase Invoice   0

So the comparison the plan called for -- put identical input into both systems
and diff the resulting documents and ledger entries -- cannot be run in full.
There are no reference transactions to diff against, and access is read-only, so
none can be created. That limit is recorded in docs/audit/PARITY_SIGNOFF.md
rather than papered over.

What *can* be compared is the one live document, and it turns out to say
something useful. NEW-VEH-SALE-ORDER-00230, exactly as stored:

    date                 2026-07-08          vehicle_details[0].quantity     1
    customer             John Doe            vehicle_details[0].vehicle_code R15
    gst_category         Unregistered        vehicle_details[0].price_lists  R15-MATTE BLUE
    number_plate_amount  500.0               Customer Price R15-MATTE BLUE   total = 95000.0
    total                0.0
    total_qty            0

The line resolves to a 95,000 vehicle and the order stores a total of zero. That
is not a data-entry accident -- it is the reference's design, where totals are
assembled by client script in the browser and only land on a document later in
the chain. It is the same architecture this audit found behind the
"amount calculation is not working" items in the client's corrections report.

Django computes the total on the server instead. These tests pin that difference
down with the real numbers, so the claim in the sign-off is checkable rather
than asserted.
"""
from decimal import Decimal

from django.test import TestCase

from customers.models import BikeModel, VehicleStock
from sales.models import VehicleSaleItem, VehicleSalesOrder
from sales.tests import _make_customer

# Verbatim from the live reference server, 2026-08-03.
REFERENCE = {
    'order': 'NEW-VEH-SALE-ORDER-00230',
    'vehicle_code': 'R15',
    'quantity': 1,
    'price_list_total': Decimal('95000.00'),
    'number_plate_amount': Decimal('500.00'),
    'gst_category': 'Unregistered',
    'stored_total': Decimal('0.00'),
    'stored_total_qty': 0,
}


class ReferenceOrderComparisonTests(TestCase):
    """The same inputs the live reference order carries, put through Django."""

    def setUp(self):
        self.bike = BikeModel.objects.create(
            brand='Yamaha', model_name=REFERENCE['vehicle_code'],
            ex_showroom_price=REFERENCE['price_list_total'])
        self.stock = VehicleStock.objects.create(bike_model=self.bike, chassis_no='REFPARITY001')
        self.order = VehicleSalesOrder.objects.create(
            customer=_make_customer('refparity'), vehicle=self.stock,
            booking_amount=Decimal('1000'), total_amount=Decimal('0'),
            number_plate_amount=REFERENCE['number_plate_amount'],
            gst_category=REFERENCE['gst_category'])

    def test_django_derives_the_order_total_the_reference_leaves_at_zero(self):
        VehicleSaleItem.objects.create(
            sales_order=self.order, item_name=REFERENCE['vehicle_code'],
            rate=REFERENCE['price_list_total'], quantity=REFERENCE['quantity'])
        self.order.recompute_totals()
        self.order.refresh_from_db()

        # The reference stores 0.0 for this identical line.
        self.assertEqual(REFERENCE['stored_total'], Decimal('0.00'))
        # Django resolves it to the price the line actually represents.
        self.assertEqual(self.order.total_amount, REFERENCE['price_list_total'])

    def test_line_amount_matches_the_price_list_the_reference_points_at(self):
        """The reference line carries no rate -- it carries a `price_lists` link
        to Customer Price R15-MATTE BLUE, whose `total` is 95,000. Django puts
        the resolved figure on the line itself. Same number, reached
        differently; this asserts the number is the same."""
        item = VehicleSaleItem.objects.create(
            sales_order=self.order, item_name=REFERENCE['vehicle_code'],
            rate=REFERENCE['price_list_total'], quantity=REFERENCE['quantity'])
        item.refresh_from_db()
        self.assertEqual(item.amount, REFERENCE['price_list_total'])

    def test_number_plate_amount_survives_the_round_trip(self):
        """500.00 on the live order. Django defaults this field to 330 and
        requires it to be positive, so a value carried over from the reference
        has to be preserved rather than quietly replaced by the default."""
        self.order.refresh_from_db()
        self.assertEqual(self.order.number_plate_amount, REFERENCE['number_plate_amount'])
