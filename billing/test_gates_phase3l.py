"""Behaviour parity Phase 3l (2026-08-02): the sales-order amount rules, the
bank-draft payment rules, and discount uniqueness.

`New Vehicle Sales Order.before_save` carries two amount rules and a cluster of
rules about how an advance payment was tendered. The latter needed three fields
(`swipe_charges`, `ref_no`, `ref_date`) that `SalesOrderAdvancePayment` did not
have -- the fifth time in this audit that a behaviour gap sat on top of a field
gap.

The bank-draft rules exist because a draft or card payment is not settled at the
counter. Without the reference number and date there is nothing to reconcile the
bank statement against, and without the swipe charge the card fee is absorbed
silently.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from customers.models import Customer


def _order(tag='1', **kw):
    from sales.models import VehicleSalesOrder
    kw.setdefault('delivery_date', date(2026, 9, 1))
    return VehicleSalesOrder(
        customer=Customer.objects.create(full_name=f'G3L {tag}', phone=f'95511{tag}'),
        booking_amount=Decimal('1000'), total_amount=Decimal('90000'), **kw)


class SalesOrderAmountRuleTests(TestCase):
    """`Exchange Amount Need Greater Than Zero` and
    `Number Plate Amount Need Greater Than Zero`."""

    def test_an_exchange_with_no_amount_is_rejected(self):
        obj = _order('1', has_vehicle_exchange=True, exchange_amount=Decimal('0'))
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['order_number'])
        self.assertIn('exchange_amount', ctx.exception.message_dict)

    def test_an_exchange_with_an_amount_is_accepted(self):
        _order('2', has_vehicle_exchange=True,
               exchange_amount=Decimal('25000')).full_clean(exclude=['order_number'])

    def test_no_exchange_needs_no_amount(self):
        _order('3').full_clean(exclude=['order_number'])

    def test_a_zero_number_plate_amount_is_rejected(self):
        obj = _order('4', number_plate_amount=Decimal('0'))
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['order_number'])
        self.assertIn('number_plate_amount', ctx.exception.message_dict)


class BankDraftPaymentTests(TestCase):
    """`Mode Of Payment Bank Draft Need Draft Type` / `..Need Ref No` /
    `..Need Ref Date`, and `Draft Type Credit Card Need Swipe Charges`."""

    def _row(self, tag, **kw):
        from sales.models import SalesOrderAdvancePayment, VehicleSalesOrder
        order = _order(tag)
        order.save()
        kw.setdefault('date', date(2026, 8, 1))
        kw.setdefault('amount', Decimal('5000'))
        return SalesOrderAdvancePayment(sales_order=order, **kw)

    def test_a_bank_draft_needs_a_draft_type(self):
        row = self._row('a', mode_of_payment='Bank Draft')
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('draft_type', ctx.exception.message_dict)

    def test_a_bank_draft_needs_a_reference_number_and_date(self):
        row = self._row('b', mode_of_payment='Bank Draft', draft_type='NEFT')
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('ref_no', ctx.exception.message_dict)
        self.assertIn('ref_date', ctx.exception.message_dict)

    def test_a_card_draft_type_needs_swipe_charges(self):
        row = self._row('c', mode_of_payment='Bank Draft', draft_type='Credit Card',
                        ref_no='R-1', ref_date=date(2026, 8, 1))
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('swipe_charges', ctx.exception.message_dict)

    def test_a_debit_card_needs_swipe_charges_too(self):
        row = self._row('d', mode_of_payment='Bank Draft', draft_type='Debit Card',
                        ref_no='R-2', ref_date=date(2026, 8, 1))
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('swipe_charges', ctx.exception.message_dict)

    def test_a_complete_card_payment_is_accepted(self):
        self._row('e', mode_of_payment='Bank Draft', draft_type='Credit Card',
                  ref_no='R-3', ref_date=date(2026, 8, 1),
                  swipe_charges=Decimal('120')).full_clean()

    def test_cash_needs_none_of_it(self):
        self._row('f', mode_of_payment='Cash').full_clean()


class DiscountPercentageUniquenessTests(TestCase):
    """`Already Exist` -- one discount row per percentage, or the lookup that
    reads it back has to pick arbitrarily between them."""

    def _master(self, percentage):
        from masters.models import DiscountPriceMaster
        return DiscountPriceMaster.objects.create(
            percentage=percentage, iym_percentage=Decimal('2'))

    def test_a_duplicate_percentage_is_refused(self):
        self._master('10')
        with self.assertRaises(IntegrityError):
            self._master('10')

    def test_different_percentages_coexist(self):
        self._master('10')
        self._master('12')
