"""Issuing a number plate must mark its register number as used.

Reference: Number Plate Issue's `number_plate_update` writes the issued plate
back onto the register-number master. Django created the register-number entry
from Number Receipt Entry Creation.on_submit and never updated it again, so a
number could be issued to a customer and still show as available in the pool --
the next operator could hand the same number to somebody else.

Recorded as a DEVIATION row (Number Receipt Entry Creation :: before_submit),
described there as "capability exists, trigger document differs".
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, ModeOfPayment, Supplier
from rto.models import (NumberOrderEntryCreation, NumberPlateIssue,
                        NumberPlateIssueItem, NumberReceiptEntryCreation,
                        RegisterNumberMaster, RegistrationArea)
from sales.models import VehicleSalesOrder


class PlateIssueMarksRegisterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='plreg', email='pl@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='PL Cust', phone='9876528000')
        bike = BikeModel.objects.create(
            brand='PL', model_name='PL Model', ex_showroom_price=Decimal('60000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='PLCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('60000'),
            delivery_date=date(2026, 9, 1))
        agent = Supplier.objects.create(supplier_name='PL Agent')
        oe = NumberOrderEntryCreation.objects.create(sales_order=self.order, agent=agent)
        self.receipt = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'),
            pay_mode=ModeOfPayment.objects.create(name='PL Cash'),
            registration_area=RegistrationArea.objects.create(name='PL Area'),
            invoice_no='PL-01', rate=Decimal('1000'))
        self.number = RegisterNumberMaster.objects.create(register_number='TN01PL9999')

    def _issue(self, register_no='TN01PL9999'):
        issue = NumberPlateIssue.objects.create(
            receipt_entry=self.receipt, issue_date=date(2026, 8, 5))
        NumberPlateIssueItem.objects.create(
            issue=issue, sales_order=self.order, register_no=register_no)
        return issue

    def test_a_draft_issue_leaves_the_number_available(self):
        self._issue()
        self.number.refresh_from_db()
        self.assertFalse(self.number.is_used)

    def test_submitting_marks_the_number_used(self):
        """Otherwise the same number can be handed to a second customer."""
        self._issue().submit(self.user)
        self.number.refresh_from_db()
        self.assertTrue(self.number.is_used)

    def test_cancelling_returns_the_number_to_the_pool(self):
        issue = self._issue()
        issue.submit(self.user)
        issue.cancel(self.user)
        self.number.refresh_from_db()
        self.assertFalse(self.number.is_used)

    def test_a_number_not_in_the_pool_is_ignored_rather_than_created(self):
        """The pool is what the RTO allotted us. Inventing an entry for a number
        that was never in it would make the pool a record of what was typed."""
        self._issue(register_no='TN01NOTINPOOL').submit(self.user)
        self.assertFalse(
            RegisterNumberMaster.objects.filter(register_number='TN01NOTINPOOL').exists())

    def test_a_blank_register_number_on_a_row_is_skipped(self):
        issue = self._issue(register_no='')
        issue.submit(self.user)
        self.assertEqual(issue.docstatus, NumberPlateIssue.DocStatus.SUBMITTED)

    def test_cancelling_one_issue_does_not_free_a_number_another_still_holds(self):
        first = self._issue()
        first.submit(self.user)
        second = self._issue()
        second.submit(self.user)
        first.cancel(self.user)
        self.number.refresh_from_db()
        self.assertTrue(self.number.is_used, 'the number is still issued on another document')
