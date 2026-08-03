"""Line-level pricing on two child tables the audit found priced nowhere.

Both were built earlier in this audit recording *what* and *how many* but never
*what it costs*:

  sales.FittingOutWorkItem   -- fitting work sent to an external supplier. The
                                line carried item_code/item_name/qty only, and
                                the parent carried no total, so nothing in the
                                system said what the supplier was owed.
  rto.NumberReceiptEntryItem -- a number-plate receipt line. It carried a flat
                                `amount` with no rate and no tax split, though
                                plates are GST-taxable and the reference records
                                rate/cgst/sgst per line.

Reference fields (PARITY_MATRIX.csv, both marked mandatory):
  Fitting Items              -> rate, amount, uom
  Number Receipt Entry Party -> rate, cgst, sgst, number_plate

Tax follows the same shape as spares/models.py:474-484 -- percentages on the
line, amounts derived from them, so an operator can see why a total is what it
is.
"""
from decimal import Decimal

from accounts.models import User
from django.test import TestCase

from customers.models import BikeModel, VehicleStock
from masters.models import Supplier
from sales.models import VehicleAllotment, VehicleSalesOrder
from sales.tests import _make_customer


class FittingOutWorkItemPricingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fowprice', email='fowprice@example.com', password='Test-Pass-123!')
        self.bike_model = BikeModel.objects.create(
            brand='FOWP Brand', model_name='FOWP Model', ex_showroom_price=Decimal('80000'))
        self.vehicle = VehicleStock.objects.create(bike_model=self.bike_model, chassis_no='FOWPCH001')
        self.order = VehicleSalesOrder.objects.create(
            customer=_make_customer('fowp'), booking_amount=Decimal('1000'),
            total_amount=Decimal('80000'), vehicle=self.vehicle)
        self.allotment = VehicleAllotment.objects.create(sales_order=self.order, vehicle=self.vehicle)
        self.supplier = Supplier.objects.create(supplier_name='FOWP Vendor')

    def _work(self):
        from sales.models import FittingOutWork
        return FittingOutWork.objects.create(
            posting_date='2026-01-10', sales_order=self.order, outwork_to=self.supplier,
            vehicle=self.bike_model, vehicle_allotment=self.allotment, expected_in='2026-01-15')

    def test_amount_is_qty_times_rate(self):
        from sales.models import FittingOutWorkItem
        item = FittingOutWorkItem.objects.create(
            fitting_out_work=self._work(), item_code=self.bike_model, item_name='Alloy Wheel',
            qty=Decimal('2'), rate=Decimal('1250.50'), uom='Nos')
        item.refresh_from_db()
        self.assertEqual(item.amount, Decimal('2501.00'))
        self.assertEqual(item.uom, 'Nos')

    def test_parent_total_sums_its_lines(self):
        from sales.models import FittingOutWorkItem
        work = self._work()
        FittingOutWorkItem.objects.create(
            fitting_out_work=work, item_code=self.bike_model, item_name='Alloy Wheel',
            qty=Decimal('2'), rate=Decimal('1000'))
        FittingOutWorkItem.objects.create(
            fitting_out_work=work, item_code=self.bike_model, item_name='Crash Guard',
            qty=Decimal('1'), rate=Decimal('750'))
        self.assertEqual(work.total_amount, Decimal('2750.00'))

    def test_unpriced_line_still_allowed(self):
        """Pre-existing rows carry no rate. They must keep saving, at zero --
        the field is additive, not a new gate."""
        from sales.models import FittingOutWorkItem
        item = FittingOutWorkItem.objects.create(
            fitting_out_work=self._work(), item_code=self.bike_model,
            item_name='Free Fitment', qty=Decimal('1'))
        item.refresh_from_db()
        self.assertEqual(item.amount, Decimal('0.00'))


class NumberReceiptEntryItemPricingTests(TestCase):
    def _fixture(self):
        from masters.models import Account, ModeOfPayment
        from datetime import date
        from rto.models import (NumberOrderEntryCreation, NumberReceiptEntryCreation,
                                RegistrationArea)
        bike = BikeModel.objects.create(
            brand='NRP Brand', model_name='NRP Model', ex_showroom_price=Decimal('90000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='NRPCH0001')
        order = VehicleSalesOrder.objects.create(
            customer=_make_customer('nrp'), booking_amount=Decimal('1000'),
            total_amount=Decimal('90000'), vehicle=stock)
        agent = Supplier.objects.create(supplier_name='NRP Agent')
        oe = NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent)
        rec = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'),
            pay_mode=ModeOfPayment.objects.create(name='NRP Cash'),
            registration_area=RegistrationArea.objects.create(name='NRP Area'),
            invoice_no='NRP-01')
        return order, rec

    def test_rate_drives_amount_and_tax_split(self):
        from rto.models import NumberReceiptEntryItem
        order, rec = self._fixture()
        item = NumberReceiptEntryItem.objects.create(
            receipt_entry=rec, sales_order=order, party_name='Ravi',
            number_plate='TN 01 AB 1234', rate=Decimal('1000'),
            cgst=Decimal('9'), sgst=Decimal('9'))
        item.refresh_from_db()
        self.assertEqual(item.cgst_amount, Decimal('90.00'))
        self.assertEqual(item.sgst_amount, Decimal('90.00'))
        # `amount` is net and `total` carries the tax -- the same split
        # static/js/erp-calc.js puts on screen, so the live figure and the
        # saved figure agree.
        self.assertEqual(item.amount, Decimal('1000.00'))
        self.assertEqual(item.total, Decimal('1180.00'))
        self.assertEqual(item.number_plate, 'TN 01 AB 1234')

    def test_flat_amount_without_rate_is_left_alone(self):
        """service/test_tier9b_batch.py already creates these rows with a bare
        `amount` and no rate. Deriving over the top of that would silently zero
        existing receipts, so the derivation only runs when a rate is given."""
        from rto.models import NumberReceiptEntryItem
        order, rec = self._fixture()
        item = NumberReceiptEntryItem.objects.create(
            receipt_entry=rec, sales_order=order, party_name='Ravi', amount=Decimal('500'))
        item.refresh_from_db()
        self.assertEqual(item.amount, Decimal('500.00'))
        self.assertEqual(item.total, Decimal('500.00'))
