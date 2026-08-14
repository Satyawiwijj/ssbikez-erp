"""Delivering a vehicle must tell the service department about it.

The reference's New Vehicle Delivery Note.on_submit calls
`service_enquiry_list_insert`, which seeds the first-service follow-up list, and
its before_cancel calls `service_created_list_cancel`, which withdraws those
entries if the delivery is cancelled.

Django created `service.ServiceEnquiry` in exactly one place -- a CSV bulk-import
screen. Nothing connected a delivery to one, so a customer could take delivery of
a new vehicle and the service department would never learn of it. No error, no
missing screen; the follow-up call simply never happened.

Recorded in BEHAVIOUR_MATRIX as two DEVIATION rows (New Vehicle Delivery Note ::
on_submit and :: before_cancel) and in DEVIATIONS.md as "Delivery does not seed
the first-service follow-up list". The cancel half could not be built until the
create half existed -- there was nothing to cancel.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from sales.models import VehicleDelivery, VehicleSalesOrder
from service.models import ServiceEnquiry


class DeliverySeedsServiceEnquiryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='delsvc', email='ds@example.com', password='Test-Pass-123!')
        self.customer = Customer.objects.create(full_name='DS Cust', phone='9876522000')
        bike = BikeModel.objects.create(
            brand='DS', model_name='DS Model', ex_showroom_price=Decimal('80000'))
        self.stock = VehicleStock.objects.create(bike_model=bike, chassis_no='DSCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=self.stock,
            total_amount=Decimal('80000'), delivery_date=date(2026, 9, 1))
        self.delivery = VehicleDelivery.objects.create(
            sales_order=self.order, delivery_date=date(2026, 9, 5),
            total_amount=Decimal('0'))

    def test_submitting_a_delivery_opens_a_service_enquiry(self):
        self.assertEqual(ServiceEnquiry.objects.count(), 0)
        self.delivery.submit(self.user)
        enquiry = ServiceEnquiry.objects.get()
        self.assertEqual(enquiry.status, ServiceEnquiry.Status.OPEN)
        self.assertEqual(enquiry.customer_vehicle.customer, self.customer)
        self.assertEqual(enquiry.customer_vehicle.vehicle, self.stock)
        self.assertEqual(enquiry.source_delivery, self.delivery)

    def test_the_customer_vehicle_is_created_if_it_does_not_exist_yet(self):
        """The service enquiry hangs off a CustomerVehicle. Delivery is the
        moment that record should exist, and until now it was only created by a
        sales-order status change that a delivery does not perform."""
        self.assertEqual(CustomerVehicle.objects.count(), 0)
        self.delivery.submit(self.user)
        self.assertEqual(CustomerVehicle.objects.count(), 1)

    def test_an_existing_customer_vehicle_is_reused_not_duplicated(self):
        CustomerVehicle.objects.create(customer=self.customer, vehicle=self.stock)
        self.delivery.submit(self.user)
        self.assertEqual(CustomerVehicle.objects.count(), 1)

    def test_cancelling_the_delivery_closes_the_enquiry_it_opened(self):
        self.delivery.submit(self.user)
        enquiry = ServiceEnquiry.objects.get()
        self.delivery.cancel(self.user)
        enquiry.refresh_from_db()
        self.assertEqual(enquiry.status, ServiceEnquiry.Status.CLOSED)

    def test_cancelling_does_not_touch_an_enquiry_someone_else_raised(self):
        """Only the entries this delivery created are withdrawn. A walk-in
        enquiry for the same vehicle is somebody's real work."""
        self.delivery.submit(self.user)
        vehicle = CustomerVehicle.objects.get()
        walk_in = ServiceEnquiry.objects.create(
            customer_vehicle=vehicle, issue_description='Brake noise, walk-in')
        self.delivery.cancel(self.user)
        walk_in.refresh_from_db()
        self.assertEqual(walk_in.status, ServiceEnquiry.Status.OPEN)

    def test_a_second_submit_does_not_raise_a_duplicate_enquiry(self):
        """Amending re-submits. One delivery means one first-service call."""
        self.delivery.submit(self.user)
        self.delivery.cancel(self.user)
        self.delivery.docstatus = VehicleDelivery.DocStatus.DRAFT
        self.delivery.save(update_fields=['docstatus'])
        self.delivery.submit(self.user)
        self.assertEqual(
            ServiceEnquiry.objects.filter(source_delivery=self.delivery).count(), 1)

    def test_the_enquiry_is_reopened_when_a_cancelled_delivery_is_submitted_again(self):
        self.delivery.submit(self.user)
        self.delivery.cancel(self.user)
        self.delivery.docstatus = VehicleDelivery.DocStatus.DRAFT
        self.delivery.save(update_fields=['docstatus'])
        self.delivery.submit(self.user)
        enquiry = ServiceEnquiry.objects.get(source_delivery=self.delivery)
        self.assertEqual(enquiry.status, ServiceEnquiry.Status.OPEN)

    def test_a_delivery_with_no_vehicle_on_its_order_does_not_crash(self):
        """Defensive: the order's vehicle is nullable, and a delivery must not
        fail to submit because the follow-up list could not be seeded."""
        order = VehicleSalesOrder.objects.create(
            customer=self.customer, total_amount=Decimal('0'),
            delivery_date=date(2026, 9, 1))
        delivery = VehicleDelivery.objects.create(
            sales_order=order, delivery_date=date(2026, 9, 5), total_amount=Decimal('0'))
        delivery.submit(self.user)          # must not raise
        self.assertEqual(delivery.docstatus, VehicleDelivery.DocStatus.SUBMITTED)
        self.assertEqual(ServiceEnquiry.objects.filter(source_delivery=delivery).count(), 0)
