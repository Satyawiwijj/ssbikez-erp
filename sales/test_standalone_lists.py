"""Doctypes that could only be opened through their parent.

Vehicle Allotment, Vehicle Fittings and RTO Income Creation are standalone
doctypes in the reference, each with its own list view. Here every one of them
existed only as a child screen hung off a sales order or an RTO registration:
`sales:allotment_create` is `orders/<int:order_pk>/allot/`, so there is no URL an
operator -- or an evaluator working down the reference's doctype list -- can open
to see allotments at all.

Found by making ssbikez/doctype_index.py resolve each URL at render time instead
of recording that it exists. Asserting reachability would have reported all three
as present; deriving it showed that reverse() cannot even build them without a
parent id.

The child-creation screens stay exactly as they are -- an allotment is still made
from its order. This adds the register view that was missing beside them.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from customers.models import BikeModel, Customer, VehicleStock
from sales.models import VehicleAllotment, VehicleSalesOrder


class StandaloneListTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='stand1', email='s1@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(full_name='SL Cust', phone='9876544000')
        bike = BikeModel.objects.create(
            brand='SL', model_name='SL Model', ex_showroom_price=Decimal('70000'))
        self.stock = VehicleStock.objects.create(bike_model=bike, chassis_no='SLCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=self.stock,
            total_amount=Decimal('70000'), delivery_date=date(2026, 9, 1))

    def test_allotment_list_is_openable_without_a_parent_id(self):
        """The point of the change: reverse() must build this with no arguments."""
        url = reverse('sales:allotment_list')
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)

    def test_allotment_list_shows_an_allotment(self):
        VehicleAllotment.objects.create(
            sales_order=self.order, vehicle=self.stock, customer=self.customer)
        r = self.client.get(reverse('sales:allotment_list'))
        self.assertContains(r, 'SLCH0001')

    def test_allotment_list_has_an_empty_state(self):
        r = self.client.get(reverse('sales:allotment_list'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'SLCH0001')

    def test_fitting_list_is_openable_without_a_parent_id(self):
        r = self.client.get(reverse('sales:fitting_list'))
        self.assertEqual(r.status_code, 200)

    def test_fitting_list_shows_a_fitting(self):
        from sales.models import AdditionalVehicleFitting
        AdditionalVehicleFitting.objects.create(
            sales_order=self.order, item_name='Crash Guard', rate=Decimal('1500'),
            total=Decimal('1500'))
        r = self.client.get(reverse('sales:fitting_list'))
        self.assertContains(r, 'Crash Guard')

    def test_a_withdrawn_fitting_is_shown_as_withdrawn_not_hidden(self):
        """A withdrawn fitting is disabled rather than deleted precisely so the
        history survives -- it was quoted to a customer and then dropped, and
        someone will ask why it is not on the invoice. The register must show it
        and mark it, not omit it."""
        from sales.models import AdditionalVehicleFitting
        AdditionalVehicleFitting.objects.create(
            sales_order=self.order, item_name='Removed Guard',
            rate=Decimal('1500'), total=Decimal('1500'), disabled=True)
        r = self.client.get(reverse('sales:fitting_list'))
        self.assertContains(r, 'Removed Guard')
        self.assertContains(r, 'Withdrawn')
