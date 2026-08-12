"""A sale that cannot be posted to the ledger cannot be submitted.

Reference (Used Vehicle Sale.before_submit) refuses the submit with
"Please Create Customer Account in Account Doctype" and
"Please Create Paid To Account Against Given Mode Of Payment".

`masters.Account` had account types and an active flag but no way to say WHICH
customer or WHICH payment mode an account belonged to, so neither check could be
written: two customers called R. Kumar would collide on name, and "Cash" as a
name says nothing about which mode tenders into it. Account now carries
customer / supplier / mode_of_payment, all nullable, so ordinary ledger heads
(Sales Revenue, Accounts Receivable) are unaffected.

Accounts are deliberately NOT auto-created. The reference makes an operator set
them up and refuses until they have; inventing one on the fly would turn the
control into a formality that always passes.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from billing.models import Payment
from customers.models import Customer
from masters.models import Account, ModeOfPayment, Supplier
from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                  UsedVehicleRegisterNo, UsedVehicleSale,
                                  UsedVehicleSubGroup)


class LedgerAccountGateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='ledgergate', email='lg@example.com', password='Test-Pass-123!')
        self.customer = Customer.objects.create(full_name='LG Cust', phone='9876514141')
        self.mode = ModeOfPayment.objects.create(name='LG Cash')
        model = UsedVehicleModel.objects.create(
            code='LG', manufacturer=ManufacturingCompany.objects.create(name='LG Mfr'),
            used_vehicle_name='LG Model',
            sub_group=UsedVehicleSubGroup.objects.create(name='LG Sub'))
        self.reg = UsedVehicleRegisterNo.objects.create(
            registration_no='TN01LG1', used_vehicle=model)
        self.sale = UsedVehicleSale.objects.create(
            customer=self.customer, vehicle_number=self.reg,
            delivery_date=date(2026, 9, 1), sale_amount=Decimal('50000'))

    def _customer_account(self):
        return Account.objects.create(
            name='Debtors — LG Cust', account_type=Account.AccountType.ASSET,
            customer=self.customer)

    def _mode_account(self):
        return Account.objects.create(
            name='Cash In Hand — LG', account_type=Account.AccountType.ASSET,
            mode_of_payment=self.mode)

    def _pay(self, amount='50000'):
        doctype, docname = self.sale.payment_reference
        return Payment.objects.create(
            reference_doctype=doctype, reference_docname=docname,
            pay_mode=self.mode, amount=Decimal(amount),
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())

    # --- the two reference refusals ------------------------------------
    def test_submit_is_refused_without_a_customer_account(self):
        with self.assertRaises(ValueError) as ctx:
            self.sale.submit(self.user)
        self.assertIn('ledger account for customer', str(ctx.exception))

    def test_submit_is_refused_without_an_account_for_the_mode_tendered(self):
        self._customer_account()
        self._pay()
        with self.assertRaises(ValueError) as ctx:
            self.sale.submit(self.user)
        self.assertIn('paid-to account', str(ctx.exception))

    def test_submit_succeeds_once_both_accounts_exist(self):
        self._customer_account()
        self._mode_account()
        self._pay()
        self.sale.submit(self.user)
        self.assertEqual(self.sale.docstatus, UsedVehicleSale.DocStatus.SUBMITTED)

    def test_a_sale_with_no_payments_only_needs_the_customer_account(self):
        """Nothing has been tendered, so there is no mode to check."""
        self._customer_account()
        self.sale.submit(self.user)
        self.assertEqual(self.sale.docstatus, UsedVehicleSale.DocStatus.SUBMITTED)

    def test_accounts_are_not_invented_to_satisfy_the_check(self):
        before = Account.objects.count()
        with self.assertRaises(ValueError):
            self.sale.submit(self.user)
        self.assertEqual(Account.objects.count(), before,
                         'the gate created an account to satisfy itself')


class AccountPartyRulesTests(TestCase):
    def test_an_account_cannot_belong_to_a_customer_and_a_supplier(self):
        """Otherwise "what does this party owe" has two answers."""
        account = Account(
            name='Ambiguous', customer=Customer.objects.create(
                full_name='AP Cust', phone='9876515151'),
            supplier=Supplier.objects.create(supplier_name='AP Supp'))
        with self.assertRaises(ValidationError):
            account.full_clean()

    def test_an_ordinary_ledger_head_needs_no_party(self):
        """Sales Revenue belongs to nobody -- the new fields must stay optional
        or every existing account becomes invalid."""
        Account(name='Sales Revenue AP',
                account_type=Account.AccountType.INCOME).full_clean()

    def test_lookup_helpers_return_none_rather_than_raising(self):
        self.assertIsNone(Account.for_customer(None))
        self.assertIsNone(Account.for_mode_of_payment(None))
