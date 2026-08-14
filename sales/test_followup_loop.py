"""Booking an appointment must move the enquiry it came from, and raise the
feedback form the follow-up call gets recorded against.

Three reference hooks, all recorded as DEVIATION until now:

  Sales Appoinment Booking :: before_submit / after_save
      `sales_enquiry_status_update` moves the originating enquiry out of its open
      state. Nothing in Django connected SalesAppointment to SalesEnquiry.status,
      so an enquiry with a booked appointment still read as untouched and stayed
      on the "nobody has called these people" list forever.

  Service Appoinment Booking :: before_submit / after_save
      `service_enquiry_status_update`, the same gap on the service side.

  Sales Enquiry Form :: before_submit
      `feedback_form_create` raises the form the follow-up call is written on.
      sales.SalesFeedback was only ever created by hand.

Together these are why DEVIATIONS.md describes the follow-up loop as "unwired end
to end": each document existed, and none of them told the next one anything.
"""
from datetime import date, datetime, timezone as dt_timezone

from django.test import TestCase

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from sales.models import SalesAppointment, SalesEnquiry, SalesFeedback
from service.models import ServiceAppointment, ServiceEnquiry


class SalesAppointmentAdvancesEnquiryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fuloop', email='fl@example.com', password='Test-Pass-123!')
        self.customer = Customer.objects.create(full_name='FL Cust', phone='9876521000')
        self.enquiry = SalesEnquiry.objects.create(
            customer=self.customer, status=SalesEnquiry.Status.OPEN)

    def _appointment(self):
        return SalesAppointment.objects.create(
            enquiry=self.enquiry,
            appointment_date=datetime(2026, 9, 1, 10, 0, tzinfo=dt_timezone.utc),
            purpose=SalesAppointment.Purpose.TEST_RIDE)

    def test_submitting_an_appointment_moves_the_enquiry_off_open(self):
        appointment = self._appointment()
        self.assertEqual(self.enquiry.status, SalesEnquiry.Status.OPEN)
        appointment.submit(self.user)
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, SalesEnquiry.Status.FOLLOW_UP)

    def test_it_does_not_drag_a_converted_enquiry_backwards(self):
        """A sale already closed is further along than "follow up". Moving it
        back would put a won customer onto the chase list."""
        self.enquiry.status = SalesEnquiry.Status.CONVERTED
        self.enquiry.save(update_fields=['status'])
        self._appointment().submit(self.user)
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, SalesEnquiry.Status.CONVERTED)

    def test_it_does_not_reopen_a_lost_enquiry(self):
        self.enquiry.status = SalesEnquiry.Status.LOST
        self.enquiry.save(update_fields=['status'])
        self._appointment().submit(self.user)
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, SalesEnquiry.Status.LOST)

    def test_submitting_raises_the_feedback_form_for_that_appointment(self):
        appointment = self._appointment()
        self.assertEqual(SalesFeedback.objects.count(), 0)
        appointment.submit(self.user)
        feedback = SalesFeedback.objects.get()
        self.assertEqual(feedback.enquiry, self.enquiry)
        self.assertEqual(feedback.appointment, appointment)

    def test_the_feedback_form_is_not_raised_twice(self):
        appointment = self._appointment()
        appointment.submit(self.user)
        appointment.cancel(self.user)
        appointment.docstatus = SalesAppointment.DocStatus.DRAFT
        appointment.save(update_fields=['docstatus'])
        appointment.submit(self.user)
        self.assertEqual(SalesFeedback.objects.filter(appointment=appointment).count(), 1)

    def test_two_appointments_each_get_their_own_feedback_form(self):
        """Two visits mean two conversations to record."""
        first = self._appointment()
        second = self._appointment()
        first.submit(self.user)
        second.submit(self.user)
        self.assertEqual(SalesFeedback.objects.count(), 2)


class ServiceAppointmentAdvancesEnquiryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='svcloop', email='sl@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='SL Cust', phone='9876521111')
        bike = BikeModel.objects.create(
            brand='SL', model_name='SL Model', ex_showroom_price=100)
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='SLCH9001')
        self.vehicle = CustomerVehicle.objects.create(
            customer=customer, vehicle=stock, registration_no='TN01SL9001')
        self.enquiry = ServiceEnquiry.objects.create(
            customer_vehicle=self.vehicle, status=ServiceEnquiry.Status.OPEN)

    def test_booking_an_appointment_schedules_the_enquiry(self):
        ServiceAppointment.objects.create(
            service_enquiry=self.enquiry,
            appointment_date=datetime(2026, 9, 2, 9, 30, tzinfo=dt_timezone.utc))
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, ServiceEnquiry.Status.SCHEDULED)

    def test_it_does_not_reopen_a_closed_enquiry(self):
        self.enquiry.status = ServiceEnquiry.Status.CLOSED
        self.enquiry.save(update_fields=['status'])
        ServiceAppointment.objects.create(
            service_enquiry=self.enquiry,
            appointment_date=datetime(2026, 9, 2, 9, 30, tzinfo=dt_timezone.utc))
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, ServiceEnquiry.Status.CLOSED)

    def test_editing_an_appointment_does_not_re_advance_the_enquiry(self):
        """Someone may have closed the enquiry after the booking. Re-saving the
        appointment must not quietly undo that."""
        appointment = ServiceAppointment.objects.create(
            service_enquiry=self.enquiry,
            appointment_date=datetime(2026, 9, 2, 9, 30, tzinfo=dt_timezone.utc))
        self.enquiry.status = ServiceEnquiry.Status.CLOSED
        self.enquiry.save(update_fields=['status'])
        appointment.appointment_date = datetime(2026, 9, 3, 9, 30, tzinfo=dt_timezone.utc)
        appointment.save()
        self.enquiry.refresh_from_db()
        self.assertEqual(self.enquiry.status, ServiceEnquiry.Status.CLOSED)
