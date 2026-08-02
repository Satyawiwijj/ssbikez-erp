"""Behaviour parity Phase 3b (2026-08-02): the non-presence gates.

Phase 3a handled the "Please Select <Field>" family. What is left are rules with
actual logic in them -- format checks, conditional requirements, exactly-one
constraints, minimum amounts, and one date window that has been an open TODO in
`accounts.LedgerCreationDateMaster` since it was added.

Grouped by the shape of the rule rather than by module, because the same rule
recurs across modules: the RC-handover conditional is identical in `rto` and
`used_vehicles`, and the phone check is identical across three enquiry/booking
documents.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from customers.models import Customer


def _user(s):
    return User.objects.create_user(username=f'g3b_{s}', email=f'g3b{s}@example.com',
                                    password='Test-Pass-123!')


class PhoneNumberFormatTests(TestCase):
    """`Phone number is Invalid` / `Whatsapp number is Invalid`, on Sales Enquiry
    Form, Sales Appoinment Booking and Service Appoinment Booking alike.

    The reference also spells the rule out on New Vehicle Sales Order:
    `Phone number should have 10 character`.
    """

    def test_a_ten_digit_number_is_accepted(self):
        from accounts.validators import validate_phone_number
        validate_phone_number('9876543210')          # must not raise

    def test_a_short_number_is_rejected(self):
        from accounts.validators import validate_phone_number
        with self.assertRaises(ValidationError):
            validate_phone_number('98765')

    def test_letters_are_rejected(self):
        from accounts.validators import validate_phone_number
        with self.assertRaises(ValidationError):
            validate_phone_number('98765abcde')

    def test_blank_is_left_alone(self):
        """Presence is a separate rule -- this validator only judges format."""
        from accounts.validators import validate_phone_number
        validate_phone_number('')                    # must not raise

    def test_sales_appointment_rejects_a_bad_whatsapp_number(self):
        from sales.models import SalesAppointment, SalesEnquiry
        enq = SalesEnquiry.objects.create(
            customer=Customer.objects.create(full_name='G3B Enq', phone='9876500001'))
        appt = SalesAppointment(enquiry=enq, appointment_date=date(2026, 8, 5),
                                phone_no='9876500001', whatsapp_no='123')
        with self.assertRaises(ValidationError) as ctx:
            appt.full_clean(exclude=['purpose'])
        self.assertIn('whatsapp_no', ctx.exception.message_dict)

    def test_service_appointment_rejects_a_bad_phone_number(self):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, VehicleStock
        from service.models import ServiceAppointment, ServiceEnquiry
        bm = BikeModel.objects.create(brand='G3BSA', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name='G3B Svc', phone='9876500002'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no='G3BSA'))
        enq = ServiceEnquiry.objects.create(customer_vehicle=cv)
        appt = ServiceAppointment(service_enquiry=enq, appointment_date=date(2026, 8, 5),
                                  phone_no='abc')
        with self.assertRaises(ValidationError) as ctx:
            appt.full_clean(exclude=['service_type'])
        self.assertIn('phone_no', ctx.exception.message_dict)


class RCHandOverConditionalTests(TestCase):
    """`RC Book Received Yes and RC Book Number Need Before Save the Form` and
    `NOC Yes Need Before Save the Form` -- identical on RC Hand Over and
    Used Vehicle RC Hand Over."""

    def _handover(self, **kw):
        from rto.models import RCHandOver
        from sales.models import VehicleSalesOrder
        so = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name='G3B RC', phone='9876500003'),
            booking_amount=Decimal('1000'), total_amount=Decimal('90000'))
        return RCHandOver(sales_order=so, **kw)

    def test_rc_received_without_a_number_is_rejected(self):
        obj = self._handover(rc_book_received='yes', noc='no')
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('rc_book_number', ctx.exception.message_dict)

    def test_rc_received_with_a_number_is_accepted(self):
        obj = self._handover(rc_book_received='yes', rc_book_number='RC-1', noc='no')
        obj.full_clean()                              # must not raise

    def test_rc_not_received_needs_no_number(self):
        obj = self._handover(rc_book_received='no', noc='no')
        obj.full_clean()                              # must not raise


class ExactlyOneChoiceTests(TestCase):
    """Two independent booleans that the reference treats as one exclusive choice."""

    def test_amc_requires_exactly_one_type(self):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, VehicleStock
        from vas.models import AMCPackage
        bm = BikeModel.objects.create(brand='G3B', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name='G3B AMC', phone='9876500004'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no='G3BAMC'))
        # ss_bikes defaults True, so "neither" has to be set explicitly
        neither = AMCPackage(customer_vehicle=cv, start_date=date(2026, 8, 1),
                             end_date=date(2027, 8, 1), amount=Decimal('2000'),
                             ss_bikes=False, yamaha=False)
        with self.assertRaises(ValidationError):
            neither.full_clean(exclude=['amc_type'])
        both = AMCPackage(customer_vehicle=cv, start_date=date(2026, 8, 1),
                          end_date=date(2027, 8, 1), amount=Decimal('2000'),
                          ss_bikes=True, yamaha=True)
        with self.assertRaises(ValidationError):
            both.full_clean(exclude=['amc_type'])
        one = AMCPackage(customer_vehicle=cv, start_date=date(2026, 8, 1),
                         end_date=date(2027, 8, 1), amount=Decimal('2000'), ss_bikes=True)
        one.full_clean(exclude=['amc_type'])          # must not raise

    def test_insurance_claim_requires_a_credit_destination(self):
        """`Please Check Check Box Ins Amount Credit to SS or Ins Amount Credit
        to Customer` -- the settlement has to go somewhere, and to one place."""
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, VehicleStock
        from service.models import InsuranceClaim, JobCard
        bm = BikeModel.objects.create(brand='G3BIC', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name='G3B IC', phone='9876500005'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no='G3BIC'))
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=_user('ic'))
        neither = InsuranceClaim(job_card=jc, claim_amount=Decimal('5000'),
                                 credit_to_dealership=False, credit_to_customer=False)
        with self.assertRaises(ValidationError):
            neither.full_clean(exclude=['claim_number', 'insurance_company', 'policy_number'])
        both = InsuranceClaim(job_card=jc, claim_amount=Decimal('5000'),
                              credit_to_dealership=True, credit_to_customer=True)
        with self.assertRaises(ValidationError):
            both.full_clean(exclude=['claim_number', 'insurance_company', 'policy_number'])


class MinimumAmountTests(TestCase):
    def test_rsa_type_amount_must_be_positive(self):
        """`RSA Amount should be greater than 0`."""
        from vas.models import RSAType
        zero = RSAType(code='G3B-RSA', name='G3B', rsa_amount=Decimal('0'))
        with self.assertRaises(ValidationError) as ctx:
            zero.full_clean(exclude=['branch', 'reference_number', 'hsn_code'])
        self.assertIn('rsa_amount', ctx.exception.message_dict)

    def test_a_positive_rsa_amount_is_accepted(self):
        from vas.models import RSAType
        ok = RSAType(code='G3B-RSA2', name='G3B2', rsa_amount=Decimal('500'))
        ok.full_clean(exclude=['branch', 'reference_number', 'hsn_code'])


class LedgerCreationDateWindowTests(TestCase):
    """`Date must be within the last ${allowed_days} days up to today.` and
    `Please fill in the Approval Details.`

    `accounts.LedgerCreationDateMaster` has existed since Tier 9b carrying a
    comment that it had no consumer. This is the consumer.
    """

    def _master(self, days):
        from accounts.models import LedgerCreationDateMaster
        m = LedgerCreationDateMaster.get_instance() if hasattr(
            LedgerCreationDateMaster, 'get_instance') else LedgerCreationDateMaster(pk=1)
        m.allowed_days = days
        m.save()
        return m

    def _entry(self, entry_date, **kw):
        from billing.models import JournalEntry
        return JournalEntry(entry_date=entry_date, description='G3B', **kw)

    def test_a_date_inside_the_window_is_accepted(self):
        self._master(7)
        self._entry(timezone.localdate() - timedelta(days=3)).full_clean(
            exclude=['voucher_type', 'reference', 'created_by'])

    def test_a_date_older_than_the_window_is_rejected(self):
        self._master(7)
        entry = self._entry(timezone.localdate() - timedelta(days=30))
        with self.assertRaises(ValidationError) as ctx:
            entry.full_clean(exclude=['voucher_type', 'reference', 'created_by'])
        self.assertIn('entry_date', ctx.exception.message_dict)

    def test_a_future_date_is_rejected(self):
        self._master(7)
        # localdate(), matching the gate: with TIME_ZONE=Asia/Kolkata, UTC is
        # 5.5 hours behind, so now().date() + 1 day can still be *today*
        # locally and would not be in the future at all.
        entry = self._entry(timezone.localdate() + timedelta(days=1))
        with self.assertRaises(ValidationError) as ctx:
            entry.full_clean(exclude=['voucher_type', 'reference', 'created_by'])
        self.assertIn('entry_date', ctx.exception.message_dict)

    def test_zero_allowed_days_disables_the_window(self):
        """The field defaults to 0, and 0 has to mean "no restriction" -- any
        other reading would retroactively invalidate every existing voucher."""
        self._master(0)
        self._entry(timezone.localdate() - timedelta(days=365)).full_clean(
            exclude=['voucher_type', 'reference', 'created_by'])
