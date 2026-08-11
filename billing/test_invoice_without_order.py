"""An invoice raised without a sales order broke its own detail page and PDF.

`Invoice.sales_order` is null=True/blank=True by design, and the model already
carries `effective_customer` for exactly this case -- its docstring says "whether
it came from a sales order or was raised directly (counter sale, fittings, RTO
fees)". So a direct invoice is a supported record, not bad data.

Two places never got the message:

  templates/billing/invoice_detail.html reversed
  {% url 'sales:order_detail' invoice.sales_order.pk %}, which with a null order
  resolves the pk to '' and raises NoReverseMatch -> 500 on the detail page and
  on the payments page, which renders the same template.

  billing/pdf_views.invoice_pdf did `order.customer` directly ->
  AttributeError: 'NoneType' object has no attribute 'customer' -> 500 on both
  PDF routes.

Four pages, all crashing on a record the model explicitly supports. Found by the
form-submission harness once its fixture began creating real rows.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from billing.models import Invoice
from customers.models import Customer


class InvoiceWithoutSalesOrderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='directinv', email='directinv@example.com',
            password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(
            full_name='Direct Invoice Customer', phone='9876544444')

    def _invoice(self, with_customer=True):
        return Invoice.objects.create(
            invoice_number='DIRECT-0001',
            customer=self.customer if with_customer else None,
            subtotal=Decimal('1000'), gst_amount=Decimal('180'),
            final_amount=Decimal('1180'), invoice_date=date(2026, 8, 1))

    def test_effective_customer_falls_back_to_the_direct_customer(self):
        self.assertEqual(self._invoice().effective_customer, self.customer)

    def test_detail_page_renders_without_a_sales_order(self):
        invoice = self._invoice()
        response = self.client.get(
            reverse('billing:invoice_detail', kwargs={'pk': invoice.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'DIRECT-0001')

    def test_payments_page_renders_without_a_sales_order(self):
        """Renders the same template, so it failed the same way."""
        invoice = self._invoice()
        response = self.client.get(
            reverse('billing:payment_list', kwargs={'invoice_pk': invoice.pk}))
        self.assertEqual(response.status_code, 200)

    def test_pdf_renders_without_a_sales_order(self):
        invoice = self._invoice()
        for route in ('billing:invoice_pdf', 'billing:invoice_pdf_alt'):
            response = self.client.get(reverse(route, kwargs={'pk': invoice.pk}))
            self.assertLess(response.status_code, 500, f'{route} returned a server error')

    def test_detail_page_survives_no_customer_at_all(self):
        """Both sides null is legal at the database level, so the page must not
        assume either exists."""
        invoice = self._invoice(with_customer=False)
        response = self.client.get(
            reverse('billing:invoice_detail', kwargs={'pk': invoice.pk}))
        self.assertEqual(response.status_code, 200)
