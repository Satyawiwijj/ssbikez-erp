"""Behaviour parity Phase 3a (2026-08-02): the presence gates.

Re-deriving hook kinds turned 92 rows into `validation-gate`. Pairing each
gate's message with the Django field it names found 22 where the reference
refuses the save and Django leaves the field optional -- so a payment could be
recorded with no payment type, a delivery with no colour, a dealer with no GSTIN.

Enforced with `clean()` rather than `blank=False`, matching the convention
already in `rto.NumberReceiptEntryCreation.clean()`: it runs through ModelForm
(which is how the UI writes), reports every missing field at once instead of
failing on the first, and does not retroactively invalidate existing rows.

`Insurance Claim` is the exception -- its three gates are `before_submit`, not
`before_save`.

Not every candidate became a gate. `New Vehicle Sales Invoice`'s
"Please Select Payment Type" fires from a `refresh` hook, guarding the
create-payment-entry button rather than the save, so requiring `payment_type`
on every Invoice would enforce a rule the reference does not have.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Branch, User
from customers.models import Customer
from masters.models import Supplier


def _user(s):
    return User.objects.create_user(username=f'pg_{s}', email=f'pg{s}@example.com',
                                    password='Test-Pass-123!')


class _GateMixin:
    def assertGated(self, obj, field):
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=self.EXCLUDE)
        self.assertIn(field, ctx.exception.message_dict,
                      f'{type(obj).__name__} must refuse a blank {field}')

    def assertAccepted(self, obj):
        try:
            obj.full_clean(exclude=self.EXCLUDE)
        except ValidationError as e:
            self.assertNotIn(self.FIELD, e.message_dict,
                             f'{type(obj).__name__}.{self.FIELD} was set but still rejected')


class VASSupplierInvoiceGateTests(_GateMixin, TestCase):
    """`Please Select Pay Mode` / `Please Select Payment Type` on all three of
    Warranty / AMC / RSA Invoice -- one Django model serves them."""
    EXCLUDE = ['invoice_number']
    FIELD = 'payment_type'

    def _obj(self, **kw):
        from vas.models import VASSupplierInvoice
        return VASSupplierInvoice(supplier=Supplier.objects.create(supplier_name='PG VAS'),
                                  invoice_date=date(2026, 8, 1), **kw)

    def test_payment_type_is_required(self):
        self.assertGated(self._obj(pay_mode='cash'), 'payment_type')

    def test_pay_mode_is_required(self):
        self.assertGated(self._obj(payment_type='cash'), 'pay_mode')

    def test_both_present_is_accepted(self):
        self.assertAccepted(self._obj(payment_type='cash', pay_mode='cash'))


class SupplierPaymentGateTests(_GateMixin, TestCase):
    EXCLUDE = ['payment_number']
    FIELD = 'payment_type'

    def _obj(self, **kw):
        from billing.models import SupplierPayment
        from masters.models import Account
        return SupplierPayment(supplier=Supplier.objects.create(supplier_name='PG Sup'),
                               payment_date=date(2026, 8, 1),
                               account=Account.objects.create(name='PG Cash'),
                               amount=Decimal('500'), **kw)

    def test_payment_type_is_required(self):
        self.assertGated(self._obj(), 'payment_type')

    def test_present_is_accepted(self):
        self.assertAccepted(self._obj(payment_type='cash'))


class CustomerPaymentGateTests(_GateMixin, TestCase):
    """`Customer Payment.before_save`: Please Select Pay Mode."""
    EXCLUDE = ['payment_number']
    FIELD = 'pay_mode'

    def _obj(self, **kw):
        from billing.models import Invoice, Payment
        from masters.models import ModeOfPayment
        cust = Customer.objects.create(full_name='PG Cust', phone='9557001')
        inv = Invoice.objects.create(customer=cust, invoice_number='PG-1',
                                     subtotal=Decimal('100'), final_amount=Decimal('100'),
                                     invoice_date=date(2026, 8, 1))
        self.mode = ModeOfPayment.objects.create(name='PG Cash')
        return Payment(invoice=inv, payment_method='cash', amount=Decimal('100'), **kw)

    def test_pay_mode_is_required(self):
        self.assertGated(self._obj(), 'pay_mode')

    def test_present_is_accepted(self):
        obj = self._obj()
        obj.pay_mode = self.mode
        self.assertAccepted(obj)


class SparesPurchaseInvoiceGateTests(_GateMixin, TestCase):
    EXCLUDE = ['invoice_no']
    FIELD = 'payment_type'

    def _obj(self, **kw):
        from spares.models import PurchaseInvoice
        return PurchaseInvoice(supplier=Supplier.objects.create(supplier_name='PG SPI'),
                               date=date(2026, 8, 1), **kw)

    def test_payment_type_is_required(self):
        self.assertGated(self._obj(), 'payment_type')

    def test_present_is_accepted(self):
        self.assertAccepted(self._obj(payment_type='cash'))


class DealerGstinGateTests(_GateMixin, TestCase):
    """`Dealer.before_save`: Please Give GSTIN."""
    EXCLUDE = []
    FIELD = 'gstin'

    def _obj(self, **kw):
        from masters.models import Warehouse
        from sales.models import Dealer
        return Dealer(dealer_name='PG Dealer', mobile_number='9557003',
                      warehouse=Warehouse.objects.create(name='PG WH'),
                      branch=Branch.objects.create(branch_name='PG B'), **kw)

    def test_gstin_is_required(self):
        self.assertGated(self._obj(), 'gstin')

    def test_present_is_accepted(self):
        self.assertAccepted(self._obj(gstin='33AAAAA0000A1Z5'))


class InsuranceClaimSubmitGateTests(TestCase):
    """`Insurance Claim.before_submit` -- three gates on the settlement details."""

    def _claim(self, tag, **kw):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, VehicleStock
        from service.models import InsuranceClaim, JobCard
        bm = BikeModel.objects.create(brand=f'PGIC{tag}', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name=f'PG IC {tag}', phone=f'955700{tag}'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'PGIC{tag}'))
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'ic{tag}'))
        return InsuranceClaim.objects.create(job_card=jc, claim_amount=Decimal('5000'), **kw)

    def _account(self, tag):
        from masters.models import Account
        return Account.objects.create(name=f'PG Ins {tag}')

    def test_submit_requires_the_credited_account(self):
        claim = self._claim('a', insurance_credit_amount=Decimal('4500'),
                            ref_no='R1', ref_date=date(2026, 8, 1))
        with self.assertRaises(ValueError) as ctx:
            claim.submit(_user('sa'))
        self.assertIn('credited account', str(ctx.exception))

    def test_submit_requires_a_positive_credited_amount(self):
        claim = self._claim('b', insurance_amount_credited_account=self._account('b'),
                            insurance_credit_amount=Decimal('0'),
                            ref_no='R1', ref_date=date(2026, 8, 1))
        with self.assertRaises(ValueError) as ctx:
            claim.submit(_user('sb'))
        self.assertIn('greater than zero', str(ctx.exception))

    def test_submit_requires_the_payment_reference(self):
        claim = self._claim('c', insurance_amount_credited_account=self._account('c'),
                            insurance_credit_amount=Decimal('4500'))
        with self.assertRaises(ValueError) as ctx:
            claim.submit(_user('sc'))
        self.assertIn('ref no', str(ctx.exception))
        self.assertIn('ref date', str(ctx.exception))

    def test_a_complete_claim_submits(self):
        claim = self._claim('d', insurance_amount_credited_account=self._account('d'),
                            insurance_credit_amount=Decimal('4500'),
                            ref_no='R2', ref_date=date(2026, 8, 1))
        claim.submit(_user('sd'))
        claim.refresh_from_db()
        self.assertEqual(claim.docstatus, claim.DocStatus.SUBMITTED)
