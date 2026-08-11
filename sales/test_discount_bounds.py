"""A negative discount must be rejected where it is entered, not just downstream.

`billing.Invoice.discount_amount` already carries MinValueValidator(0), and
Invoice.recalculate does

    final_amount = subtotal + gst_amount - discount_amount        (billing/models.py:340)

so a negative discount there would ADD to what the customer is billed. The guard
on the invoice is right.

The sales order, where a discount is first typed in, had no such guard on
`discount_amount`, `invoice_discount`, `delivery_discount` or
`additional_discount_amount`. That matters for two reasons:

  * Django validators run on full_clean(), which ModelForm calls -- but NOT on
    .save(). A value that gets past the order form and is later copied onto an
    invoice programmatically never re-triggers the invoice's own validator.
  * Catching it at entry gives the operator an error on the field they typed in,
    rather than a wrong total further down the chain.

These tests pin the bound at the source. They are about the sign, not the size:
a discount larger than the order is a commercial decision, a negative one is
always an error.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from customers.models import BikeModel, VehicleStock
from sales.models import VehicleSalesOrder
from sales.tests import _make_customer

NEGATIVE_MUST_BE_REJECTED = (
    'discount_amount',
    'invoice_discount',
    'delivery_discount',
    'additional_discount_amount',
)


class SalesOrderDiscountBoundsTests(TestCase):
    def setUp(self):
        bike = BikeModel.objects.create(
            brand='Disc', model_name='Disc Model', ex_showroom_price=Decimal('50000'))
        self.stock = VehicleStock.objects.create(bike_model=bike, chassis_no='DISCCH001')
        self.customer = _make_customer('disc')

    def _order(self, **overrides):
        fields = dict(
            customer=self.customer, vehicle=self.stock,
            total_amount=Decimal('50000'), delivery_date=date(2026, 9, 1))
        fields.update(overrides)
        return VehicleSalesOrder(**fields)

    def test_a_negative_discount_is_rejected_on_every_discount_field(self):
        for field in NEGATIVE_MUST_BE_REJECTED:
            order = self._order(**{field: Decimal('-100')})
            with self.assertRaises(ValidationError, msg=f'{field} accepted -100'):
                order.full_clean()

    def test_a_zero_or_positive_discount_is_accepted(self):
        for field in NEGATIVE_MUST_BE_REJECTED:
            for value in (Decimal('0'), Decimal('500')):
                self._order(**{field: value}).full_clean()

    def test_the_invoice_side_guard_still_holds(self):
        """billing.Invoice.discount_amount was already guarded; this asserts the
        two ends now agree rather than one protecting what the other allows."""
        from billing.models import Invoice
        invoice = Invoice(
            invoice_number='DISC-0001', customer=self.customer,
            subtotal=Decimal('1000'), final_amount=Decimal('1000'),
            invoice_date=date(2026, 8, 1), discount_amount=Decimal('-50'))
        with self.assertRaises(ValidationError):
            invoice.full_clean()
