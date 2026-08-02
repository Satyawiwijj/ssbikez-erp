"""Behaviour parity Phase 3u (2026-08-02): the approval that approved nothing.

Phase 3k gated a job card's phone-number change and Phase 3m added the
collision check against other customers. `service.JobCardUpdateApproval` exists
to approve that change and records old and new phone plus the new address --
and **nothing applied it**. Grep found the model in its own module, its form,
its admin and one test, and nowhere else.

So the workflow was: request a change, have it validated, record an approval,
and never update the customer. The reference calls `permission_approve_jobcard`
on submit to do exactly that.

Fourth instance of the same failure mode this session -- two halves of a flow
that were never joined -- and the first where one of the halves was something
this audit built.
"""
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer


def _user(s):
    return User.objects.create_user(username=f'g3u_{s}', email=f'g3u{s}@example.com',
                                    password='Test-Pass-123!')


def _job_card(tag, phone='9876500001', address='Old Street'):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3U{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3U {tag}', phone=phone,
                                         address=address),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3U{tag}'))
    return JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'))


class ApprovalAppliesTheChangeTests(TestCase):
    def _approval(self, tag, **kw):
        from service.models import JobCardUpdateApproval
        jc = _job_card(tag)
        self.customer = jc.customer_vehicle.customer
        return JobCardUpdateApproval.objects.create(job_card=jc, **kw)

    def test_submitting_applies_the_new_phone_number(self):
        appr = self._approval('1', old_phone_number='9876500001',
                              new_phone_number='9811111111')
        appr.submit(_user('a1'))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, '9811111111')

    def test_submitting_applies_the_new_address(self):
        appr = self._approval('2', address_line_1='12 New Road', city='Chennai',
                              state='Tamil Nadu', pincode='600001')
        appr.submit(_user('a2'))
        self.customer.refresh_from_db()
        self.assertIn('12 New Road', self.customer.address)
        self.assertIn('600001', self.customer.address)

    def test_an_approval_with_neither_leaves_the_customer_alone(self):
        appr = self._approval('3')
        before = self.customer.phone
        appr.submit(_user('a3'))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, before)

    def test_a_draft_approval_changes_nothing(self):
        """The approval has to be submitted -- recording a request is not
        approving it."""
        self._approval('4', new_phone_number='9822222222')
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, '9876500001')

    def test_the_new_number_cannot_collide_with_another_customer(self):
        Customer.objects.create(full_name='G3U Incumbent', phone='9833333333')
        appr = self._approval('5', new_phone_number='9833333333')
        with self.assertRaises(ValueError) as ctx:
            appr.submit(_user('a5'))
        self.assertIn('already', str(ctx.exception).lower())
