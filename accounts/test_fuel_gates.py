"""
Behaviour-parity pass 1 (2026-08-01): the reference's before_save gates on the
Fuel chain, which the data-model build in the Tier 9b Fuel round did not carry
over. Extracted from reference_erp_spec/05_Fuel.md.

    Fuel Voucher Master.before_save   -> amount must be > 0
    Fuel Supplier Payment.before_save -> voucher_details non-empty,
                                         voucher_items non-empty,
                                         payment_type set, pay_mode set

See docs/audit/BEHAVIOUR_MATRIX.csv and docs/audit/BEHAVIOUR_PARITY.md.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import (FuelSlip, FuelSupplierPayment,
                             FuelSupplierPaymentVoucherDetail,
                             FuelSupplierPaymentVoucherItem, FuelVoucherMaster)
from masters.models import Account, BunkName, FuelFillPurpose, ModeOfPayment, Supplier


def _slip():
    return FuelSlip.objects.create(
        purpose=FuelFillPurpose.objects.create(purpose_name='FG Purpose'),
        bunk_name=BunkName.objects.create(name='FG Bunk'),
        fuel_type=FuelSlip.FuelType.PETROL, amount=Decimal('500'),
    )


class FuelVoucherMasterAmountGateTests(TestCase):
    """Reference: `if(parseFloat(frm.doc.amount) <= 0) frappe.validated = false`."""

    def test_zero_amount_is_rejected(self):
        v = FuelVoucherMaster(credit_voucher=_slip(), amount=Decimal('0'))
        with self.assertRaises(ValidationError) as ctx:
            v.full_clean(exclude=['pending_amount'])
        self.assertIn('amount', ctx.exception.error_dict)

    def test_negative_amount_is_rejected(self):
        v = FuelVoucherMaster(credit_voucher=_slip(), amount=Decimal('-10'))
        with self.assertRaises(ValidationError):
            v.full_clean(exclude=['pending_amount'])

    def test_positive_amount_is_accepted(self):
        v = FuelVoucherMaster(credit_voucher=_slip(), amount=Decimal('750'))
        v.full_clean(exclude=['pending_amount'])  # must not raise
        v.save()
        self.assertEqual(v.pending_amount, Decimal('750'))


class FuelSupplierPaymentGateTests(TestCase):
    """Reference blocks the save on four separate conditions."""

    def setUp(self):
        self.supplier = Supplier.objects.create(supplier_name='FG Fuel Supplier')
        self.account = Account.objects.get(name='Cash')
        self.mode = ModeOfPayment.objects.create(name='FG Cash')
        self.purpose = FuelFillPurpose.objects.create(purpose_name='FG P2')
        self.bunk = BunkName.objects.create(name='FG Bunk2')

    def _payment(self, **kw):
        defaults = dict(supplier=self.supplier, payment_date=date(2026, 8, 1),
                        from_account=self.account, to_account=self.account,
                        payment_type=FuelSupplierPayment.PaymentType.CASH,
                        pay_mode=self.mode, total_amount=Decimal('750'))
        defaults.update(kw)
        return FuelSupplierPayment.objects.create(**defaults)

    def _voucher(self):
        slip = FuelSlip.objects.create(
            purpose=self.purpose, bunk_name=self.bunk,
            fuel_type=FuelSlip.FuelType.PETROL, amount=Decimal('750'),
        )
        return FuelVoucherMaster.objects.create(credit_voucher=slip, amount=Decimal('750'))

    def test_missing_payment_type_is_rejected(self):
        pay = self._payment(payment_type='')
        with self.assertRaises(ValidationError) as ctx:
            pay.clean()
        self.assertIn('payment_type', ctx.exception.error_dict)

    def test_missing_pay_mode_is_rejected(self):
        pay = self._payment(pay_mode=None)
        with self.assertRaises(ValidationError) as ctx:
            pay.clean()
        self.assertIn('pay_mode', ctx.exception.error_dict)

    def test_empty_voucher_details_is_rejected(self):
        pay = self._payment()
        with self.assertRaises(ValidationError) as ctx:
            pay.clean()
        self.assertIn('voucher_details', ctx.exception.error_dict)

    def test_empty_voucher_items_is_rejected(self):
        pay = self._payment()
        v = self._voucher()
        FuelSupplierPaymentVoucherDetail.objects.create(
            payment=pay, voucher=v, purpose=self.purpose, bunk_name=self.bunk,
        )
        with self.assertRaises(ValidationError) as ctx:
            pay.clean()
        self.assertIn('voucher_items', ctx.exception.error_dict)

    def test_fully_populated_payment_passes(self):
        pay = self._payment()
        v = self._voucher()
        FuelSupplierPaymentVoucherDetail.objects.create(
            payment=pay, voucher=v, purpose=self.purpose, bunk_name=self.bunk,
        )
        FuelSupplierPaymentVoucherItem.objects.create(
            payment=pay, voucher=v, amount=Decimal('750'),
        )
        pay.clean()  # must not raise

    def test_unsaved_payment_does_not_trip_the_child_table_checks(self):
        # A brand-new unsaved instance has no pk, so its child rows cannot
        # exist yet -- the gate must not fire before there was any chance to
        # add them, or every create form becomes unusable.
        pay = FuelSupplierPayment(
            supplier=self.supplier, payment_date=date(2026, 8, 1),
            payment_type=FuelSupplierPayment.PaymentType.CASH, pay_mode=self.mode,
        )
        pay.clean()  # must not raise
