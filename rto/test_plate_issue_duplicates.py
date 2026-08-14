"""One party cannot appear twice in the same number plate issue.

Reference: Number Plate Issue's order_form_id handler blocks a duplicate party
row within the batch.

The audit recorded this as a DEVIATION on the grounds that "rto.NumberPlateIssue
is single-party -- no party child table, so the duplicate rules have nothing to
range over". That stopped being true: NumberPlateIssueItem IS the reference's
party child table, one sales order per row. The gap was never the structure, it
was the missing rule -- so the same order could be listed twice in one batch and
charged twice for one plate.

The rule ranges over `sales_order` rather than the reference's `order_form_id`.
That is the identity our rows actually carry, and it is the stronger key: two
rows naming the same order are a duplicate whichever order form they quote.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, ModeOfPayment, Supplier
from rto.models import (NumberOrderEntryCreation, NumberPlateIssue,
                        NumberPlateIssueItem, NumberReceiptEntryCreation,
                        RegistrationArea)
from sales.models import VehicleSalesOrder


class PlateIssueDuplicatePartyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='pldup', email='pd@example.com', password='Test-Pass-123!')
        self.customer = Customer.objects.create(full_name='PD Cust', phone='9876530000')
        bike = BikeModel.objects.create(
            brand='PD', model_name='PD Model', ex_showroom_price=Decimal('60000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='PDCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=stock, total_amount=Decimal('60000'),
            delivery_date=date(2026, 9, 1))
        stock2 = VehicleStock.objects.create(bike_model=bike, chassis_no='PDCH0002')
        self.other_order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=stock2, total_amount=Decimal('60000'),
            delivery_date=date(2026, 9, 1))
        agent = Supplier.objects.create(supplier_name='PD Agent')
        oe = NumberOrderEntryCreation.objects.create(sales_order=self.order, agent=agent)
        self.receipt = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'),
            pay_mode=ModeOfPayment.objects.create(name='PD Cash'),
            registration_area=RegistrationArea.objects.create(name='PD Area'),
            invoice_no='PD-01', rate=Decimal('1000'))
        self.issue = NumberPlateIssue.objects.create(
            receipt_entry=self.receipt, issue_date=date(2026, 8, 5))

    def _row(self, order, register_no='TN01PD0001'):
        row = NumberPlateIssueItem(
            issue=self.issue, sales_order=order, register_no=register_no)
        row.full_clean()
        row.save()
        return row

    def test_one_party_per_issue_is_fine(self):
        self._row(self.order)
        self.assertEqual(self.issue.items.count(), 1)

    def test_two_different_parties_in_one_issue_are_fine(self):
        self._row(self.order, 'TN01PD0001')
        self._row(self.other_order, 'TN01PD0002')
        self.assertEqual(self.issue.items.count(), 2)

    def test_the_same_party_twice_in_one_issue_is_refused(self):
        """Otherwise one order is charged twice for one plate."""
        self._row(self.order)
        with self.assertRaises(ValidationError) as ctx:
            self._row(self.order, 'TN01PD0002')
        self.assertIn('sales_order', ctx.exception.message_dict)

    def test_the_same_party_on_a_different_issue_is_fine(self):
        """A second plate on another day is real work, not a duplicate."""
        self._row(self.order)
        other_issue = NumberPlateIssue.objects.create(
            receipt_entry=self.receipt, issue_date=date(2026, 8, 6))
        row = NumberPlateIssueItem(
            issue=other_issue, sales_order=self.order, register_no='TN01PD0003')
        row.full_clean()
        row.save()
        self.assertEqual(other_issue.items.count(), 1)

    def test_editing_a_row_does_not_report_it_as_its_own_duplicate(self):
        row = self._row(self.order)
        row.register_no = 'TN01PD0009'
        row.full_clean()
        row.save()
        self.assertEqual(self.issue.items.count(), 1)
