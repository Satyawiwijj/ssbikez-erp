"""Removing an additional fitting disables it instead of deleting it.

Reference: `New Vehicle Sales Order.before_additional_vehicle_fittings_remove`
refuses the deletion outright and sets `disabled = 1`. A fitting quoted to a
customer and then withdrawn stays on the record.

Deleting the row destroyed that history: there was no way to see a fitting had
been offered and dropped, or to answer a customer asking why it is not on their
invoice. This was the last of the seven blocking behavioural deviations that was
small enough to close without a design decision.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from customers.models import BikeModel, VehicleStock
from sales.forms import AdditionalVehicleFittingFormSet
from sales.models import AdditionalVehicleFitting, VehicleSalesOrder
from sales.tests import _make_customer

PREFIX = 'additional_fittings'


class AdditionalFittingDisableTests(TestCase):
    def setUp(self):
        bike = BikeModel.objects.create(
            brand='AF', model_name='AF Model', ex_showroom_price=Decimal('60000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='AFCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=_make_customer('af'), vehicle=stock,
            total_amount=Decimal('60000'), delivery_date=date(2026, 9, 1))
        self.fitting = AdditionalVehicleFitting.objects.create(
            sales_order=self.order, item_name='Crash Guard',
            quantity=Decimal('1'), rate=Decimal('1200'))

    def _removal_payload(self):
        return {
            f'{PREFIX}-TOTAL_FORMS': '1', f'{PREFIX}-INITIAL_FORMS': '1',
            f'{PREFIX}-MIN_NUM_FORMS': '0', f'{PREFIX}-MAX_NUM_FORMS': '1000',
            f'{PREFIX}-0-id': str(self.fitting.pk),
            f'{PREFIX}-0-sales_order': str(self.order.pk),
            f'{PREFIX}-0-item_name': 'Crash Guard',
            f'{PREFIX}-0-quantity': '1', f'{PREFIX}-0-rate': '1200',
            f'{PREFIX}-0-DELETE': 'on',
        }

    def test_removing_a_fitting_disables_it_rather_than_deleting_it(self):
        formset = AdditionalVehicleFittingFormSet(
            self._removal_payload(), instance=self.order, prefix=PREFIX)
        self.assertTrue(formset.is_valid(), formset.errors)
        formset.save()

        self.assertEqual(AdditionalVehicleFitting.objects.count(), 1,
                         'the row was deleted -- the quote history is gone')
        self.fitting.refresh_from_db()
        self.assertTrue(self.fitting.disabled)

    def test_a_fitting_removed_twice_is_still_not_deleted(self):
        """Ticking the box again on an already-withdrawn row must not become a
        back door to destroying the history."""
        for _ in range(2):
            formset = AdditionalVehicleFittingFormSet(
                self._removal_payload(), instance=self.order, prefix=PREFIX)
            self.assertTrue(formset.is_valid(), formset.errors)
            formset.save()
        self.assertEqual(AdditionalVehicleFitting.objects.count(), 1)

    def test_a_normal_edit_still_saves(self):
        payload = self._removal_payload()
        payload.pop(f'{PREFIX}-0-DELETE')
        payload[f'{PREFIX}-0-rate'] = '1500'
        formset = AdditionalVehicleFittingFormSet(
            payload, instance=self.order, prefix=PREFIX)
        self.assertTrue(formset.is_valid(), formset.errors)
        formset.save()
        self.fitting.refresh_from_db()
        self.assertEqual(self.fitting.rate, Decimal('1500'))
        self.assertFalse(self.fitting.disabled)

    def test_a_withdrawn_fitting_is_still_visible_on_the_order(self):
        """The whole point: it stays on the record. If it vanished from the page
        the disabled flag would preserve nothing anyone can see."""
        self.fitting.disabled = True
        self.fitting.save()
        self.assertIn(self.fitting, list(self.order.additional_fittings.all()))
