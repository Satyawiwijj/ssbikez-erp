"""
Regression tests for the ownership-check gaps found in service module views
during the ownership-consistency audit rounds: quick-action "side door"
views (jobcard_status_update) and a legacy child-record's own
update/delete views (labor_charge_update/_delete) that mutate data tied to
a JobCard without going through the JobCard's own protected edit view.
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from service.models import JobCard, LaborCharge


def _make_job_card(advisor, suffix=''):
    customer = Customer.objects.create(full_name=f'Svc Customer{suffix}', phone=f'600000000{suffix or "0"}')
    bike_model = BikeModel.objects.create(brand='TVS', model_name=f'Jupiter{suffix}', ex_showroom_price=Decimal('90000'))
    vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no=f'SVCCH{suffix or "0"}')
    customer_vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=vehicle)
    return JobCard.objects.create(customer_vehicle=customer_vehicle, service_advisor=advisor)


class JobCardStatusUpdateOwnershipTests(TestCase):
    """jobcard_status_update is a quick-action side door onto JobCard -- it
    must enforce the same ownership check as the main edit view, not let any
    authorized service-namespace user change a colleague's job card status."""

    @classmethod
    def setUpTestData(cls):
        advisor_role, _ = Role.objects.get_or_create(role_name='Service Advisor')
        cls.owner = User.objects.create_user(
            username='svc_owner', email='svcowner@example.com', password='Test-Pass-123!', role=advisor_role,
        )
        cls.other = User.objects.create_user(
            username='svc_other', email='svcother@example.com', password='Test-Pass-123!', role=advisor_role,
        )

    def test_non_owner_cannot_change_status(self):
        job_card = _make_job_card(self.owner, '1')
        self.client.force_login(self.other)
        response = self.client.post(
            reverse('service:jobcard_status_update', args=[job_card.pk]),
            {'service_status': JobCard.ServiceStatus.IN_BAY},
        )
        self.assertEqual(response.status_code, 403)
        job_card.refresh_from_db()
        self.assertEqual(job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_owner_can_change_status(self):
        job_card = _make_job_card(self.owner, '2')
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('service:jobcard_status_update', args=[job_card.pk]),
            {'service_status': JobCard.ServiceStatus.IN_BAY},
        )
        self.assertEqual(response.status_code, 302)
        job_card.refresh_from_db()
        self.assertEqual(job_card.service_status, JobCard.ServiceStatus.IN_BAY)

    def test_skipping_stages_still_succeeds_but_is_flagged_in_the_warning_message(self):
        # Delivery report open item: this "quick action" view is a
        # deliberate, tested escape hatch (the test above expects a
        # multi-stage jump to succeed) -- blocking skip-ahead moves would
        # break intended flexibility. The real gap was that skipping stages
        # left no record that a stage was skipped rather than genuinely
        # completed. Fix surfaces it in the response instead of blocking it.
        job_card = _make_job_card(self.owner, '2b')
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('service:jobcard_status_update', args=[job_card.pk]),
            {'service_status': JobCard.ServiceStatus.IN_PROGRESS},
            follow=True,
        )
        job_card.refresh_from_db()
        self.assertEqual(job_card.service_status, JobCard.ServiceStatus.IN_PROGRESS)
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('skipped' in m.lower() for m in messages))
        self.assertTrue(any('Water Wash' in m and 'In Bay' in m for m in messages))

    def test_single_step_advance_gets_the_plain_success_message_not_a_skip_warning(self):
        job_card = _make_job_card(self.owner, '2c')
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('service:jobcard_status_update', args=[job_card.pk]),
            {'service_status': JobCard.ServiceStatus.WATER_WASH},
            follow=True,
        )
        messages = [str(m) for m in response.context['messages']]
        self.assertTrue(any('Status updated' in m for m in messages))
        self.assertFalse(any('skipped' in m.lower() for m in messages))


