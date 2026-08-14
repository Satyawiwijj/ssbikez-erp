"""A finance record cannot be submitted until its financier has a ledger head.

Reference: Sales Finance.before_submit calls `finance_account_check`, refusing
the submit unless the financier has an account in the Chart of Accounts.

The audit recorded this as a DEVIATION on the grounds that "Django has no Chart
of Accounts in that sense -- masters.Account is a flat name list created on
demand by the posting helpers, not a per-party ledger tree". That stopped being
true when Account gained customer/supplier party links; it now also carries
finance_company, so the check is expressible and enforced.

The used-vehicle twin of this row turned out to be already enforced --
UsedVehicleFinanceLoan.submit() has carried the same check for some time and the
ledger row was simply stale.

The account is never auto-created. The whole value of the check is that somebody
decided this financier is one the dealership settles with; inventing the account
on demand would make the gate pass always and mean nothing.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from billing.models import FinanceLoan
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, FinanceCompany
from sales.models import VehicleSalesOrder


class FinanceAccountGateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='finacct', email='fa@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='FA Cust', phone='9876526000')
        bike = BikeModel.objects.create(
            brand='FA', model_name='FA Model', ex_showroom_price=Decimal('90000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='FACH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('90000'),
            delivery_date=date(2026, 9, 1))
        self.financier = FinanceCompany.objects.create(name='FA Finance Ltd')

    def _loan(self, financier=None):
        return FinanceLoan.objects.create(
            sales_order=self.order, finance_name=financier,
            bank_name='FA Bank', loan_amount=Decimal('70000'))

    def test_a_financier_with_no_ledger_account_is_refused(self):
        loan = self._loan(self.financier)
        with self.assertRaises(ValueError) as ctx:
            loan.submit(self.user)
        self.assertIn('ledger account', str(ctx.exception))
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, FinanceLoan.DocStatus.DRAFT)

    def test_it_submits_once_the_financier_has_one(self):
        Account.objects.create(name='FA Finance Ltd', finance_company=self.financier)
        loan = self._loan(self.financier)
        loan.submit(self.user)
        self.assertEqual(loan.docstatus, FinanceLoan.DocStatus.SUBMITTED)

    def test_an_inactive_account_does_not_satisfy_the_check(self):
        """A closed ledger head is not somewhere you can post."""
        Account.objects.create(
            name='FA Finance Ltd', finance_company=self.financier, is_active=False)
        loan = self._loan(self.financier)
        with self.assertRaises(ValueError):
            loan.submit(self.user)

    def test_another_financiers_account_does_not_satisfy_the_check(self):
        other = FinanceCompany.objects.create(name='Other Finance')
        Account.objects.create(name='Other Finance', finance_company=other)
        loan = self._loan(self.financier)
        with self.assertRaises(ValueError):
            loan.submit(self.user)

    def test_a_loan_naming_no_financier_is_not_blocked_by_this_rule(self):
        """The reference's rule is about the financier's ledger head. A missing
        financier is the mandatory-field question, not this one -- answering it
        here would enforce a different rule from the one being mirrored."""
        loan = self._loan(None)
        loan.submit(self.user)
        self.assertEqual(loan.docstatus, FinanceLoan.DocStatus.SUBMITTED)

    def test_the_account_is_not_created_on_demand(self):
        loan = self._loan(self.financier)
        with self.assertRaises(ValueError):
            loan.submit(self.user)
        self.assertFalse(Account.objects.filter(finance_company=self.financier).exists())
