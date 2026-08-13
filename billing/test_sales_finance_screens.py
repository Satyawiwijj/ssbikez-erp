"""Sales Finance Entry had a finished engine and no ignition.

billing.SalesFinanceEntry / SalesFinanceEntryItem carry the whole disbursement
behaviour -- each loan learns what the financier actually paid, the receipt is
recognised in the ledger, and an empty batch is refused. All of it was written,
tested and unreachable: no URL, no view, no template. The client's 13-Aug-2026
review scored the module on whether an operator could open it, and on that
measure the correct score was zero.

Nothing here changes that behaviour. These tests pin the way in, and then pin
that driving the model *through the screens* produces the same result the model
tests already prove -- including that the empty-child-table gate surfaces as a
message rather than a 500.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from billing.models import (FinanceLoan, JournalEntry, SalesFinanceEntry,
                            SalesFinanceEntryItem)
from customers.models import Customer
from masters.models import Account, FinanceCompany
from sales.models import VehicleSalesOrder


def _user(tag):
    return User.objects.create_superuser(
        username=f'sfe_{tag}', email=f'sfe{tag}@example.com', password='Test-Pass-123!')


class SalesFinanceEntryScreensReachableTests(TestCase):
    EXPECTED_NO_ARGS = ['billing:sales_finance_entry_list',
                        'billing:sales_finance_entry_create']
    EXPECTED_WITH_PK = ['billing:sales_finance_entry_detail',
                        'billing:sales_finance_entry_submit',
                        'billing:sales_finance_entry_cancel']

    def test_every_sales_finance_entry_screen_has_a_url(self):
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
        self.assertEqual(missing, [],
                         f'unreachable Sales Finance Entry screens: {missing}')


class _FinanceFixture(TestCase):
    def setUp(self):
        self.user = _user(self.__class__.__name__.lower()[:12])
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(full_name='SFE Cust', phone='9700000001')
        order = VehicleSalesOrder.objects.create(
            customer=self.customer, booking_amount=Decimal('1000'),
            total_amount=Decimal('90000'))
        self.finance = FinanceCompany.objects.create(name='SFE Finance Co')
        self.bank = Account.objects.create(name='SFE Bank')
        self.loan = FinanceLoan.objects.create(
            sales_order=order, bank_name='SFE Bank Ltd', loan_amount=Decimal('80000'),
            finance_name=self.finance)

    def _payload(self, rows=1):
        data = {
            'entry_date': '2026-08-05',
            'finance': self.finance.pk,
            'bank_name': self.bank.pk,
            'payment_type': SalesFinanceEntry.PaymentType.BANK,
            'reference_no': 'NEFT-9001',
            'reference_date': '2026-08-05',
            'payment_status': 'unpaid',
            'items-TOTAL_FORMS': str(rows), 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        if rows:
            data.update({
                'items-0-finance_loan': self.loan.pk,
                'items-0-customer': self.customer.pk,
                'items-0-finance_name': self.finance.pk,
                'items-0-amount': '80000',
                'items-0-actual_amount': '80000',
                'items-0-disbursement_amount': '78000',
                'items-0-dc_amount': '2000',
            })
        return data

    def _entry(self, with_items=True):
        entry = SalesFinanceEntry.objects.create(
            entry_date=date(2026, 8, 5), finance=self.finance, bank_name=self.bank,
            payment_type=SalesFinanceEntry.PaymentType.BANK)
        if with_items:
            SalesFinanceEntryItem.objects.create(
                entry=entry, finance_loan=self.loan, customer=self.customer,
                finance_name=self.finance, amount=Decimal('80000'),
                actual_amount=Decimal('80000'),
                disbursement_amount=Decimal('78000'), dc_amount=Decimal('2000'))
        return entry


class SalesFinanceEntryScreenTests(_FinanceFixture):
    def test_list_renders(self):
        self.assertEqual(
            self.client.get(reverse('billing:sales_finance_entry_list')).status_code, 200)

    def test_create_renders(self):
        self.assertEqual(
            self.client.get(reverse('billing:sales_finance_entry_create')).status_code, 200)

    def test_detail_renders(self):
        entry = self._entry()
        r = self.client.get(reverse('billing:sales_finance_entry_detail', args=[entry.pk]))
        self.assertEqual(r.status_code, 200)

    def test_create_posts_an_entry_with_its_child_rows(self):
        r = self.client.post(reverse('billing:sales_finance_entry_create'), self._payload())
        self.assertEqual(SalesFinanceEntry.objects.count(), 1,
                         r.context['form'].errors if r.status_code == 200 else r.status_code)
        entry = SalesFinanceEntry.objects.get()
        self.assertEqual(entry.docstatus, SalesFinanceEntry.DocStatus.DRAFT)
        self.assertEqual(entry.items.count(), 1)
        self.assertEqual(entry.items.get().disbursement_amount, Decimal('78000.00'))


class SalesFinanceEntrySubmitThroughTheScreenTests(_FinanceFixture):
    def test_submitting_disburses_the_loan_and_posts_the_receipt(self):
        entry = self._entry()
        self.client.post(reverse('billing:sales_finance_entry_submit', args=[entry.pk]))
        entry.refresh_from_db()
        self.assertEqual(entry.docstatus, SalesFinanceEntry.DocStatus.SUBMITTED)

        self.loan.refresh_from_db()
        self.assertEqual(self.loan.disbursement_amount, Decimal('78000.00'))
        self.assertEqual(entry.items.get().finance_entry_status, 'completed')

        je = JournalEntry.objects.get(reference_doctype='billing.SalesFinanceEntry',
                                      reference_docname=str(entry.pk))
        self.assertEqual(je.lines.get(account__name='Bank').debit, Decimal('78000.00'))
        self.assertEqual(je.lines.get(account__name='Accounts Receivable').credit,
                         Decimal('78000.00'))

    def test_the_empty_child_table_gate_is_a_message_not_a_500(self):
        """The model refuses a batch with no rows. Through a screen that gate
        has to reach the operator as text -- the failure mode this codebase has
        hit repeatedly is the gate raising where the response cannot carry it."""
        entry = self._entry(with_items=False)
        r = self.client.post(reverse('billing:sales_finance_entry_submit', args=[entry.pk]),
                             follow=True)
        self.assertEqual(r.status_code, 200)
        entry.refresh_from_db()
        self.assertEqual(entry.docstatus, SalesFinanceEntry.DocStatus.DRAFT)
        self.assertFalse(JournalEntry.objects.filter(
            reference_doctype='billing.SalesFinanceEntry',
            reference_docname=str(entry.pk)).exists())

    def test_cancel_through_the_screen(self):
        entry = self._entry()
        self.client.post(reverse('billing:sales_finance_entry_submit', args=[entry.pk]))
        self.client.post(reverse('billing:sales_finance_entry_cancel', args=[entry.pk]))
        entry.refresh_from_db()
        self.assertEqual(entry.docstatus, SalesFinanceEntry.DocStatus.CANCELLED)
