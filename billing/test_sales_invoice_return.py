"""Sales Invoice Return -- the credit note that did not exist.

The client's 13-Aug-2026 review scored "Sales & Returns" at 5%. For the return
half the honest score was 0: there was no model, no view, no URL and no
template. An operator who had to take a vehicle or a part back had nowhere to
record it, so the money came off the ledger by hand or not at all.

These tests are written against the operator's path (the screens), not just the
model, because a module can be complete on the inside and unreachable from the
outside -- that is the exact defect this file exists to prevent.

The three gates each have a test because each one, if missing, refunds money
twice or refunds it against a sale that never happened.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from billing.models import (Invoice, InvoiceItem, JournalEntry,
                            SalesInvoiceReturn, SalesInvoiceReturnItem)
from customers.models import Customer


def _user(tag):
    return User.objects.create_superuser(
        username=f'sret_{tag}', email=f'sret{tag}@example.com',
        password='Test-Pass-123!')


class SalesReturnScreensReachableTests(TestCase):
    """A model with no route is invisible to a model-level suite and useless to
    an operator. Reachability is asserted first, deliberately."""

    EXPECTED_NO_ARGS = ['billing:sales_return_list', 'billing:sales_return_create']
    EXPECTED_WITH_PK = ['billing:sales_return_detail', 'billing:sales_return_submit',
                        'billing:sales_return_cancel']

    def test_every_sales_return_screen_has_a_url(self):
        missing = []
        for name in self.EXPECTED_NO_ARGS:
            try:
                reverse(name)
            except NoReverseMatch:
                missing.append(name)
        for name in self.EXPECTED_WITH_PK:
            try:
                reverse(name, args=[1])
            except NoReverseMatch:
                missing.append(name)
        self.assertEqual(missing, [], f'unreachable Sales Return screens: {missing}')


class _ReturnFixture(TestCase):
    """A submitted invoice for 2 helmets at Rs.5000, GST 18%, nothing paid.

    allow_permission is set because Invoice.submit() refuses a non-zero
    outstanding balance; the point of these tests is the return, not the
    balance gate, and leaving the invoice unpaid is what makes the
    balance-reduction assertion below meaningful.
    """

    def setUp(self):
        self.user = _user(self.__class__.__name__.lower()[:12])
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(full_name='Return Cust', phone='9800000001')
        self.invoice = Invoice.objects.create(
            customer=self.customer, invoice_number=f'INV-RET-{self.__class__.__name__}',
            subtotal=Decimal('10000'), gst_amount=Decimal('1800'),
            final_amount=Decimal('11800'), invoice_date=date(2026, 8, 1),
            allow_permission=True,
        )
        self.line = InvoiceItem.objects.create(
            invoice=self.invoice, item_code='HELMET', rate=Decimal('5000'), quantity=2)
        self.invoice.recompute_totals()
        self.invoice.refresh_from_db()

    def _submit_invoice(self):
        self.invoice.submit(self.user)
        self.invoice.refresh_from_db()

    def _payload(self, quantity='1', rate='5000', invoice=None, item=None):
        return {
            'invoice': invoice if invoice is not None else self.invoice.pk,
            'return_date': '2026-08-05',
            'reason': 'Damaged in transit',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
            'items-0-invoice_item': item if item is not None else self.line.pk,
            'items-0-quantity': quantity,
            'items-0-rate': rate,
        }

    def _make_return(self, quantity=1, rate='5000'):
        sret = SalesInvoiceReturn.objects.create(
            invoice=self.invoice, return_date=date(2026, 8, 5), reason='t')
        SalesInvoiceReturnItem.objects.create(
            sales_return=sret, invoice_item=self.line, item_code=self.line.item_code,
            quantity=quantity, rate=Decimal(rate))
        sret.recompute_totals()
        sret.refresh_from_db()
        return sret


class SalesReturnScreenTests(_ReturnFixture):
    def test_list_renders(self):
        self.assertEqual(self.client.get(reverse('billing:sales_return_list')).status_code, 200)

    def test_create_renders(self):
        self.assertEqual(self.client.get(reverse('billing:sales_return_create')).status_code, 200)

    def test_detail_renders(self):
        self._submit_invoice()
        sret = self._make_return()
        r = self.client.get(reverse('billing:sales_return_detail', args=[sret.pk]))
        self.assertEqual(r.status_code, 200)

    def test_create_posts_a_draft_return_with_its_lines(self):
        self._submit_invoice()
        r = self.client.post(reverse('billing:sales_return_create'), self._payload())
        self.assertEqual(SalesInvoiceReturn.objects.count(), 1,
                         r.context['form'].errors if r.status_code == 200 else r.status_code)
        sret = SalesInvoiceReturn.objects.get()
        self.assertEqual(sret.docstatus, SalesInvoiceReturn.DocStatus.DRAFT)
        self.assertEqual(sret.items.count(), 1)
        self.assertEqual(sret.subtotal, Decimal('5000.00'))
        self.assertEqual(sret.gst_amount, Decimal('900.00'))
        self.assertEqual(sret.total_amount, Decimal('5900.00'))

    def test_the_gst_split_matches_the_invoice_helper(self):
        """The return reuses billing.split_gst, so a credit note never splits
        tax differently from the sale it credits."""
        self._submit_invoice()
        self.client.post(reverse('billing:sales_return_create'), self._payload())
        sret = SalesInvoiceReturn.objects.get()
        self.assertEqual(sret.cgst_amount + sret.sgst_amount + sret.igst_amount,
                         sret.gst_amount)

    def test_the_invoice_detail_page_offers_a_return(self):
        self._submit_invoice()
        r = self.client.get(reverse('billing:invoice_detail', args=[self.invoice.pk]))
        self.assertContains(r, reverse('billing:sales_return_create'))


class OnlySubmittedInvoicesCanBeReturnedTests(_ReturnFixture):
    """A draft invoice has recognised no revenue, so there is nothing to credit
    back; a cancelled one has already had its revenue reversed once."""

    def test_the_screen_refuses_a_draft_invoice(self):
        r = self.client.post(reverse('billing:sales_return_create'), self._payload())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SalesInvoiceReturn.objects.count(), 0)
        self.assertIn('invoice', r.context['form'].errors)

    def test_the_screen_refuses_a_cancelled_invoice(self):
        self._submit_invoice()
        self.invoice.cancel(self.user)
        self.invoice.refresh_from_db()
        r = self.client.post(reverse('billing:sales_return_create'), self._payload())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SalesInvoiceReturn.objects.count(), 0)

    def test_submit_refuses_a_return_against_an_unsubmitted_invoice(self):
        sret = self._make_return()
        with self.assertRaises(ValueError):
            sret.submit(self.user)


class ReturnQuantityCannotExceedInvoicedTests(_ReturnFixture):
    """Two half-returns are a double refund if nobody counts the first one."""

    def test_a_single_oversized_return_is_refused(self):
        self._submit_invoice()
        sret = self._make_return(quantity=3)
        with self.assertRaises(ValueError):
            sret.submit(self.user)
        sret.refresh_from_db()
        self.assertEqual(sret.docstatus, SalesInvoiceReturn.DocStatus.DRAFT)

    def test_a_second_return_that_tips_the_line_over_is_refused(self):
        self._submit_invoice()
        first = self._make_return(quantity=2)
        first.submit(self.user)
        second = self._make_return(quantity=1)
        with self.assertRaises(ValueError):
            second.submit(self.user)
        second.refresh_from_db()
        self.assertEqual(second.docstatus, SalesInvoiceReturn.DocStatus.DRAFT)

    def test_two_partial_returns_that_together_fit_are_both_allowed(self):
        self._submit_invoice()
        first = self._make_return(quantity=1)
        first.submit(self.user)
        second = self._make_return(quantity=1)
        second.submit(self.user)
        second.refresh_from_db()
        self.assertEqual(second.docstatus, SalesInvoiceReturn.DocStatus.SUBMITTED)

    def test_a_cancelled_return_frees_its_quantity_again(self):
        self._submit_invoice()
        first = self._make_return(quantity=2)
        first.submit(self.user)
        first.cancel(self.user)
        second = self._make_return(quantity=2)
        second.submit(self.user)
        second.refresh_from_db()
        self.assertEqual(second.docstatus, SalesInvoiceReturn.DocStatus.SUBMITTED)

    def test_the_submit_screen_reports_the_refusal_instead_of_500ing(self):
        self._submit_invoice()
        sret = self._make_return(quantity=3)
        r = self.client.post(reverse('billing:sales_return_submit', args=[sret.pk]),
                             follow=True)
        self.assertEqual(r.status_code, 200)
        sret.refresh_from_db()
        self.assertEqual(sret.docstatus, SalesInvoiceReturn.DocStatus.DRAFT)


class EmptyOrZeroReturnsAreRefusedTests(_ReturnFixture):
    def test_a_return_with_no_lines_cannot_be_submitted(self):
        self._submit_invoice()
        sret = SalesInvoiceReturn.objects.create(
            invoice=self.invoice, return_date=date(2026, 8, 5))
        with self.assertRaises(ValueError):
            sret.submit(self.user)

    def test_a_return_worth_nothing_cannot_be_submitted(self):
        self._submit_invoice()
        sret = self._make_return(quantity=1, rate='0')
        self.assertEqual(sret.total_amount, Decimal('0.00'))
        with self.assertRaises(ValueError):
            sret.submit(self.user)

    def test_the_screen_refuses_a_return_with_no_lines(self):
        self._submit_invoice()
        payload = self._payload()
        payload['items-TOTAL_FORMS'] = '0'
        del payload['items-0-invoice_item']
        del payload['items-0-quantity']
        del payload['items-0-rate']
        r = self.client.post(reverse('billing:sales_return_create'), payload)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SalesInvoiceReturn.objects.count(), 0)


class SalesReturnLedgerTests(_ReturnFixture):
    def _entries(self):
        return JournalEntry.objects.filter(
            reference_doctype='billing.Invoice',
            reference_docname=str(self.invoice.pk))

    def test_submitting_posts_the_mirror_image_of_the_sale(self):
        self._submit_invoice()
        sret = self._make_return()
        sret.submit(self.user)
        entry = self._entries().get(reference_number=sret.gl_reference_number)
        self.assertEqual(entry.lines.get(account__name='Sales Revenue').debit,
                         Decimal('5900.00'))
        self.assertEqual(entry.lines.get(account__name='Accounts Receivable').credit,
                         Decimal('5900.00'))

    def test_the_return_entry_does_not_collide_with_the_invoices_own(self):
        self._submit_invoice()
        original = self._entries().get(reference_number='')
        sret = self._make_return()
        sret.submit(self.user)
        original.refresh_from_db()
        self.assertEqual(original.lines.get(account__name='Sales Revenue').credit,
                         Decimal('11800.00'))
        self.assertEqual(self._entries().count(), 2)

    def test_posting_is_idempotent(self):
        self._submit_invoice()
        sret = self._make_return()
        sret.submit(self.user)
        sret.post_journal_entry(self.user)
        self.assertEqual(
            self._entries().filter(reference_number=sret.gl_reference_number).count(), 1)

    def test_submitting_reduces_the_invoices_outstanding_balance(self):
        self._submit_invoice()
        self.assertEqual(self.invoice.balance_payment, Decimal('11800.00'))
        sret = self._make_return()
        sret.submit(self.user)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.balance_payment, Decimal('5900.00'))

    def test_cancelling_reverses_both_the_ledger_and_the_balance(self):
        self._submit_invoice()
        sret = self._make_return()
        sret.submit(self.user)
        sret.cancel(self.user)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.balance_payment, Decimal('11800.00'))
        reversal = self._entries().get(
            reference_number=f'{sret.gl_reference_number}-REVERSAL')
        self.assertEqual(reversal.lines.get(account__name='Accounts Receivable').debit,
                         Decimal('5900.00'))
        self.assertEqual(reversal.lines.get(account__name='Sales Revenue').credit,
                         Decimal('5900.00'))

    def test_the_submit_and_cancel_screens_drive_the_lifecycle(self):
        self._submit_invoice()
        sret = self._make_return()
        self.client.post(reverse('billing:sales_return_submit', args=[sret.pk]))
        sret.refresh_from_db()
        self.assertEqual(sret.docstatus, SalesInvoiceReturn.DocStatus.SUBMITTED)
        self.client.post(reverse('billing:sales_return_cancel', args=[sret.pk]))
        sret.refresh_from_db()
        self.assertEqual(sret.docstatus, SalesInvoiceReturn.DocStatus.CANCELLED)


class InvoiceItemQuantityTests(TestCase):
    """InvoiceItem gained a quantity column so "what was invoiced" is a real
    number the return gate can read. Existing single-unit lines must be
    untouched by that change."""

    def test_quantity_defaults_to_one_and_leaves_the_line_total_alone(self):
        customer = Customer.objects.create(full_name='Qty Cust', phone='9800000002')
        invoice = Invoice.objects.create(
            customer=customer, invoice_number='INV-QTY-1', subtotal=Decimal('0'),
            final_amount=Decimal('0'), invoice_date=date(2026, 8, 1))
        line = InvoiceItem.objects.create(
            invoice=invoice, item_code='X', rate=Decimal('1000'), discount=Decimal('100'))
        self.assertEqual(line.quantity, 1)
        self.assertEqual(line.total, Decimal('900.00'))

    def test_a_multi_unit_line_multiplies_the_rate(self):
        customer = Customer.objects.create(full_name='Qty Cust 2', phone='9800000003')
        invoice = Invoice.objects.create(
            customer=customer, invoice_number='INV-QTY-2', subtotal=Decimal('0'),
            final_amount=Decimal('0'), invoice_date=date(2026, 8, 1))
        line = InvoiceItem.objects.create(
            invoice=invoice, item_code='Y', rate=Decimal('1000'), quantity=3)
        self.assertEqual(line.total, Decimal('3000.00'))
