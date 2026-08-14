"""Spares sent to an outwork vendor must leave stock.

Reference: Outwork Entry Issue.before_submit calls `stock_count_update`, which
decrements the parts handed to the vendor. Django moved no stock for
OutworkSpareItem -- the only post_save on the issue advanced the job card status.
Parts left the godown and the ledger did not know, so every stock figure drifted
by whatever was out at a vendor.

Recorded as two DEVIATION rows, one per brand side (Outwork Entry Issue and Used
Vehicle Outwork Entry Issue), and in DEVIATIONS.md as "Outwork spares never leave
stock".

Same shape as sales.on_vehicle_fittings_stock, including its stock_posted /
stock_reversed guards: these documents are saved several times across their
lifecycle and each save would otherwise post the movement again.
"""
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Supplier, Warehouse
from service.models import JobCard, OutworkEntryIssue, OutworkSpareItem
from spares.models import SparesItem, StockLedger


class OutworkIssueMovesStockTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='owstock', email='ow@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='OW Cust', phone='9876524000')
        bike = BikeModel.objects.create(
            brand='OW', model_name='OW Model', ex_showroom_price=100)
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='OWCH0001')
        vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=stock)
        self.job_card = JobCard.objects.create(customer_vehicle=vehicle)
        self.vendor = Supplier.objects.create(supplier_name='OW Vendor')
        self.godown = Warehouse.objects.create(name='OW Godown')
        self.item = SparesItem.objects.create(item_name='OW Bearing')
        self.ledger = StockLedger.objects.create(
            item=self.item, warehouse=self.godown, quantity=Decimal('10'))

    def _issue(self, quantity='3'):
        issue = OutworkEntryIssue.objects.create(
            job_card=self.job_card, vendor_name=self.vendor, godown=self.godown)
        OutworkSpareItem.objects.create(
            outwork_issue=issue, item=self.item, quantity=Decimal(quantity))
        return issue

    def _on_hand(self):
        self.ledger.refresh_from_db()
        return self.ledger.quantity

    def test_a_draft_issue_moves_nothing(self):
        """Nothing has left the godown until the issue is submitted."""
        self._issue()
        self.assertEqual(self._on_hand(), Decimal('10'))

    def test_submitting_takes_the_parts_out_of_stock(self):
        issue = self._issue('3')
        issue.submit(self.user)
        self.assertEqual(self._on_hand(), Decimal('7'))

    def test_cancelling_puts_them_back(self):
        issue = self._issue('3')
        issue.submit(self.user)
        issue.cancel(self.user)
        self.assertEqual(self._on_hand(), Decimal('10'))

    def test_the_movement_is_posted_once_however_many_times_it_is_saved(self):
        """These documents are re-saved across their lifecycle. Without the
        guard each save would decrement again and stock would fall to nothing."""
        issue = self._issue('3')
        issue.submit(self.user)
        issue.save()
        issue.save()
        self.assertEqual(self._on_hand(), Decimal('7'))

    def test_the_reversal_is_posted_once_too(self):
        issue = self._issue('3')
        issue.submit(self.user)
        issue.cancel(self.user)
        issue.save()
        issue.save()
        self.assertEqual(self._on_hand(), Decimal('10'))

    def test_an_issue_with_no_godown_does_not_move_stock_or_crash(self):
        """godown is nullable. Without a warehouse there is no ledger row to
        move, and refusing the submit over it would block real work."""
        issue = OutworkEntryIssue.objects.create(
            job_card=self.job_card, vendor_name=self.vendor, godown=None)
        OutworkSpareItem.objects.create(
            outwork_issue=issue, item=self.item, quantity=Decimal('2'))
        issue.submit(self.user)
        self.assertEqual(issue.docstatus, OutworkEntryIssue.DocStatus.SUBMITTED)
        self.assertEqual(self._on_hand(), Decimal('10'))
