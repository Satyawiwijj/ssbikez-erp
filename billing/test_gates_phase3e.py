"""Behaviour parity Phase 3e (2026-08-02): the second presence wave, plus two
rules that need another document to decide.

Phase 3a covered the presence gates on the payment/purchase documents. The same
"Please Select Payment Mode / Payment Type" rule turns up again on the RTO and
outwork documents, and on the VAS protection-plus package.

Two here are not presence checks:

- `Vendor amount couldn't be less than Outwork Issue amount` reads the *issue*
  to judge the *return* -- paying a vendor less than the work sent out means
  either the return or the issue is wrong, and the reference refuses both ways.
- `Frame Amount Should be Greater than Zero` only applies when the plate issue
  is actually frame-backed (`is_frame`), so it is conditional, not absolute.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer
from masters.models import Supplier


def _user(s):
    return User.objects.create_user(username=f'g3e_{s}', email=f'g3e{s}@example.com',
                                    password='Test-Pass-123!')


def _job_card(tag):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3E{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3E {tag}', phone=f'95599{tag}'),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3E{tag}'))
    return JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'))


class PaymentPresenceWaveTwoTests(TestCase):
    """The same rule Phase 3a fixed on the purchase documents, on the rest."""

    def assertRequires(self, obj, field, exclude=()):
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=list(exclude))
        self.assertIn(field, ctx.exception.message_dict,
                      f'{type(obj).__name__} must refuse a blank {field}')

    def test_inspay_creation_requires_pay_mode(self):
        """Only pay_mode needs a gate: InspayCreation.pay_type carries
        `default=PayType.ADJUSTMENT`, so it can never arrive blank and the
        reference's "Please Select Payment Type" half is already unreachable."""
        from service.models import InspayCreation
        obj = InspayCreation(entry_date=date(2026, 8, 1),
                             supplier=Supplier.objects.create(supplier_name='G3E Ins'))
        self.assertRequires(obj, 'pay_mode')

    def test_regpay_creation_requires_pay_type_and_pay_mode(self):
        from rto.models import RegpayCreation
        obj = RegpayCreation(payment_date=date(2026, 8, 1),
                             supplier=Supplier.objects.create(supplier_name='G3E Reg'))
        self.assertRequires(obj, 'pay_type')
        self.assertRequires(obj, 'pay_mode')

    def test_rto_payment_requires_pay_mode(self):
        """RTO Expenses Creation and RTO Income Creation share rto.RTOPayment;
        Phase 3a gated pay_type, the expenses form also demands pay_mode."""
        from rto.models import RTOPayment
        obj = RTOPayment(pay_type='cash', direction='income')
        self.assertRequires(obj, 'pay_mode')

    def test_exchange_dealer_payment_requires_payment_mode(self):
        from sales.models import ExchangeDealerPayment
        obj = ExchangeDealerPayment(date=date(2026, 8, 1), total_amount=Decimal('1000'))
        self.assertRequires(obj, 'payment_mode', exclude=['payment_no', 'dealer'])

    def test_protection_plus_requires_a_warranty_type(self):
        """`Please Select Protection Plus`."""
        from customer_vehicles.models import CustomerVehicle
        from customers.models import VehicleStock
        from vas.models import ProtectionPlusPackage
        bm = BikeModel.objects.create(brand='G3EPP', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name='G3E PP', phone='9559910'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no='G3EPP'))
        obj = ProtectionPlusPackage(customer_vehicle=cv, start_date=date(2026, 8, 1),
                                    end_date=date(2027, 8, 1), amount=Decimal('3000'))
        self.assertRequires(obj, 'warranty_type')

    def test_outwork_entry_return_requires_payment_type(self):
        from service.models import OutworkEntryIssue, OutworkEntryReturn
        jc = _job_card('or')
        issue = OutworkEntryIssue.objects.create(
            job_card=jc, entry_date=date(2026, 8, 1),
            vendor_name=Supplier.objects.create(supplier_name='G3E Vendor'))
        obj = OutworkEntryReturn(outwork_issue=issue, job_card=jc,
                                 entry_date=date(2026, 8, 1))
        self.assertRequires(obj, 'payment_type')


