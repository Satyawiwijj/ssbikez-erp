"""RTO Income Creation had no register.

`rto:rto_income_create` is `<int:rto_pk>/income/` -- a child screen on an RTO
registration. There was no URL showing income across registrations, and none
reverse() could build without a parent id, so the doctype was unopenable from
the reference's own doctype list.

Found by making ssbikez/doctype_index.py resolve each URL rather than record
that it exists.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from customers.models import BikeModel, Customer, VehicleStock
from rto.models import RTOIncome, RTORegistration
from sales.models import VehicleSalesOrder


class RTOIncomeRegisterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='rtoinc', email='r1@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        customer = Customer.objects.create(full_name='RI Cust', phone='9876544111')
        bike = BikeModel.objects.create(
            brand='RI', model_name='RI Model', ex_showroom_price=Decimal('70000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='RICH0001')
        order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('70000'),
            delivery_date=date(2026, 9, 1))
        self.registration = RTORegistration.objects.create(sales_order=order)

    def _income(self, income_type='Road Tax', amount='2500', on=date(2026, 8, 1)):
        return RTOIncome.objects.create(
            rto_registration=self.registration, income_type=income_type,
            amount=Decimal(amount), date=on)

    def test_the_register_opens_without_a_parent_id(self):
        r = self.client.get(reverse('rto:rto_income_list'))
        self.assertEqual(r.status_code, 200)

    def test_it_lists_income(self):
        self._income()
        r = self.client.get(reverse('rto:rto_income_list'))
        self.assertContains(r, 'Road Tax')

    def test_it_totals_what_it_lists(self):
        """A register whose total ignores its own filter tells the reader a
        number that belongs to a different set of rows."""
        self._income(amount='2500')
        self._income(income_type='Smart Card', amount='500')
        r = self.client.get(reverse('rto:rto_income_list'), {'q': 'Smart'})
        self.assertContains(r, 'Smart Card')
        self.assertNotContains(r, 'Road Tax')
        self.assertEqual(r.context['total_amount'], Decimal('500'))

    def test_empty_state(self):
        r = self.client.get(reverse('rto:rto_income_list'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['total_amount'], 0)
