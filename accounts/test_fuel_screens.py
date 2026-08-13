"""The Fuel module had models and no way to reach them.

The client's 13-Aug-2026 review scored Fuel Expense Management at 5%, and on the
measure that matters -- can an operator open it -- they were right. FuelSlip,
FuelVoucherMaster and FuelSupplierPayment are full DocStatusMixin documents with
reference-parity validation gates and, in the payment's case, a general-ledger
posting. Every one of them was registered in admin.py and nowhere else: no URL,
no view, no template. Our own audit measured field-and-rule parity per doctype
and never asked whether a route existed, so the module looked finished from the
inside and was unusable from the outside.

These tests assert reachability first and behaviour second, because the
behaviour was already written and already passing while the module scored zero.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import (FuelSlip, FuelSupplierPayment,
                             FuelSupplierPaymentVoucherDetail,
                             FuelSupplierPaymentVoucherItem, FuelVoucherMaster,
                             User)
from masters.models import Account, BunkName, FuelFillPurpose, ModeOfPayment, Supplier


class FuelScreensReachableTests(TestCase):
    """Every Fuel doctype the reference names must resolve to a URL.

    A model with no route is the defect this whole file exists to prevent, and
    it is invisible to a model-level test suite.
    """

    EXPECTED = [
        'masters:fuel_purpose_list', 'masters:fuel_purpose_create',
        'masters:bunk_list', 'masters:bunk_create',
        'accounts:fuel_slip_list', 'accounts:fuel_slip_create',
        'accounts:fuel_voucher_list', 'accounts:fuel_voucher_create',
        'accounts:fuel_supplier_payment_list',
        'accounts:fuel_supplier_payment_create',
    ]

    def test_every_fuel_screen_has_a_url(self):
        missing = []
        for name in self.EXPECTED:
            try:
                reverse(name)
            except NoReverseMatch:
                missing.append(name)
        self.assertEqual(missing, [], f'unreachable Fuel screens: {missing}')


class FuelSlipScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fuel1', email='f1@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.purpose = FuelFillPurpose.objects.create(purpose_name='Delivery Run')
        self.bunk = BunkName.objects.create(name='Highway Bunk')

    def test_list_renders(self):
        r = self.client.get(reverse('accounts:fuel_slip_list'))
        self.assertEqual(r.status_code, 200)

    def test_create_renders(self):
        r = self.client.get(reverse('accounts:fuel_slip_create'))
        self.assertEqual(r.status_code, 200)

    def test_create_posts_a_slip(self):
        r = self.client.post(reverse('accounts:fuel_slip_create'), {
            'slip_date': '2026-08-01', 'fuel_type': FuelSlip.FuelType.PETROL,
            'purpose': self.purpose.pk, 'bunk_name': self.bunk.pk,
            'slip_type': FuelSlip.SlipType.CREDIT,
            'fuel_unit': FuelSlip.FuelUnit.LITRE, 'litre': '20',
            'amount': '2000', 'chasis_no': 'CH-1',
        })
        self.assertEqual(FuelSlip.objects.count(), 1, r.context['form'].errors
                         if r.status_code == 200 else r.status_code)
        self.assertEqual(FuelSlip.objects.get().docstatus, FuelSlip.DocStatus.DRAFT)

    def test_submit_then_cancel(self):
        slip = FuelSlip.objects.create(
            slip_date=date(2026, 8, 1), purpose=self.purpose, bunk_name=self.bunk,
            amount=Decimal('2000'))
        self.client.post(reverse('accounts:fuel_slip_submit', args=[slip.pk]))
        slip.refresh_from_db()
        self.assertEqual(slip.docstatus, FuelSlip.DocStatus.SUBMITTED)
        self.client.post(reverse('accounts:fuel_slip_cancel', args=[slip.pk]))
        slip.refresh_from_db()
        self.assertEqual(slip.docstatus, FuelSlip.DocStatus.CANCELLED)


class FuelVoucherScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fuel2', email='f2@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        purpose = FuelFillPurpose.objects.create(purpose_name='Service Run')
        self.bunk = BunkName.objects.create(name='City Bunk')
        self.slip = FuelSlip.objects.create(
            slip_date=date(2026, 8, 1), purpose=purpose, bunk_name=self.bunk,
            amount=Decimal('1500'))

    def test_create_renders_and_posts(self):
        self.assertEqual(self.client.get(reverse('accounts:fuel_voucher_create')).status_code, 200)
        self.client.post(reverse('accounts:fuel_voucher_create'), {
            'ss_voucher_no': '1', 'bunk_name': self.bunk.pk,
            'credit_voucher': self.slip.pk, 'purpose': 'Service Run',
            'litre': '15', 'bunk_receipt_number': 'BR-1',
            'amount': '1500', 'fuel_type': 'petrol',
        })
        self.assertEqual(FuelVoucherMaster.objects.count(), 1)

    def test_the_zero_amount_gate_is_enforced_through_the_screen(self):
        """The reference blocks the save when amount <= 0. The gate was already
        written on the model; this pins that the form surfaces it rather than
        raising a 500, which is what happens when a model raises for a field the
        form does not declare."""
        r = self.client.post(reverse('accounts:fuel_voucher_create'), {
            'ss_voucher_no': '1', 'bunk_name': self.bunk.pk,
            'credit_voucher': self.slip.pk, 'amount': '0', 'litre': '0',
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(FuelVoucherMaster.objects.count(), 0)
        self.assertIn('amount', r.context['form'].errors)


class FuelSupplierPaymentScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fuel3', email='f3@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.purpose = FuelFillPurpose.objects.create(purpose_name='Delivery')
        self.bunk = BunkName.objects.create(name='Bunk A')
        self.supplier = Supplier.objects.create(supplier_name='Bunk A Fuels')
        self.mode = ModeOfPayment.objects.create(name='Fuel Cash')
        self.account = Account.objects.create(
            name='Fuel Bank', account_type=Account.AccountType.ASSET)
        slip = FuelSlip.objects.create(
            slip_date=date(2026, 8, 1), purpose=self.purpose, bunk_name=self.bunk,
            amount=Decimal('1000'))
        self.voucher = FuelVoucherMaster.objects.create(
            credit_voucher=slip, bunk_name=self.bunk, amount=Decimal('1000'))

    def _payment(self):
        p = FuelSupplierPayment.objects.create(
            payment_date=date(2026, 8, 2), supplier=self.supplier,
            payment_type=FuelSupplierPayment.PaymentType.BANK,
            pay_mode=self.mode, from_account=self.account,
            total_amount=Decimal('1000'))
        FuelSupplierPaymentVoucherDetail.objects.create(
            payment=p, voucher=self.voucher, purpose=self.purpose,
            bunk_name=self.bunk, fuel_type='petrol', litre='10')
        FuelSupplierPaymentVoucherItem.objects.create(
            payment=p, item_date=date(2026, 8, 2), voucher=self.voucher,
            amount=Decimal('1000'))
        return p

    def test_list_and_create_render(self):
        self.assertEqual(self.client.get(reverse('accounts:fuel_supplier_payment_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:fuel_supplier_payment_create')).status_code, 200)

    def test_detail_renders(self):
        p = self._payment()
        r = self.client.get(reverse('accounts:fuel_supplier_payment_detail', args=[p.pk]))
        self.assertEqual(r.status_code, 200)

    def test_submitting_posts_the_ledger_entry(self):
        """The payment already knew how to post Dr Accounts Payable / Cr Bank.
        With no screen, nothing ever called it, so fuel purchases accumulated as
        a payable that was never discharged."""
        from billing.models import JournalEntry
        p = self._payment()
        self.client.post(reverse('accounts:fuel_supplier_payment_submit', args=[p.pk]))
        p.refresh_from_db()
        self.assertEqual(p.docstatus, FuelSupplierPayment.DocStatus.SUBMITTED)
        entry = JournalEntry.objects.filter(
            reference_doctype='accounts.FuelSupplierPayment',
            reference_docname=str(p.pk)).first()
        self.assertIsNotNone(entry, 'submitting posted no journal entry')
        lines = list(entry.lines.all())
        self.assertEqual(sum(l.debit for l in lines), sum(l.credit for l in lines))
        self.assertEqual(sum(l.debit for l in lines), Decimal('1000'))


class FuelMasterScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fuel4', email='f4@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_purpose_master_round_trips(self):
        self.assertEqual(self.client.get(reverse('masters:fuel_purpose_list')).status_code, 200)
        self.client.post(reverse('masters:fuel_purpose_create'),
                         {'purpose_name': 'Test Ride', 'is_active': 'on'})
        self.assertTrue(FuelFillPurpose.objects.filter(purpose_name='Test Ride').exists())

    def test_bunk_master_round_trips(self):
        self.assertEqual(self.client.get(reverse('masters:bunk_list')).status_code, 200)
        self.client.post(reverse('masters:bunk_create'),
                         {'name': 'New Bunk', 'mobile_number': '9876500000', 'is_active': 'on'})
        self.assertTrue(BunkName.objects.filter(name='New Bunk').exists())
