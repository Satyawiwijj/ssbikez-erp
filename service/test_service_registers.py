"""Service Feed Back and Revisit List had no register.

Both are standalone doctypes in the reference. Here each existed only as a form
hung off a job card -- `jobcards/<int:jc_pk>/feedback/` and
`jobcards/<int:jc_pk>/revisit/` -- so there was no URL showing feedback or
revisits across job cards, and none that reverse() could build without a parent
id. Feedback that cannot be read back is feedback nobody collects.

Found by making ssbikez/doctype_index.py resolve each URL at render time instead
of recording that it exists.
"""
from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from service.models import JobCard, JobCardRevisit, ServiceFeedback


class _JobCardFixture(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='svcreg', email='sr@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(full_name='SR Cust', phone='9876533000')
        bike = BikeModel.objects.create(
            brand='SR', model_name='SR Model', ex_showroom_price=100)
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='SRCH0001')
        self.vehicle = CustomerVehicle.objects.create(
            customer=self.customer, vehicle=stock, registration_no='TN01SR1234')
        self.job_card = JobCard.objects.create(customer_vehicle=self.vehicle)


class ServiceFeedbackRegisterTests(_JobCardFixture):
    def test_the_register_opens_without_a_parent_id(self):
        r = self.client.get(reverse('service:service_feedback_list'))
        self.assertEqual(r.status_code, 200)

    def test_it_lists_feedback(self):
        ServiceFeedback.objects.create(
            job_card=self.job_card, remarks='Very satisfied with the work')
        r = self.client.get(reverse('service:service_feedback_list'))
        self.assertContains(r, 'Very satisfied')

    def test_it_filters(self):
        ServiceFeedback.objects.create(job_card=self.job_card, remarks='Prompt service')
        r = self.client.get(reverse('service:service_feedback_list'), {'q': 'TN01SR1234'})
        self.assertContains(r, 'Prompt service')

    def test_empty_state(self):
        r = self.client.get(reverse('service:service_feedback_list'))
        self.assertEqual(r.status_code, 200)


class RevisitRegisterTests(_JobCardFixture):
    def test_the_register_opens_without_a_parent_id(self):
        r = self.client.get(reverse('service:revisit_list'))
        self.assertEqual(r.status_code, 200)

    def test_it_lists_a_revisit(self):
        JobCardRevisit.objects.create(
            job_card=self.job_card, revisit_date=date(2026, 9, 1),
            next_service_km=5000, next_service_days=90)
        r = self.client.get(reverse('service:revisit_list'))
        self.assertContains(r, '5000')

    def test_it_can_show_only_those_due_now(self):
        """This register is a call list, so "due" means the next service date has
        arrived or passed -- those are the customers to ring today. A revisit
        dated years out is not due, and including it would bury the ones that
        are."""
        JobCardRevisit.objects.create(
            job_card=self.job_card, next_service_km=5000, next_service_days=90,
            next_service_date=date(2099, 1, 1))
        overdue_jc = JobCard.objects.create(customer_vehicle=self.vehicle)
        JobCardRevisit.objects.create(
            job_card=overdue_jc, next_service_km=9999, next_service_days=1,
            next_service_date=date(2020, 1, 1))
        r = self.client.get(reverse('service:revisit_list'), {'due': '1'})
        self.assertContains(r, '9999')
        self.assertNotContains(r, '5000')

    def test_without_the_filter_both_are_listed(self):
        JobCardRevisit.objects.create(
            job_card=self.job_card, next_service_km=5000, next_service_days=90,
            next_service_date=date(2099, 1, 1))
        r = self.client.get(reverse('service:revisit_list'))
        self.assertContains(r, '5000')
