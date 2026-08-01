"""
Behaviour-parity Phase 2 (2026-08-01): the remaining validation gates.

Pass 1 marked 25 gates ENFORCEMENT-FOUND, which only ever meant "enforcement
code exists near this model". Reading the reference's actual condition for the
19 not yet examined found 3 genuinely unenforced. The rest were already correct
-- the RSA/Warranty/AMC stock gates raise ValueError in submit(), and Add Used
Vehicle's duplicate check is a unique=True constraint -- or have no Django
obligation.

Reference conditions (docs/audit/BEHAVIOUR_MATRIX.csv):

  New Vehicle Delivery Note.before_submit
      is_fitting set AND linked Vehicle Fittings still Draft -> block
      pending_amount > 0 AND NOT allow_permission AND NOT finance_approved -> block

  Number Receipt Entry Creation.before_save
      total == 0 -> block ("Couldn't Save Zero Total Amount Forms")
      payment_type not selected -> block

  Exchange Vehicle Dealer.before_save
      duplicate registration_number across item rows -> block
      any row with vehicle_amount < vehicle_value -> block
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Supplier, Warehouse
from sales.models import VehicleSalesOrder


def _user(s):
    return User.objects.create_user(username=f'p2_{s}', email=f'p2{s}@example.com',
                                    password='Test-Pass-123!')


def _order(s):
    c = Customer.objects.create(full_name=f'P2 {s}', phone=f'966000{s}')
    return VehicleSalesOrder.objects.create(customer=c, booking_amount=Decimal('1000'),
                                            total_amount=Decimal('70000'))


def _fitting(tag, submitted_by=None):
    """VehicleFittings requires order_form, date, warehouse, vehicle_name, customer."""
    from masters.models import OrderFormSeries
    from sales.models import VehicleFittings
    br = Branch.objects.create(branch_name=f'P2 FB {tag}')
    f = VehicleFittings.objects.create(
        order_form=OrderFormSeries.objects.create(order_form_no=f'P2-ORD-{tag}', branch=br),
        date=date(2026, 8, 1),
        warehouse=Warehouse.objects.create(name=f'P2 FWH {tag}'),
        vehicle_name=BikeModel.objects.create(
            brand='P2', model_name=f'F{tag}', ex_showroom_price=Decimal('80000')),
        customer=Customer.objects.create(full_name=f'P2 Fit {tag}', phone=f'96601{tag}'),
    )
    if submitted_by:
        f.submit(submitted_by)
    return f


class DeliveryNoteSubmitGateTests(TestCase):
    def _delivery(self, s, **kw):
        from sales.models import VehicleDelivery
        d = dict(sales_order=_order(s), delivery_date=date(2026, 8, 1))
        d.update(kw)
        return VehicleDelivery.objects.create(**d)

    def test_pending_amount_blocks_submit(self):
        d = self._delivery('a', pending_amount=Decimal('2500'))
        with self.assertRaises(ValueError) as ctx:
            d.submit(_user('a'))
        self.assertIn('pending', str(ctx.exception).lower())

    def test_allow_permission_overrides_pending_amount(self):
        d = self._delivery('b', pending_amount=Decimal('2500'), allow_permission=True)
        d.submit(_user('b'))
        d.refresh_from_db()
        self.assertEqual(d.docstatus, d.DocStatus.SUBMITTED)

    def test_finance_approved_also_overrides(self):
        # The reference accepts EITHER override: allow_permission OR finance_approved.
        d = self._delivery('c', pending_amount=Decimal('2500'), finance_approved=True)
        d.submit(_user('c'))
        d.refresh_from_db()
        self.assertEqual(d.docstatus, d.DocStatus.SUBMITTED)

    def test_draft_fitting_blocks_submit_when_is_fitting_set(self):
        fitting = _fitting('1')                       # left in Draft
        d = self._delivery('d', is_fitting=True, fitting=fitting)
        with self.assertRaises(ValueError) as ctx:
            d.submit(_user('d'))
        self.assertIn('fitting', str(ctx.exception).lower())

    def test_submitted_fitting_allows_submit(self):
        u = _user('e')
        fitting = _fitting('2', submitted_by=u)
        d = self._delivery('e', is_fitting=True, fitting=fitting)
        d.submit(u)
        d.refresh_from_db()
        self.assertEqual(d.docstatus, d.DocStatus.SUBMITTED)

    def test_clean_delivery_submits(self):
        d = self._delivery('f')
        d.submit(_user('f'))
        d.refresh_from_db()
        self.assertEqual(d.docstatus, d.DocStatus.SUBMITTED)


class NumberReceiptEntryGateTests(TestCase):
    def _receipt(self, tag, **kw):
        from rto.models import NumberOrderEntryCreation, NumberReceiptEntryCreation
        agent = Supplier.objects.create(supplier_name=f'P2 Agent {tag}')
        oe = NumberOrderEntryCreation.objects.create(sales_order=_order(tag), agent=agent)
        r = NumberReceiptEntryCreation(order_entry=oe, agent=agent, **kw)
        r.save()          # save() derives `total` from rate + GST
        return r

    def test_zero_total_is_rejected(self):
        r = self._receipt('1', rate=Decimal('0'), payment_type='cash')
        with self.assertRaises(ValidationError) as ctx:
            r.clean()
        self.assertIn('total', ctx.exception.error_dict)

    def test_missing_payment_type_is_rejected(self):
        r = self._receipt('2', rate=Decimal('500'), payment_type='')
        with self.assertRaises(ValidationError) as ctx:
            r.clean()
        self.assertIn('payment_type', ctx.exception.error_dict)

    def test_valid_receipt_passes(self):
        r = self._receipt('3', rate=Decimal('500'), payment_type='cash')
        r.clean()          # must not raise


class ExchangeVehicleDealerGateTests(TestCase):
    def _transfer(self, s):
        from sales.models import Dealer, ExchangeVehicleDealer
        return ExchangeVehicleDealer.objects.create(
            date=date(2026, 8, 1),
            from_warehouse=Warehouse.objects.create(name=f'P2 WH A{s}'),
            to_warehouse=Warehouse.objects.create(name=f'P2 WH B{s}'),
            dealer=Dealer.objects.create(
                dealer_name=f'P2 Dealer {s}',
                branch=Branch.objects.create(branch_name=f'P2 DBranch {s}'),
                warehouse=Warehouse.objects.create(name=f'P2 DWH {s}')),
        )

    def _reg(self, s):
        from service.test_tier9b_batch import _register_no
        return _register_no(f'7{s}')

    def test_duplicate_registration_number_across_rows_is_rejected(self):
        from sales.models import ExchangeVehicleDealerItem
        t = self._transfer('1')
        reg = self._reg('1')
        for _ in range(2):
            ExchangeVehicleDealerItem.objects.create(
                transfer=t, registration_number=reg,
                vehicle_amount=Decimal('100'), vehicle_value=Decimal('100'),
            )
        with self.assertRaises(ValidationError) as ctx:
            t.clean()
        self.assertIn('duplicate', str(ctx.exception).lower())

    def test_vehicle_amount_below_value_is_rejected(self):
        from sales.models import ExchangeVehicleDealerItem
        t = self._transfer('2')
        ExchangeVehicleDealerItem.objects.create(
            transfer=t, registration_number=self._reg('2'),
            vehicle_amount=Decimal('900'), vehicle_value=Decimal('1000'),
        )
        with self.assertRaises(ValidationError) as ctx:
            t.clean()
        self.assertIn('greater', str(ctx.exception).lower())

    def test_valid_transfer_passes(self):
        from sales.models import ExchangeVehicleDealerItem
        t = self._transfer('3')
        ExchangeVehicleDealerItem.objects.create(
            transfer=t, registration_number=self._reg('3'),
            vehicle_amount=Decimal('1200'), vehicle_value=Decimal('1000'),
        )
        ExchangeVehicleDealerItem.objects.create(
            transfer=t, registration_number=self._reg('4'),
            vehicle_amount=Decimal('1000'), vehicle_value=Decimal('1000'),
        )
        t.clean()          # must not raise


class AlreadyEnforcedGatesTests(TestCase):
    """Guard the gates this pass found already correct, so they stay correct."""

    def test_rsa_package_requires_stock_to_submit(self):
        from customer_vehicles.models import CustomerVehicle
        from vas.models import RSAPackage, RSAType
        bm = BikeModel.objects.create(brand='P2', model_name='R', ex_showroom_price=Decimal('80000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no='P2RSA01')
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name='P2 RSA', phone='9660091'), vehicle=veh)
        pkg = RSAPackage.objects.create(
            customer_vehicle=cv, rsa_type=RSAType.objects.create(code='P2-RSA', name='RSA'),
            start_date=date(2026, 8, 1), end_date=date(2027, 8, 1), amount=Decimal('1000'),
        )
        with self.assertRaises(ValueError) as ctx:
            pkg.submit(_user('rsa'))
        self.assertIn('stock', str(ctx.exception).lower())

    def test_used_vehicle_model_code_is_unique(self):
        from django.db import IntegrityError, transaction
        from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                          UsedVehicleSubGroup)
        mfr = ManufacturingCompany.objects.create(name='P2 Mfr')
        sg = UsedVehicleSubGroup.objects.create(name='P2 SG')
        UsedVehicleModel.objects.create(code='P2-DUP', manufacturer=mfr,
                                        used_vehicle_name='A', sub_group=sg)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                UsedVehicleModel.objects.create(code='P2-DUP', manufacturer=mfr,
                                                used_vehicle_name='B', sub_group=sg)
