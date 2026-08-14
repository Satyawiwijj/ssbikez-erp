"""Handing the RC book to the customer must show on the order, and cancelling
the handover must take it back off.

Reference: RC Hand Over's before_cancel calls `cancel_rc_hand_over`, which
reverts the order's RC state. The audit recorded only that half, but reading the
model showed the create half was missing too: rto.RCHandOver had no submit()
override at all, so nothing ever set an RC state for the cancel to revert. The
order could not answer "has this customer been given their RC book?" -- the only
record was a separate document nobody looking at the order would see.

The field names here are ours. What is mirrored is the behaviour: the order
reflects the handover, and cancelling the handover reverses that.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer, VehicleStock
from rto.models import RCHandOver
from sales.models import VehicleSalesOrder


class RCHandOverStateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='rcstate', email='rc@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='RC Cust', phone='9876527000')
        bike = BikeModel.objects.create(
            brand='RC', model_name='RC Model', ex_showroom_price=Decimal('80000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='RCCH0001')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('80000'),
            delivery_date=date(2026, 9, 1))

    def _handover(self, received='yes', number='RC-9001'):
        return RCHandOver.objects.create(
            sales_order=self.order, rc_book_received=received,
            rc_book_number=number)

    def test_the_order_starts_with_no_rc_handed_over(self):
        self.assertFalse(self.order.rc_handed_over)
        self.assertEqual(self.order.rc_book_number, '')

    def test_submitting_records_the_handover_on_the_order(self):
        self._handover().submit(self.user)
        self.order.refresh_from_db()
        self.assertTrue(self.order.rc_handed_over)
        self.assertEqual(self.order.rc_book_number, 'RC-9001')

    def test_cancelling_takes_it_back_off(self):
        handover = self._handover()
        handover.submit(self.user)
        handover.cancel(self.user)
        self.order.refresh_from_db()
        self.assertFalse(self.order.rc_handed_over)
        self.assertEqual(self.order.rc_book_number, '')

    def test_a_handover_where_the_book_was_not_received_marks_nothing(self):
        """"RC Book Received = No" is a recorded visit, not a handover. Marking
        the order would tell everyone downstream the customer has their book."""
        self._handover(received='no', number='').submit(self.user)
        self.order.refresh_from_db()
        self.assertFalse(self.order.rc_handed_over)

    def test_cancelling_one_handover_does_not_clear_another_that_still_stands(self):
        """An amended handover leaves a cancelled one behind. Cancelling the old
        record must not wipe state the live one is asserting."""
        first = self._handover(number='RC-FIRST')
        first.submit(self.user)
        second = self._handover(number='RC-SECOND')
        second.submit(self.user)
        first.cancel(self.user)
        self.order.refresh_from_db()
        self.assertTrue(self.order.rc_handed_over)
        self.assertEqual(self.order.rc_book_number, 'RC-SECOND')
