"""A status change and its history row must land together or not at all.

Both SalesEnquiry.save() and ServiceEnquiry.save() exist to guarantee an audit
trail: DEVIATIONS.md records that before them, "once changed, the prior value
and when it changed were gone". Each does three writes:

    1. get_or_create the status master
    2. super().save()  -- the enquiry, carrying the NEW status
    3. create the history row recording old -> new

with no transaction around them. If step 3 fails, step 2 has already committed:
the status has moved and nothing records what it moved from. That is the exact
outcome the code was written to prevent, so the guarantee has to be atomic to
mean anything.

Per rules/database/TRANSACTIONS.md: any operation touching 2+ tables must be
wrapped in a transaction.
"""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock


class ServiceEnquiryStatusHistoryAtomicTests(TestCase):
    def setUp(self):
        bike = BikeModel.objects.create(
            brand='Hist', model_name='Hist Model', ex_showroom_price=Decimal('50000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='HISTCH001')
        customer = Customer.objects.create(full_name='Hist Cust', phone='9876566666')
        self.vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=stock)

    def test_status_change_rolls_back_when_its_history_row_fails(self):
        from service.models import ServiceEnquiry, ServiceEnquiryStatusHistory

        enquiry = ServiceEnquiry.objects.create(customer_vehicle=self.vehicle)
        original = enquiry.status
        new_status = next(
            c for c, _ in ServiceEnquiry._meta.get_field('status').choices
            if c != original)

        enquiry.status = new_status
        with patch.object(ServiceEnquiryStatusHistory.objects, 'create',
                          side_effect=RuntimeError('history write failed')):
            # Deliberately NOT wrapped in transaction.atomic() here. An earlier
            # version of this test did wrap it, and passed before the fix -- the
            # rollback came from the test's own block, not from the code. The
            # production path is a plain view calling save(), and
            # ATOMIC_REQUESTS is not enabled, so nothing wraps it for us.
            with self.assertRaises(RuntimeError):
                enquiry.save()

        enquiry.refresh_from_db()
        self.assertEqual(
            enquiry.status, original,
            'the status moved even though its history row was never written')
        self.assertEqual(ServiceEnquiryStatusHistory.objects.count(), 0)

    def test_a_normal_status_change_still_records_history(self):
        from service.models import ServiceEnquiry, ServiceEnquiryStatusHistory

        enquiry = ServiceEnquiry.objects.create(customer_vehicle=self.vehicle)
        original = enquiry.status
        new_status = next(
            c for c, _ in ServiceEnquiry._meta.get_field('status').choices
            if c != original)
        enquiry.status = new_status
        enquiry.save()

        history = ServiceEnquiryStatusHistory.objects.get(enquiry=enquiry)
        self.assertEqual(history.old_status, original)
        self.assertEqual(history.new_status, new_status)


class SalesEnquiryStatusHistoryAtomicTests(TestCase):
    def test_status_change_rolls_back_when_its_history_row_fails(self):
        from sales.models import SalesEnquiry, SalesEnquiryStatusHistory
        from sales.tests import _make_customer

        enquiry = SalesEnquiry.objects.create(customer=_make_customer('hist'))
        original = enquiry.status
        new_status = next(
            c for c, _ in SalesEnquiry._meta.get_field('status').choices
            if c != original)

        enquiry.status = new_status
        with patch.object(SalesEnquiryStatusHistory.objects, 'create',
                          side_effect=RuntimeError('history write failed')):
            # Deliberately NOT wrapped in transaction.atomic() here. An earlier
            # version of this test did wrap it, and passed before the fix -- the
            # rollback came from the test's own block, not from the code. The
            # production path is a plain view calling save(), and
            # ATOMIC_REQUESTS is not enabled, so nothing wraps it for us.
            with self.assertRaises(RuntimeError):
                enquiry.save()

        enquiry.refresh_from_db()
        self.assertEqual(
            enquiry.status, original,
            'the status moved even though its history row was never written')