class OutworkReturnAmountTests(TestCase):
    """`Vendor amount couldn't be less than Outwork Issue amount`.

    Paying the vendor less than the work that was sent out means either the
    return or the issue is wrong. The reference refuses rather than guessing.
    """

    def _pair(self, tag, issued='1000', actual='1000'):
        from service.models import (OutworkEntryIssue, OutworkEntryReturn,
                                    OutworkWorkDetail)
        jc = _job_card(tag)
        issue = OutworkEntryIssue.objects.create(
            job_card=jc, entry_date=date(2026, 8, 1),
            vendor_name=Supplier.objects.create(supplier_name=f'G3E V {tag}'))
        OutworkWorkDetail.objects.create(outwork_issue=issue, work_name='Denting',
                                         amount=Decimal(issued),
                                         total_amount=Decimal(issued))
        return OutworkEntryReturn(outwork_issue=issue, job_card=jc,
                                  entry_date=date(2026, 8, 1), payment_type='cash',
                                  actual_amount=Decimal(actual))

    def test_paying_less_than_the_issue_is_rejected(self):
        obj = self._pair('a', actual='750')
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('actual_amount', ctx.exception.message_dict)

    def test_paying_the_issue_amount_is_accepted(self):
        self._pair('b', actual='1000').full_clean()      # must not raise

    def test_paying_more_than_the_issue_is_accepted(self):
        self._pair('c', actual='1200').full_clean()      # must not raise

    def test_a_zero_actual_amount_is_not_judged_against_the_issue(self):
        """The reference only compares when actual_amount > 0 -- a not-yet-priced
        return is a draft, not a violation."""
        self._pair('d', actual='0').full_clean()         # must not raise


class NumberPlateFrameAmountTests(TestCase):
    """`Frame Amount Should be Greater than Zero` -- only for a frame-backed issue."""

    def _issue(self, tag, **kw):
        from rto.models import (NumberOrderEntryCreation, NumberPlateIssue,
                                NumberReceiptEntryCreation)
        from sales.models import VehicleSalesOrder
        agent = Supplier.objects.create(supplier_name=f'G3E Plate {tag}')
        order = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name=f'G3E NP {tag}', phone=f'95598{tag}'),
            booking_amount=Decimal('1000'), total_amount=Decimal('90000'))
        receipt = NumberReceiptEntryCreation.objects.create(
            order_entry=NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent),
            agent=agent, rate=Decimal('1000'))
        return NumberPlateIssue(receipt_entry=receipt, issue_date=date(2026, 8, 1), **kw)

    def test_a_frame_issue_needs_a_positive_frame_amount(self):
        obj = self._issue('1', is_frame=True, frame_amount=Decimal('0'))
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('frame_amount', ctx.exception.message_dict)

    def test_a_frame_issue_with_an_amount_is_accepted(self):
        self._issue('2', is_frame=True, frame_amount=Decimal('400')).full_clean()

    def test_a_non_frame_issue_needs_no_frame_amount(self):
        self._issue('3', is_frame=False, frame_amount=Decimal('0')).full_clean()


class FeedbackRowTests(TestCase):
    """`Please Select Feedback Response` / `Please Enter the Values of Feedback
    Ratings` -- a feedback row with neither is an empty row pretending to be data."""

    def _item(self, **kw):
        from sales.models import SalesFeedback, SalesFeedbackItem
        from sales.models import SalesEnquiry
        enq = SalesEnquiry.objects.create(
            customer=Customer.objects.create(full_name='G3E FB', phone='9559830'))
        fb = SalesFeedback.objects.create(enquiry=enq, feed_back_date=date(2026, 8, 1))
        return SalesFeedbackItem(feedback=fb, points='Was the handover explained?', **kw)

    def test_a_row_without_a_response_is_rejected(self):
        obj = self._item(rating=4)
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('response', ctx.exception.message_dict)

    def test_a_row_without_a_rating_is_rejected(self):
        obj = self._item(response='Yes, clearly')
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('rating', ctx.exception.message_dict)

    def test_a_complete_row_is_accepted(self):
        self._item(response='Yes, clearly', rating=4).full_clean()


class AlreadyEnforcedTests(TestCase):
    """Two gates that needed no code -- the model already refuses.

    Recorded as tests rather than as a note in the matrix, so that a later
    refactor loosening either field fails here instead of silently reopening
    a reference rule.
    """

    def test_vehicle_allotment_cannot_exist_without_a_vehicle(self):
        """`Chasis number required` -- VehicleAllotment.vehicle is a required FK."""
        from sales.models import VehicleAllotment
        from sales.models import VehicleSalesOrder
        so = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name='G3E VA', phone='9559820'),
            booking_amount=Decimal('1000'), total_amount=Decimal('90000'))
        obj = VehicleAllotment(sales_order=so)
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('vehicle', ctx.exception.message_dict)

    def test_charges_indirect_income_requires_an_order_number(self):
        """`Please Give Order Number` -- order_number is a non-null IntegerField."""
        from masters.models import ChargesIndirectIncome
        obj = ChargesIndirectIncome(charge_name='G3E Charge',
                                    charge_percentage=Decimal('2'), hsn_code='9987')
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        self.assertIn('order_number', ctx.exception.message_dict)
