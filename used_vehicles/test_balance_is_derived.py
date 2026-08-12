"""The used-vehicle balance gate now checks a number nobody can type.

`UsedVehicleDelivery.submit()` and `UsedVehicleInvoice.submit()` refuse while
`balance_amount` is non-zero
("Please pay the balance amount before submitting"), and a finance disbursement
is capped by the same field. Until this change `balance_amount` was TYPED by the
operator and computed by nothing -- so the gate checked a self-declared figure.
An operator entered 0 and submitted, whatever had actually been received.

It is now derived by PaymentCollectionMixin from
`sale_amount - advance_payment - completed payments`, mirroring
`billing.Invoice.recalculate_balance`, and made read-only on the form.

`sale_amount` is the total used, NOT `total`: `total` defaults to 0 and nothing
populates it, so deriving from that would report every sale fully paid and
silently open the very gate this makes real. There is a test for that below,
because getting it wrong would be invisible and expensive.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from billing.models import Payment
from customers.models import Customer
from masters.models import ModeOfPayment
from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                  UsedVehicleRegisterNo, UsedVehicleSale,
                                  UsedVehicleSubGroup)


class UsedVehicleSaleBalanceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='uvbal', email='uvbal@example.com', password='Test-Pass-123!')
        self.mode = ModeOfPayment.objects.create(name='UVB Cash')
        self.customer = Customer.objects.create(full_name='UVB Cust', phone='9876512121')
        model = UsedVehicleModel.objects.create(
            code='UVB', manufacturer=ManufacturingCompany.objects.create(name='UVB Mfr'),
            used_vehicle_name='UVB Model',
            sub_group=UsedVehicleSubGroup.objects.create(name='UVB Sub'))
        self.reg = UsedVehicleRegisterNo.objects.create(
            registration_no='TN01UVB1', used_vehicle=model)

    def _sale(self, sale_amount='100000', advance='0'):
        return UsedVehicleSale.objects.create(
            customer=self.customer, vehicle_number=self.reg,
            delivery_date=date(2026, 9, 1), sale_amount=Decimal(sale_amount),
            advance_payment=Decimal(advance))

    def _pay(self, sale, amount):
        doctype, docname = sale.payment_reference
        return Payment.objects.create(
            reference_doctype=doctype, reference_docname=docname,
            pay_mode=self.mode, amount=Decimal(amount),
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())

    def test_balance_starts_at_the_full_sale_amount(self):
        sale = self._sale('100000')
        self.assertEqual(sale.recalculate_pending(), Decimal('100000'))

    def test_an_advance_reduces_the_balance(self):
        """The advance was taken before this document existed. Not counting it
        would ask the customer for the same money twice."""
        sale = self._sale('100000', advance='30000')
        self.assertEqual(sale.recalculate_pending(), Decimal('70000'))

    def test_payments_reduce_the_balance(self):
        sale = self._sale('100000', advance='30000')
        self._pay(sale, '20000')
        self.assertEqual(sale.recalculate_pending(), Decimal('50000'))

    def test_sale_itself_has_no_submit_gate_on_the_balance(self):
        """Worth pinning: the "pay the balance first" gate lives on
        UsedVehicleDelivery and UsedVehicleInvoice, NOT on the sale. An earlier
        draft of this file assumed otherwise and asserted a refusal that never
        comes."""
        sale = self._sale('100000')
        sale.recalculate_pending()
        sale.refresh_from_db()
        # The ledger-account gate is a separate check on this same submit; give
        # it what it needs so this test measures only the balance behaviour.
        from masters.models import Account
        Account.objects.create(
            name='Debtors - UVB', account_type=Account.AccountType.ASSET,
            customer=self.customer)
        sale.submit(self.user)          # must not raise
        self.assertEqual(sale.docstatus, UsedVehicleSale.DocStatus.SUBMITTED)

    def test_the_total_used_is_sale_amount_not_the_empty_total_field(self):
        """`total` defaults to 0 and nothing populates it. Deriving from it
        would make every sale look fully paid and open the gate silently --
        the failure mode this test exists to prevent."""
        sale = self._sale('100000')
        self.assertEqual(sale.total, Decimal('0'))          # nothing fills it
        self.assertEqual(sale.payment_total_field, 'sale_amount')
        self.assertEqual(sale.collectable_total, Decimal('100000'))

    def test_balance_is_not_editable_on_the_form(self):
        from used_vehicles.forms import UsedVehicleSaleForm
        self.assertTrue(UsedVehicleSaleForm().fields['balance_amount'].disabled)


class UsedVehicleDeliveryGateTests(TestCase):
    """The gate that actually exists, on the document that actually owns it."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='uvdel', email='uvdel@example.com', password='Test-Pass-123!')
        self.mode = ModeOfPayment.objects.create(name='UVD Cash')
        customer = Customer.objects.create(full_name='UVD Cust', phone='9876513131')
        model = UsedVehicleModel.objects.create(
            code='UVD', manufacturer=ManufacturingCompany.objects.create(name='UVD Mfr'),
            used_vehicle_name='UVD Model',
            sub_group=UsedVehicleSubGroup.objects.create(name='UVD Sub'))
        reg = UsedVehicleRegisterNo.objects.create(
            registration_no='TN01UVD1', used_vehicle=model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, vehicle_number=reg, delivery_date=date(2026, 9, 1),
            sale_amount=Decimal('100000'))
        from used_vehicles.models import UsedVehicleDelivery
        self.model_cls = UsedVehicleDelivery
        self.delivery = UsedVehicleDelivery.objects.create(
            sale=self.sale, delivery_date=date(2026, 9, 5),
            total_amount=Decimal('100000'))

    def _pay(self, amount):
        doctype, docname = self.delivery.payment_reference
        return Payment.objects.create(
            reference_doctype=doctype, reference_docname=docname,
            pay_mode=self.mode, amount=Decimal(amount),
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())

    def test_the_derivation_targets_the_field_the_gate_reads(self):
        """Pointing it at any other field would look fixed and change nothing,
        because the gate would go on reading the typed value."""
        self.assertEqual(self.delivery.payment_balance_field, 'balance_amount')

    def test_an_unpaid_delivery_cannot_be_submitted(self):
        self.delivery.recalculate_pending()
        self.delivery.refresh_from_db()
        with self.assertRaises(ValueError) as ctx:
            self.delivery.submit(self.user)
        self.assertIn('balance', str(ctx.exception).lower())

    def test_it_submits_once_the_money_is_actually_received(self):
        self._pay('100000')
        self.delivery.recalculate_pending()
        self.delivery.refresh_from_db()
        self.delivery.submit(self.user)
        self.assertEqual(self.delivery.docstatus, self.model_cls.DocStatus.SUBMITTED)

    def test_allow_permission_still_overrides_an_outstanding_balance(self):
        self.delivery.recalculate_pending()
        self.delivery.allow_permission = True
        self.delivery.save()
        self.delivery.submit(self.user)
        self.assertEqual(self.delivery.docstatus, self.model_cls.DocStatus.SUBMITTED)
