"""Behaviour parity Phase 3g (2026-08-02): one-per-order-form, VAS stock, and
the sales-order gate.

Two of the remaining families turn out to be the same shape from different
angles:

- **One document per order form.** `Fuel Slip` and `Exchange Sales` both refuse
  a second document against an order form that already has one. The reference
  does it with a server round-trip; Django does it with a partial unique index,
  which is stronger -- it also holds against concurrent writes and bulk loads.
- **Stock before commitment.** `AMC` refuses a package whose plan has no stock
  left, the same shape as the spares stock checks already in place.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer


def _user(s):
    return User.objects.create_user(username=f'g3g_{s}', email=f'g3g{s}@example.com',
                                    password='Test-Pass-123!')


def _order_form(tag):
    from masters.models import OrderFormSeries
    return OrderFormSeries.objects.create(
        order_form_no=f'G3G-{tag}',
        branch=Branch.objects.create(branch_name=f'G3G B {tag}'))


class OnePerOrderFormTests(TestCase):
    """`<order form> Against Fuel Slip Already Created` and the Exchange Sales
    equivalent (`checkExistOFId`)."""

    def _bunk(self, tag):
        from masters.models import BunkName
        return BunkName.objects.create(name=f'G3G Bunk {tag}')

    def _purpose(self, tag):
        from masters.models import FuelFillPurpose
        return FuelFillPurpose.objects.create(purpose_name=f'G3G Purpose {tag}')

    def test_a_second_fuel_slip_for_one_order_form_is_refused(self):
        from accounts.models import FuelSlip
        of = _order_form('fs')
        FuelSlip.objects.create(slip_date=date(2026, 8, 1), order_form=of,
                                bunk_name=self._bunk('a'), purpose=self._purpose('a'),
                                litre=Decimal('5'), amount=Decimal('500'))
        with self.assertRaises(IntegrityError):
            FuelSlip.objects.create(slip_date=date(2026, 8, 2), order_form=of,
                                    bunk_name=self._bunk('b'), purpose=self._purpose('b'),
                                    litre=Decimal('3'), amount=Decimal('300'))

    def test_fuel_slips_without_an_order_form_are_not_constrained(self):
        """The index is partial -- ad-hoc slips with no order form are legitimate
        and must not collide with each other."""
        from accounts.models import FuelSlip
        for n in range(2):
            FuelSlip.objects.create(slip_date=date(2026, 8, 1), bunk_name=self._bunk(n),
                                    purpose=self._purpose(n), litre=Decimal('5'),
                                    amount=Decimal('500'))

    def test_a_second_exchange_sale_for_one_order_form_is_refused(self):
        from sales.models import ExchangeSales
        of = _order_form('es')
        ExchangeSales.objects.create(date=date(2026, 8, 1), order_form=of,
                                     exchange_no='EX-1')
        with self.assertRaises(IntegrityError):
            ExchangeSales.objects.create(date=date(2026, 8, 2), order_form=of,
                                         exchange_no='EX-2')


class AMCStockTests(TestCase):
    """Already enforced, and by the stronger version.

    `AMCPackage.submit` has checked VAS stock since the module was written --
    inside `transaction.atomic()` with `select_for_update()`, so two concurrent
    submits cannot both pass on the last unit. The reference's check is a
    client-side round-trip with no such guarantee. Kept as a regression test:
    a matrix row saying "already enforced" does not stop the lock being
    refactored away, but a failing test does.
    """

    def _package(self, tag, stock):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import VehicleStock
        from vas.models import AMCPackage, AMCType, VASStockLedger
        amc_type = AMCType.objects.create(code=f'G3G-AMC-{tag}', name=f'G3G {tag}',
                                          amc_amount=Decimal('2000'))
        ledger = VASStockLedger.get_or_create_for(amc_type=amc_type)
        ledger.current_stock = stock
        ledger.save()
        bm = BikeModel.objects.create(brand=f'G3G{tag}', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name=f'G3G {tag}', phone=f'95577{tag}'),
            vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3G{tag}'))
        return AMCPackage.objects.create(customer_vehicle=cv, amc_type=amc_type,
                                         start_date=date(2026, 8, 1),
                                         end_date=date(2027, 8, 1), amount=Decimal('2000'),
                                         ss_bikes=True, yamaha=False)

    def test_an_amc_plan_with_no_stock_cannot_submit(self):
        pkg = self._package('1', stock=0)
        with self.assertRaises(ValueError) as ctx:
            pkg.submit(_user('amc1'))
        self.assertIn('stock', str(ctx.exception).lower())

    def test_an_amc_plan_with_stock_submits(self):
        pkg = self._package('2', stock=5)
        pkg.submit(_user('amc2'))
        pkg.refresh_from_db()
        self.assertEqual(pkg.docstatus, pkg.DocStatus.SUBMITTED)


class SalesOrderValidateTests(TestCase):
    """`Please Select Delivery Date` and `Please Select Helmet Type` -- the
    second only when a special helmet was asked for."""

    def _order(self, ph='78001', **kw):
        from sales.models import VehicleSalesOrder
        return VehicleSalesOrder(
            customer=Customer.objects.create(full_name='G3G SO', phone=f'955{ph}'),
            booking_amount=Decimal('1000'), total_amount=Decimal('90000'), **kw)

    def test_a_delivery_date_is_required(self):
        obj = self._order()
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['order_number'])
        self.assertIn('delivery_date', ctx.exception.message_dict)

    def test_a_special_helmet_needs_a_helmet_name(self):
        obj = self._order('78002', delivery_date=date(2026, 9, 1), special_helmet=True)
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['order_number'])
        self.assertIn('helmet_name', ctx.exception.message_dict)

    def test_a_special_helmet_with_a_name_is_accepted(self):
        obj = self._order('78003', delivery_date=date(2026, 9, 1),
                          special_helmet=True, helmet_name='Vega Crux')
        obj.full_clean(exclude=['order_number'])

    def test_no_special_helmet_needs_no_name(self):
        obj = self._order('78004', delivery_date=date(2026, 9, 1))
        obj.full_clean(exclude=['order_number'])


class UsedVehicleOutworkReturnTests(TestCase):
    """Mirror of the service-side gate fixed in Phase 3e."""

    def test_payment_type_is_required(self):
        from used_vehicles.models import UsedVehicleOutworkEntryReturn
        obj = UsedVehicleOutworkEntryReturn(entry_date=date(2026, 8, 1))
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['outwork_issue', 'job_card'])
        self.assertIn('payment_type', ctx.exception.message_dict)


class StockAlreadyEnforcedTests(TestCase):
    """The per-row stock check needs no new code -- and Django's version is the
    stronger one.

    The reference compares against a `stock_balance` value copied onto the row
    when the item was picked; Django reads the live StockLedger at submit. A row
    whose snapshot went stale between picking and saving passes the reference's
    check and fails Django's.
    """

    def test_issuing_more_than_stock_is_refused(self):
        from masters.models import Warehouse
        from spares.models import (SparesIssueAlteration, SparesIssueAlterationItem,
                                   SparesItem)
        alt = SparesIssueAlteration.objects.create(
            godown=Warehouse.objects.create(name='G3G WH'), date=date(2026, 8, 1))
        SparesIssueAlterationItem.objects.create(
            alteration=alt, item=SparesItem.objects.create(item_name='G3G Spare'),
            quantity=Decimal('5'))
        with self.assertRaises(ValueError) as ctx:
            alt.submit(_user('sia'))
        self.assertIn('insufficient stock', str(ctx.exception).lower())