class LaborChargeOwnershipTests(TestCase):
    """LaborCharge's own update/delete views, checked via the parent
    JobCard's service_advisor -- same ownership convention as everywhere
    else, closing a gap that used to let any service user edit/delete a
    colleague's labor-charge line."""

    @classmethod
    def setUpTestData(cls):
        advisor_role, _ = Role.objects.get_or_create(role_name='Service Advisor')
        cls.owner = User.objects.create_user(
            username='lc_owner', email='lcowner@example.com', password='Test-Pass-123!', role=advisor_role,
        )
        cls.other = User.objects.create_user(
            username='lc_other', email='lcother@example.com', password='Test-Pass-123!', role=advisor_role,
        )

    def test_non_owner_cannot_update(self):
        job_card = _make_job_card(self.owner, '3')
        charge = LaborCharge.objects.create(job_card=job_card, service_name='Oil Change', labor_cost=Decimal('200'))
        self.client.force_login(self.other)
        response = self.client.post(
            reverse('service:labor_charge_update', args=[charge.pk]),
            {'service_name': 'Tampered', 'labor_cost': '9999'},
        )
        self.assertEqual(response.status_code, 403)
        charge.refresh_from_db()
        self.assertEqual(charge.service_name, 'Oil Change')

    def test_non_owner_cannot_delete(self):
        job_card = _make_job_card(self.owner, '4')
        charge = LaborCharge.objects.create(job_card=job_card, service_name='Chain Lube', labor_cost=Decimal('100'))
        self.client.force_login(self.other)
        response = self.client.post(reverse('service:labor_charge_delete', args=[charge.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(LaborCharge.objects.filter(pk=charge.pk).exists())

    def test_owner_can_update_and_delete(self):
        job_card = _make_job_card(self.owner, '5')
        charge = LaborCharge.objects.create(job_card=job_card, service_name='Brake Pad', labor_cost=Decimal('300'))
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('service:labor_charge_update', args=[charge.pk]),
            {'job_card': job_card.pk, 'service_name': 'Brake Pad Replacement', 'labor_cost': '350'},
        )
        self.assertEqual(response.status_code, 302)
        charge.refresh_from_db()
        self.assertEqual(charge.service_name, 'Brake Pad Replacement')

        response = self.client.post(reverse('service:labor_charge_delete', args=[charge.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(LaborCharge.objects.filter(pk=charge.pk).exists())


from django.test import TestCase as _TestCase
from django.urls import reverse as _reverse

from service.models import JobCard as _JobCard


def _checklist_management_forms():
    payload = {}
    for prefix in ('complaints', 'observations', 'engine', 'lights', 'chasis'):
        payload.update({
            f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
            f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
        })
    return payload


class ServiceFeedbackTests(TestCase):
    """DEVIATIONS.md: nothing in the Django service app captured post-job-card
    customer satisfaction at all -- this feature didn't exist."""

    def setUp(self):
        from masters.models import ServiceFeedbackQuestion
        role, _ = Role.objects.get_or_create(role_name='Service Advisor')
        self.user = User.objects.create_user(username='fb_admin', email='fbadmin@example.com', password='Test-Pass-123!', role=role)
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'FB1')
        self.q_rating = ServiceFeedbackQuestion.objects.create(
            question_text='How satisfied were you overall?', question_type='rating', display_order=1,
        )
        self.q_yesno = ServiceFeedbackQuestion.objects.create(
            question_text='Was the vehicle delivered on time?', question_type='yes_no', display_order=2,
        )

    def test_create_feedback_with_responses(self):
        response = self.client.post(reverse('service:service_feedback_create', args=[self.job_card.pk]), {
            f'question_{self.q_rating.pk}': '4',
            f'question_{self.q_yesno.pk}': 'yes',
            'remarks': 'Overall a good experience.',
        })
        self.assertEqual(response.status_code, 302)

        from service.models import ServiceFeedback
        feedback = ServiceFeedback.objects.get(job_card=self.job_card)
        self.assertEqual(feedback.remarks, 'Overall a good experience.')
        self.assertEqual(feedback.responses.get(question=self.q_rating).answer_rating, 4)
        self.assertTrue(feedback.responses.get(question=self.q_yesno).answer_yes_no)

    def test_a_job_card_can_only_have_one_feedback(self):
        from service.models import ServiceFeedback
        ServiceFeedback.objects.create(job_card=self.job_card, submitted_by=self.user)

        response = self.client.post(reverse('service:service_feedback_create', args=[self.job_card.pk]), {
            f'question_{self.q_rating.pk}': '5',
            f'question_{self.q_yesno.pk}': 'no',
        })
        # Redirects straight to the existing feedback's detail instead of creating a second.
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ServiceFeedback.objects.filter(job_card=self.job_card).count(), 1)

    def test_rating_out_of_range_is_rejected(self):
        response = self.client.post(reverse('service:service_feedback_create', args=[self.job_card.pk]), {
            f'question_{self.q_rating.pk}': '9',
            f'question_{self.q_yesno.pk}': 'yes',
        })
        self.assertEqual(response.status_code, 200)
        from service.models import ServiceFeedback
        self.assertFalse(ServiceFeedback.objects.filter(job_card=self.job_card).exists())


class ServiceEnquiryStatusHistoryTests(TestCase):
    """DEVIATIONS.md: reference logs every status change with a date and
    remarks; Django's status field had no change history -- once changed,
    the prior value and when it changed were gone."""

    def setUp(self):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, Customer, VehicleStock
        customer = Customer.objects.create(full_name='Enquiry History Customer', phone='7000000010')
        bike_model = BikeModel.objects.create(brand='TVS', model_name='Enquiry Model', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='ENQHISTCH0001')
        self.customer_vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=vehicle)

    def test_status_change_is_logged(self):
        from service.models import ServiceEnquiry

        enquiry = ServiceEnquiry.objects.create(customer_vehicle=self.customer_vehicle, status=ServiceEnquiry.Status.OPEN)
        self.assertEqual(enquiry.status_history.count(), 0)

        enquiry.status = ServiceEnquiry.Status.SCHEDULED
        enquiry.save()
        self.assertEqual(enquiry.status_history.count(), 1)
        entry = enquiry.status_history.first()
        self.assertEqual(entry.old_status, ServiceEnquiry.Status.OPEN)
        self.assertEqual(entry.new_status, ServiceEnquiry.Status.SCHEDULED)

        enquiry.status = ServiceEnquiry.Status.CLOSED
        enquiry.save()
        self.assertEqual(enquiry.status_history.count(), 2)

    def test_saving_without_a_status_change_does_not_log(self):
        from service.models import ServiceEnquiry

        enquiry = ServiceEnquiry.objects.create(customer_vehicle=self.customer_vehicle, status=ServiceEnquiry.Status.OPEN)
        enquiry.issue_description = 'Updated description, same status'
        enquiry.save()
        self.assertEqual(enquiry.status_history.count(), 0)

    def test_service_invoice_tier9b_fields_round_trip(self):
        # Tier 9b main-nav findings: Service Invoice snapshot/payment/claim
        # fields the reference stores directly, previously entirely absent
        # from service.ServiceInvoice. docs/audit/TIER9B_MAIN_NAV_FINDINGS.md.
        from accounts.models import Branch, User
        from masters.models import Account
        from service.models import ServiceInvoice, ServiceInvoicePayment
        advisor = User.objects.create_user(username='sinv_advisor', email='sinvadvisor@example.com', password='Test-Pass-123!')
        job_card = _make_job_card(advisor, suffix='SINV9B')
        branch = Branch.objects.create(branch_name='SINV9B Branch')
        account = Account.objects.create(name='SINV9B Account')
        invoice = ServiceInvoice.objects.create(
            job_card=job_card, branch=branch, gst_category='Registered Regular',
            customer_gstin='29ABCDE1234F1Z5', party_name='SINV9B Customer',
            vehicle_no='TN01AB1234', spares_warranty=True,
            payment_mode='bank', to_account=account, reference_no='REF-9B',
            insurance_claim_amount=Decimal('1000'), warranty_claim_amount=Decimal('500'),
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.branch, branch)
        self.assertEqual(invoice.customer_gstin, '29ABCDE1234F1Z5')
        self.assertTrue(invoice.spares_warranty)
        self.assertEqual(invoice.insurance_claim_amount, Decimal('1000'))

        payment = ServiceInvoicePayment.objects.create(
            invoice=invoice, payment_mode='cash', amount=Decimal('2000'), to_account=account,
        )
        self.assertEqual(invoice.service_invoice_payments.count(), 1)
        self.assertEqual(payment.amount, Decimal('2000'))

    def test_status_master_is_auto_synced(self):
        # DEVIATIONS.md: reference resolves status against a configurable
        # master, not a fixed enum -- status_master is kept in sync
        # additively, without touching the fixed `status` field every
        # existing view/template comparison relies on.
        from masters.models import ServiceEnquiryStatusMaster
        from service.models import ServiceEnquiry

        enquiry = ServiceEnquiry.objects.create(customer_vehicle=self.customer_vehicle, status=ServiceEnquiry.Status.OPEN)
        self.assertEqual(enquiry.status_master.status_name, 'Open')

        enquiry.status = ServiceEnquiry.Status.SCHEDULED
        enquiry.save()
        enquiry.refresh_from_db()
        self.assertEqual(enquiry.status_master.status_name, 'Scheduled')
        self.assertEqual(ServiceEnquiryStatusMaster.objects.filter(status_name='Open').count(), 1)


class ServiceAppointmentTypeLinkTests(TestCase):
    """DEVIATIONS.md: reference's service_type is a Link to a Service Types
    master; Django's was a fixed TextChoices enum. Also covers
    appointment_cancel_reason, previously missing entirely."""

    def setUp(self):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, Customer, VehicleStock
        from service.models import ServiceEnquiry
        customer = Customer.objects.create(full_name='Appt Type Customer', phone='7000000001')
        bike_model = BikeModel.objects.create(brand='Honda', model_name='Appt Model', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='APPTCH0001')
        customer_vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=vehicle)
        self.enquiry = ServiceEnquiry.objects.create(customer_vehicle=customer_vehicle)

    def test_service_type_links_to_the_master(self):
        from masters.models import ServiceTypeMaster
        from service.models import ServiceAppointment
        from django.utils import timezone

        stype = ServiceTypeMaster.objects.get(name='Free Service')
        appt = ServiceAppointment.objects.create(
            service_enquiry=self.enquiry, appointment_date=timezone.now(), service_type=stype,
        )
        appt.refresh_from_db()
        self.assertEqual(appt.service_type.name, 'Free Service')

    def test_cancel_reason_round_trips(self):
        from service.models import ServiceAppointment
        from django.utils import timezone

        appt = ServiceAppointment.objects.create(
            service_enquiry=self.enquiry, appointment_date=timezone.now(),
            is_cancelled_postponed=True, appointment_cancel_reason='Customer rescheduled to next week',
        )
        appt.refresh_from_db()
        self.assertEqual(appt.appointment_cancel_reason, 'Customer rescheduled to next week')


class JobCardCRUDTests(TestCase):

    def setUp(self):
        advisor_role, _ = Role.objects.get_or_create(role_name='Service Advisor')
        self.user = User.objects.create_user(username='jc_admin', email='jcadmin@example.com', password='Test-Pass-123!', role=advisor_role)
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'CRUD1')

    def test_create_with_no_checklist_rows(self):
        payload = {
            'customer_vehicle': self.job_card.customer_vehicle_id, 'service_status': JobCard.ServiceStatus.PENDING,
            'service_type': JobCard.ServiceType.GENERAL, 'odometer_reading': '15000',
            'floor_supervisor': self.user.pk, 'opening_time': '09:00', 'closing_time': '18:00',
        }
        payload.update(_checklist_management_forms())
        response = self.client.post(_reverse('service:jobcard_create'), payload)
        self.assertEqual(response.status_code, 302)

    def test_create_without_service_type_km_supervisor_or_times_is_rejected(self):
        # DEVIATIONS.md: reference makes service/km/super_visor/opening_time/
        # closing_time all mandatory on Job Card Creation; Django allowed all
        # five to be left blank.
        payload = {
            'customer_vehicle': self.job_card.customer_vehicle_id, 'service_status': JobCard.ServiceStatus.PENDING,
        }
        payload.update(_checklist_management_forms())
        response = self.client.post(_reverse('service:jobcard_create'), payload)
        self.assertEqual(response.status_code, 200)
        for field in ('service_type', 'odometer_reading', 'floor_supervisor', 'opening_time', 'closing_time'):
            self.assertFormError(response.context['form'], field, 'This field is required.')

    def test_detail_and_list_render(self):
        response = self.client.get(_reverse('service:jobcard_detail', args=[self.job_card.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.get(_reverse('service:jobcard_list'))
        self.assertEqual(response.status_code, 200)


from service.models import WarrantyClaim as _WarrantyClaim, WaterWashDone as _WaterWashDone


class WaterWashDoneCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='ww_admin', email='wwadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'WW1')

    def test_create_then_detail_then_submit(self):
        response = self.client.post(reverse('service:water_wash_create'), {'job_card': self.job_card.pk})
        self.assertEqual(response.status_code, 302)
        ww = _WaterWashDone.objects.get(job_card=self.job_card)

        response = self.client.get(reverse('service:water_wash_detail', args=[ww.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse('service:water_wash_submit', args=[ww.pk]))
        self.assertEqual(response.status_code, 302)
        ww.refresh_from_db()
        self.assertEqual(ww.docstatus, 1)


class WarrantyClaimCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='wc_admin', email='wcadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'WC1')

    def test_create_then_list(self):
        response = self.client.post(reverse('service:warranty_claim_create'), {
            'job_card': self.job_card.pk, 'description': 'Engine noise under warranty',
            'claimed_amount': '5000', 'approved_amount': '0', 'status': 'submitted',
        })
        self.assertEqual(response.status_code, 302)
        claim = _WarrantyClaim.objects.get(job_card=self.job_card)
        self.assertTrue(claim.claim_number)

        response = self.client.get(reverse('service:warranty_claim_list'))
        self.assertEqual(response.status_code, 200)


class BayInCreationCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='bayin_admin', email='bayinadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'BAYIN1')
        # Bay In requires the Job Card to have already completed Water Wash
        # (see JobCardStageOrderEnforcementTests / service.models.check_stage_order).
        self.job_card.service_status = JobCard.ServiceStatus.WATER_WASH
        self.job_card.save(update_fields=['service_status'])

    def test_create(self):
        response = self.client.post(reverse('service:bay_in_create'), {
            'job_card': self.job_card.pk, 'date_time': '2020-01-01T10:00',
        })
        self.assertEqual(response.status_code, 302)


class FinalInspectionCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='fi_admin', email='fiadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'FI1')
        # Final Inspection requires the Job Card to have already completed
        # Outwork (see JobCardStageOrderEnforcementTests / check_stage_order).
        self.job_card.service_status = JobCard.ServiceStatus.OUTWORK
        self.job_card.save(update_fields=['service_status'])

    def test_create(self):
        response = self.client.post(reverse('service:final_inspection_create'), {
            'job_card': self.job_card.pk, 'final_inspection_remarks': 'All checks OK',
        })
        self.assertEqual(response.status_code, 302)


class OutworkEntryIssueCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='oei_admin', email='oeiadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'OEI1')
        # Outwork Entry Issue requires the Job Card to have already completed
        # Bay Out (In Progress) (see JobCardStageOrderEnforcementTests /
        # check_stage_order).
        self.job_card.service_status = JobCard.ServiceStatus.IN_PROGRESS
        self.job_card.save(update_fields=['service_status'])
        from masters.models import Supplier
        self.vendor = Supplier.objects.create(supplier_name='Outwork Vendor Co')

    def test_create_with_no_child_rows(self):
        payload = {'job_card': self.job_card.pk, 'vendor_name': self.vendor.pk}
        for prefix in ('work', 'spares'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('service:outwork_issue_create'), payload)
        self.assertEqual(response.status_code, 302)


class LaborChargesAlterationCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='lca_admin', email='lcaadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'LCA1')

    def test_create_with_no_child_rows(self):
        payload = {'job_card': self.job_card.pk}
        for prefix in ('labor', 'spares'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('service:labor_alteration_create'), payload)
        self.assertEqual(response.status_code, 302)


class ServiceInvoiceCreateStatusGateTests(TestCase):
    """The reference pipeline (Pending -> Water Wash -> In Bay -> In Progress
    -> Outwork -> Final Inspection -> Ready -> Invoiced) is meaningless if a
    Service Invoice can be raised on a Job Card that never reached Ready --
    it means every earlier gate (water wash, bay work, final inspection) is
    purely cosmetic and can be bypassed by billing staff on day one."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='sinv_admin', email='sinvadmin@example.com', password='Test-Pass-123!'
        )
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'SINV1')

    def test_cannot_create_invoice_before_ready(self):
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)
        response = self.client.post(reverse('service:service_invoice_create'), {
            'job_card': self.job_card.pk, 'discount_amount': '0', 'status': 'draft',
        })
        self.assertEqual(response.status_code, 302)
        from service.models import ServiceInvoice
        self.assertFalse(ServiceInvoice.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_can_create_invoice_once_ready(self):
        self.job_card.service_status = JobCard.ServiceStatus.READY
        self.job_card.save(update_fields=['service_status'])
        response = self.client.post(reverse('service:service_invoice_create'), {
            'job_card': self.job_card.pk, 'discount_amount': '0', 'status': 'draft',
        })
        self.assertEqual(response.status_code, 302)
        from service.models import ServiceInvoice
        self.assertTrue(ServiceInvoice.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.INVOICED)


class JobCardStageOrderEnforcementTests(TestCase):
    """The workshop pipeline (Pending -> Water Wash -> In Bay -> In Progress
    -> Outwork -> Final Inspection -> Ready -> Invoiced) is meaningless if a
    later stage document can be created before the Job Card has actually
    reached the required predecessor status -- every earlier gate would be
    purely cosmetic and skippable. Each stage-create view must reject the
    submission (and must NOT create the document or advance the status) when
    the Job Card hasn't reached the required minimum prior status."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='stage_order_admin', email='stageorder@example.com', password='Test-Pass-123!'
        )
        self.client.force_login(self.user)
        self.job_card = _make_job_card(self.user, 'STGORD1')

    def test_bay_out_creation_rejected_before_bay_in(self):
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)
        from service.models import BayOutCreation
        response = self.client.post(reverse('service:bay_out_create'), {
            'job_card': self.job_card.pk,
            'vehicle_code': 'VC-1',
            'remarks': 'test remarks',
            'date_time': '2024-01-01 10:00:00',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(BayOutCreation.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_bay_in_creation_rejected_before_water_wash(self):
        from service.models import BayInCreation
        response = self.client.post(reverse('service:bay_in_create'), {
            'job_card': self.job_card.pk,
            'vehicle_code': 'VC-1',
            'register_no': 'REG-1',
            'date_time': '2024-01-01 10:00:00',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(BayInCreation.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_final_inspection_creation_rejected_before_outwork(self):
        from service.models import FinalInspection
        response = self.client.post(reverse('service:final_inspection_create'), {
            'job_card': self.job_card.pk, 'final_inspection_remarks': 'All checks OK',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FinalInspection.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_outwork_issue_creation_rejected_before_in_progress(self):
        from masters.models import Supplier
        from service.models import OutworkEntryIssue
        vendor = Supplier.objects.create(supplier_name='Outwork Vendor Co')
        payload = {'job_card': self.job_card.pk, 'vendor_name': vendor.pk}
        for prefix in ('work', 'spares'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('service:outwork_issue_create'), payload)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(OutworkEntryIssue.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)

    def test_outwork_return_creation_rejected_before_outwork(self):
        from masters.models import Supplier
        from service.models import OutworkEntryIssue, OutworkEntryReturn
        vendor = Supplier.objects.create(supplier_name='Outwork Vendor Co 2')
        issue = OutworkEntryIssue.objects.create(job_card=self.job_card, vendor_name=vendor)
        payload = {
            'outwork_issue': issue.pk, 'job_card': self.job_card.pk, 'payment_type': 'cash',
            'actual_amount': '0', 'billing_amount': '0', 'vendor_spares_amount': '0', 'pending_amount': '0',
        }
        for prefix in ('details', 'spares'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('service:outwork_return_create'), payload)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(OutworkEntryReturn.objects.filter(job_card=self.job_card).exists())
        self.job_card.refresh_from_db()
        self.assertEqual(self.job_card.service_status, JobCard.ServiceStatus.PENDING)


class Tier9RemainingBatch4ServiceTests(TestCase):
    """Tier 9 deep-parity-walk build-out: LabourWorkVehicleChild + ServiceCustomer
    (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md)."""

    def test_labour_work_vehicle_child(self):
        from customers.models import BikeModel, VehicleStock
        from service.models import LabourWorkVehicleChild
        bike_model = BikeModel.objects.create(brand='LWVC Brand', model_name='LWVC Model', ex_showroom_price=Decimal('75000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='LWVCCH0001')
        obj = LabourWorkVehicleChild.objects.create(vehicle=vehicle)
        self.assertEqual(obj.vehicle, vehicle)

    def test_service_customer(self):
        from customers.models import BikeModel
        from service.models import ServiceCustomer
        bike_model = BikeModel.objects.create(brand='SC Brand', model_name='SC Model', ex_showroom_price=Decimal('60000'))
        obj = ServiceCustomer.objects.create(
            customer_name='SC Test Customer', vehicle_code=bike_model, color='Red', chasis_no='SCCH0001',
            address_line_1='1 Main St', address_line_2='Area', city='Coimbatore', state='Tamil Nadu',
            pincode='641001', phone_no='9876543210',
        )
        self.assertEqual(str(obj), 'SC Test Customer — SCCH0001')


class InsuranceClaimAndEstimationTier9bTests(TestCase):
    """Tier 9b main-nav findings: InsuranceClaim/InsuranceEstimation gained
    a Submittable lifecycle + real reference workflow fields
    (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def setUp(self):
        self.advisor = User.objects.create_user(username='ins9b_advisor', email='ins9badvisor@example.com', password='Test-Pass-123!')
        self.job_card = _make_job_card(self.advisor, suffix='INS9B')

    def test_insurance_estimation_submit_and_reference_fields(self):
        from service.models import InsuranceEstimation
        estimation = InsuranceEstimation.objects.create(
            job_card=self.job_card, insurance_company='Bajaj Allianz',
            service_start=InsuranceEstimation.ServiceStart.YES,
            service_based_on='insurance', insurance_status=InsuranceEstimation.InsuranceStatus.APPROVED,
        )
        estimation.submit(self.advisor)
        self.assertEqual(estimation.docstatus, InsuranceEstimation.DocStatus.SUBMITTED)
        self.assertEqual(estimation.service_based_on, 'insurance')

    def test_insurance_claim_submit_and_settlement_fields(self):
        from datetime import date

        from accounts.models import Branch
        from masters.models import Account
        from service.models import InsuranceClaim
        branch = Branch.objects.create(branch_name='INS9B Branch')
        claim = InsuranceClaim.objects.create(
            job_card=self.job_card, claim_number='IC-9B-001', insurance_company='Bajaj Allianz',
            policy_number='POL-9B-001', claim_amount=Decimal('5000'), branch=branch,
            is_cashless=True, insurance_sanction_amount=Decimal('4500'),
            credit_to_dealership=True, credit_to_customer=False,
            # Reference gates submit on the settlement details being present
            # (Insurance Claim.before_submit) -- supplied here so this test
            # exercises a claim the reference would actually accept.
            insurance_amount_credited_account=Account.objects.create(name='INS9B Credit'),
            insurance_credit_amount=Decimal('4500'),
            ref_no='INS9B-REF', ref_date=date(2026, 8, 1),
        )
        claim.submit(self.advisor)
        self.assertEqual(claim.docstatus, InsuranceClaim.DocStatus.SUBMITTED)
        self.assertTrue(claim.is_cashless)
        self.assertEqual(claim.insurance_sanction_amount, Decimal('4500'))


class FinalInspectionTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: Final Inspection's out_work_remarks +
    total fields (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from accounts.models import User
        from service.models import FinalInspection
        advisor = User.objects.create_user(username='fi9b_advisor', email='fi9badvisor@example.com', password='Test-Pass-123!')
        job_card = _make_job_card(advisor, suffix='FI9B')
        inspection = FinalInspection.objects.create(
            job_card=job_card, final_inspection_remarks='All clear',
            out_work_remarks='Painted at vendor', spares_total_amount=Decimal('500'),
            labour_total_amount=Decimal('300'), outwork_total_amount=Decimal('200'),
        )
        inspection.refresh_from_db()
        self.assertEqual(inspection.out_work_remarks, 'Painted at vendor')
        self.assertEqual(inspection.spares_total_amount, Decimal('500'))
        self.assertEqual(inspection.outwork_total_amount, Decimal('200'))


class OutworkEntryReturnTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: Outwork Entry Return's real field gaps
    against service.OutworkEntryReturn -- no payment-execution or billing
    fields at all despite the reference's full shape
    (reference_erp_spec/24_Creation.md:6186-6222,
    docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from masters.models import Account, ModeOfPayment, Supplier
        from service.models import OutworkEntryIssue, OutworkEntryReturn

        advisor = User.objects.create_user(username='owr9b_advisor', email='owr9badvisor@example.com', password='Test-Pass-123!')
        job_card = _make_job_card(advisor, suffix='OWR9B')
        vendor = Supplier.objects.create(supplier_name='OWR9B Vendor')
        issue = OutworkEntryIssue.objects.create(job_card=job_card, vendor_name=vendor)
        mode, _ = ModeOfPayment.objects.get_or_create(name='Cash')
        account = Account.objects.get(name='Cash')

        outwork_return = OutworkEntryReturn.objects.create(
            outwork_issue=issue, job_card=job_card, payment_type=OutworkEntryReturn.PaymentType.CASH,
            entry_date='2026-08-01', invoice_no='INV-OWR-001', pay_mode=mode, cash_account=account,
            spares_total_amount=Decimal('400'), labour_total_amount=Decimal('250'),
            vendor_used_spares='2x brake pads', discount=Decimal('50'), updated_total=Decimal('600'),
            payment_status='paid', actual_amount=Decimal('0'), billing_amount=Decimal('0'),
        )
        outwork_return.refresh_from_db()
        self.assertEqual(outwork_return.entry_date.isoformat(), '2026-08-01')
        self.assertEqual(outwork_return.invoice_no, 'INV-OWR-001')
        self.assertEqual(outwork_return.pay_mode, mode)
        self.assertEqual(outwork_return.cash_account, account)
        self.assertEqual(outwork_return.spares_total_amount, Decimal('400'))
        self.assertEqual(outwork_return.labour_total_amount, Decimal('250'))
        self.assertEqual(outwork_return.vendor_used_spares, '2x brake pads')
        self.assertEqual(outwork_return.discount, Decimal('50'))
        self.assertEqual(outwork_return.updated_total, Decimal('600'))
        self.assertEqual(outwork_return.payment_status, 'paid')


class InspayCreationTests(TestCase):
    """Tier 9b main-nav findings: reference's 'Inspay Creation' -- an
    insurance payment batch document (header + 'Ins Pay Party' child rows),
    structurally the same shape as rto.RegpayCreation. The original
    automated pass had mis-mapped it to masters.InsPayBaseAmount (a lookup
    catalog, not a payment doctype) -- confirmed genuinely absent, built
    from scratch (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_header_and_item_round_trip(self):
        from customers.models import Customer
        from masters.models import Account, ModeOfPayment, Supplier
        from sales.models import VehicleSalesOrder
        from service.models import InspayCreation, InspayCreationItem

        supplier = Supplier.objects.create(supplier_name='Inspay Test Supplier')
        from_account = Account.objects.get(name='Cash')
        to_account = Account.objects.create(name='Inspay Test To Account')
        mode = ModeOfPayment.objects.create(name='Credit')
        customer = Customer.objects.create(full_name='Inspay Test Customer', phone='9000000700')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('60000'))

        inspay = InspayCreation.objects.create(
            entry_date='2026-08-01', pay_type=InspayCreation.PayType.ADJUSTMENT,
            pay_from_account=from_account, supplier=supplier, pay_mode=mode,
            invoice_no='INS-INV-001', pay_to_account=to_account,
            total_party=1, transaction_charges=Decimal('0'), total_amount=Decimal('5000'),
        )
        InspayCreationItem.objects.create(
            inspay=inspay, sales_order=order, party_name='Inspay Test Customer',
            vehicle_name='Test Bike', vehicle_code='TB-001', amount=Decimal('5000'),
        )

        inspay.refresh_from_db()
        self.assertEqual(inspay.supplier, supplier)
        self.assertEqual(inspay.pay_from_account, from_account)
        self.assertEqual(inspay.pay_to_account, to_account)
        self.assertEqual(inspay.pay_mode, mode)
        self.assertEqual(inspay.total_amount, Decimal('5000'))
        self.assertEqual(inspay.docstatus, inspay.DocStatus.DRAFT)
        self.assertEqual(inspay.items.count(), 1)
        self.assertEqual(inspay.items.first().sales_order, order)


class LaborChargesAlterationTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: Labor Charges Alteration's real field gaps
    against service.LaborChargesAlteration (reference_erp_spec/24_Creation.md:
    6812-6837, docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from masters.models import LabourWork
        from service.models import LaborChargeRemove, LaborChargesAlteration

        advisor = User.objects.create_user(username='lca9b_advisor', email='lca9badvisor@example.com', password='Test-Pass-123!')
        job_card = _make_job_card(advisor, suffix='LCA9B')

        alteration = LaborChargesAlteration.objects.create(
            job_card=job_card, entry_date='2026-08-01', date_time='2026-08-01 10:30:00',
            spares_total_amount=Decimal('400'), labour_total_amount=Decimal('250'),
            outwork_total_amount=Decimal('100'), discount=Decimal('50'), updated_total=Decimal('700'),
        )
        alteration.refresh_from_db()
        self.assertEqual(alteration.date_time, '2026-08-01 10:30:00')
        self.assertEqual(alteration.spares_total_amount, Decimal('400'))
        self.assertEqual(alteration.labour_total_amount, Decimal('250'))
        self.assertEqual(alteration.outwork_total_amount, Decimal('100'))
        self.assertEqual(alteration.discount, Decimal('50'))
        self.assertEqual(alteration.updated_total, Decimal('700'))

        labor_work = LabourWork.objects.create(code='LCA9B-01', name='Engine Overhaul')
        removed = LaborChargeRemove.objects.create(
            alteration=alteration, labor_name=labor_work, quantity=Decimal('1'), amount=Decimal('300'),
        )
        self.assertEqual(alteration.labor_charge_removes.count(), 1)
        self.assertEqual(removed.labor_name, labor_work)
