"""Corrections report N5: Order -> Invoice must carry the amounts across.

Creating an invoice from an order used to pass only the order id. Every line
had to be retyped, and nothing on the page said what had already been billed --
so an order could be invoiced twice with no warning.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from customers.models import Customer


class OrderToInvoiceTests(TestCase):
    def setUp(self):
        from sales.models import VehicleSaleItem, VehicleSalesOrder
        self.user = User.objects.create_superuser(
            username='o2i', email='o2i@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        cust = Customer.objects.create(full_name='O2I Customer', phone='9876540001')
        self.order = VehicleSalesOrder.objects.create(
            customer=cust, booking_amount=Decimal('5000'),
            total_amount=Decimal('90000'), delivery_date=date(2026, 9, 1))
        VehicleSaleItem.objects.create(sales_order=self.order, item_name='Vehicle',
                                       quantity=1, rate=Decimal('85000'))
        VehicleSaleItem.objects.create(sales_order=self.order, item_name='Helmet',
                                       quantity=1, rate=Decimal('5000'))

    def _get(self):
        return self.client.get(reverse('billing:invoice_create'), {'order': self.order.pk})

    def test_lines_are_prefilled_from_the_order(self):
        body = self._get().content.decode()
        self.assertIn('Vehicle', body)
        self.assertIn('Helmet', body)
        self.assertIn('85000', body)

    def test_the_page_shows_what_is_already_invoiced(self):
        r = self._get()
        self.assertEqual(r.context['already_invoiced'], Decimal('0'))
        self.assertEqual(r.context['balance_to_invoice'], Decimal('90000'))

    def test_an_existing_invoice_reduces_the_balance_to_invoice(self):
        from billing.models import Invoice
        Invoice.objects.create(
            sales_order=self.order, invoice_number='O2I-1',
            subtotal=Decimal('30000'), final_amount=Decimal('30000'),
            invoice_date=date(2026, 8, 1))
        r = self._get()
        self.assertEqual(r.context['already_invoiced'], Decimal('30000'))
        self.assertEqual(r.context['balance_to_invoice'], Decimal('60000'))

    def test_a_cancelled_invoice_does_not_count_against_the_order(self):
        from billing.models import Invoice
        inv = Invoice.objects.create(
            sales_order=self.order, invoice_number='O2I-2',
            subtotal=Decimal('30000'), final_amount=Decimal('30000'),
            invoice_date=date(2026, 8, 1), allow_permission=True)
        inv.submit(self.user)
        inv.cancel(self.user)
        r = self._get()
        self.assertEqual(r.context['already_invoiced'], Decimal('0'))

    def test_creating_an_invoice_without_an_order_still_works(self):
        r = self.client.get(reverse('billing:invoice_create'))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context['source_order'])
