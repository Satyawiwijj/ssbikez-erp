"""Fitting totals must show on the documents they belong to.

Reference: Vehicle Fittings' before_submit runs three methods --
`update_additional_fittings_amount_in_sales_order`, `material_issue`, and
`sales_delivery_fittings_update`. Django did the revenue posting and (since the
outwork/fittings stock work) the material issue, but pushed no totals back, so:

  * a sales order showed its vehicle price with no sign of the fittings quoted
    on it, and
  * a delivery note referenced a Vehicle Fittings document without carrying what
    it came to.

Recorded as a DEVIATION row (Vehicle Fittings :: before_submit).

Both figures are DERIVED rather than accumulated. A withdrawn fitting is disabled
rather than deleted, so a running total would keep counting work that was
cancelled -- the same reason `PaymentCollectionMixin` derives balances instead of
storing them.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import OrderFormSeries, Warehouse
from sales.models import (AdditionalVehicleFitting, VehicleDelivery,
                          VehicleFittings, VehicleFittingsItem,
                          VehicleSalesOrder)


class OrderCarriesItsQuotedFittingTotalTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(full_name='FT Cust', phone='9876529000')
        bike = BikeModel.objects.create(
            brand='FT', model_name='FT Model', ex_showroom_price=Decimal('70000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='FTCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=stock, total_amount=Decimal('70000'),
            delivery_date=date(2026, 9, 1))

    def _fitting(self, amount='1500', disabled=False, name='Crash Guard'):
        return AdditionalVehicleFitting.objects.create(
            sales_order=self.order, item_name=name, quantity=Decimal('1'),
            rate=Decimal(amount), total=Decimal(amount), disabled=disabled)

    def test_an_order_with_no_fittings_shows_zero(self):
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('0.00'))

    def test_adding_a_fitting_pushes_its_total_onto_the_order(self):
        self._fitting('1500')
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('1500.00'))

    def test_several_fittings_add_up(self):
        self._fitting('1500', name='Guard')
        self._fitting('800', name='Mats')
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('2300.00'))

    def test_a_withdrawn_fitting_stops_counting(self):
        """Withdrawn fittings are kept for history, not billed. A running total
        would go on charging for work that was cancelled."""
        fitting = self._fitting('1500')
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('1500.00'))
        fitting.disabled = True
        fitting.save()
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('0.00'))

    def test_deleting_a_fitting_updates_the_order_too(self):
        fitting = self._fitting('1500')
        fitting.delete()
        self.order.refresh_from_db()
        self.assertEqual(self.order.additional_fittings_amount, Decimal('0.00'))


class DeliveryCarriesItsFittingTotalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='ftdel', email='ftd@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='FTD Cust', phone='9876529111')
        bike = BikeModel.objects.create(
            brand='FTD', model_name='FTD Model', ex_showroom_price=Decimal('70000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='FTDCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('70000'),
            delivery_date=date(2026, 9, 1))
        branch = Branch.objects.create(branch_name='FTD Branch')
        self.fitting = VehicleFittings.objects.create(
            order_form=OrderFormSeries.objects.create(
                order_form_no='FTD-OF-1', branch=branch),
            date=date(2026, 9, 2), branch=branch,
            warehouse=Warehouse.objects.create(name='FTD WH'),
            vehicle_name=bike, customer=customer, total_amount=Decimal('2500'))
        # amount is derived in save() as quantity * rate, so setting `amount`
        # directly is overwritten -- the rate is what carries the money.
        VehicleFittingsItem.objects.create(
            fitting=self.fitting, item_code=bike, item_name='Guard',
            quantity=1, rate=Decimal('2500'))
        self.delivery = VehicleDelivery.objects.create(
            sales_order=self.order, delivery_date=date(2026, 9, 5),
            total_amount=Decimal('0'), is_fitting=True, fitting=self.fitting)

    def test_submitting_the_fitting_puts_its_total_on_the_delivery(self):
        self.assertEqual(self.delivery.fittings_amount, Decimal('0.00'))
        self.fitting.submit(self.user)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.fittings_amount, Decimal('2500.00'))

    def test_cancelling_the_fitting_takes_it_back_off(self):
        self.fitting.submit(self.user)
        self.fitting.cancel(self.user)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.fittings_amount, Decimal('0.00'))
