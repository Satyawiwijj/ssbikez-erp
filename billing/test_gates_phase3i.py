"""Behaviour parity Phase 3i (2026-08-02): disbursement ceilings and the
counter-sale duplicate row.

`Used Vehicle Sales Finance` caps the disbursement two ways -- it cannot exceed
the loan sanctioned, and it cannot exceed what the customer still owes on the
sale. Django had `loan_amount` but no `disbursement_amount` on the used-vehicle
loan at all, so neither cap could have been enforced; the new-vehicle
`FinanceLoan` has carried that field since it was written.

`Counter Sale` refuses the same item at the same rack and bin twice, telling the
user to update the quantity instead. Two rows for one location is not extra
stock movement, it is a double-count waiting to happen.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from customers.models import Customer
from masters.models import Bin, Rack, Warehouse


class UsedVehicleDisbursementCapTests(TestCase):
    """`Disbursement Amount Could't be Greater than Loan Amount` and
    `Disbursement_amount Amount Could't be Greater than Balance Payment`."""

    def _loan(self, tag, loan='70000', balance='60000', disbursed='60000'):
        from used_vehicles.models import (ManufacturingCompany, UsedVehicleFinanceLoan,
                                          UsedVehicleModel, UsedVehicleRegisterNo,
                                          UsedVehicleSale, UsedVehicleSubGroup)
        model = UsedVehicleModel.objects.create(
            code=f'G3I-UV-{tag}', used_vehicle_name=f'G3I Model {tag}',
            manufacturer=ManufacturingCompany.objects.create(name=f'G3I Mfr {tag}'),
            sub_group=UsedVehicleSubGroup.objects.create(name=f'G3I SG {tag}'))
        sale = UsedVehicleSale.objects.create(
            customer=Customer.objects.create(full_name=f'G3I {tag}', phone=f'95544{tag}'),
            vehicle_number=UsedVehicleRegisterNo.objects.create(
                registration_no=f'TN-G3I-{tag}', used_vehicle=model),
            delivery_date=date(2026, 8, 1),
            sale_amount=Decimal('90000'), balance_amount=Decimal(balance))
        return UsedVehicleFinanceLoan(sale=sale, bank_name='G3I Bank',
                                      loan_amount=Decimal(loan),
                                      disbursement_amount=Decimal(disbursed))

    def test_disbursing_more_than_the_loan_is_rejected(self):
        loan = self._loan('1', loan='70000', balance='90000', disbursed='80000')
        with self.assertRaises(ValidationError) as ctx:
            loan.full_clean()
        self.assertIn('disbursement_amount', ctx.exception.message_dict)
        self.assertIn('loan', str(ctx.exception).lower())

    def test_disbursing_more_than_the_outstanding_balance_is_rejected(self):
        loan = self._loan('2', loan='90000', balance='50000', disbursed='70000')
        with self.assertRaises(ValidationError) as ctx:
            loan.full_clean()
        self.assertIn('disbursement_amount', ctx.exception.message_dict)
        self.assertIn('balance', str(ctx.exception).lower())

    def test_disbursing_within_both_caps_is_accepted(self):
        self._loan('3', loan='70000', balance='70000', disbursed='60000').full_clean()

    def test_a_loan_with_no_disbursement_yet_is_not_gated(self):
        """An approved-but-undisbursed loan is a normal intermediate state."""
        self._loan('4', disbursed='0').full_clean()


class CounterSaleDuplicateRowTests(TestCase):
    """`Given Item Code Already In Above.. So Update Quantity..`

    Two rows for the same item at the same rack and bin are not extra stock
    movement, they are a double-count waiting to happen. Enforced as a DB
    constraint rather than a client check, so it also holds for imports.
    """

    def _sale_and_item(self, tag):
        from spares.models import CounterSale, SparesItem
        wh = Warehouse.objects.create(name=f'G3I WH {tag}')
        sale = CounterSale.objects.create(godown=wh, date=date(2026, 8, 1),
                                          total_qty=Decimal('2'),
                                          total_amount=Decimal('400'))
        rack = Rack.objects.create(name=f'G3I R {tag}', warehouse=wh)
        return sale, SparesItem.objects.create(item_name=f'G3I Spare {tag}'), rack

    def test_the_same_item_at_the_same_location_cannot_repeat(self):
        from spares.models import CounterSaleItem
        sale, item, rack = self._sale_and_item('a')
        bin_ = Bin.objects.create(name='G3I B a', rack=rack)
        CounterSaleItem.objects.create(sale=sale, item=item, rack=rack, bin=bin_,
                                       quantity=Decimal('1'), rate=Decimal('100'))
        with self.assertRaises(IntegrityError):
            CounterSaleItem.objects.create(sale=sale, item=item, rack=rack, bin=bin_,
                                           quantity=Decimal('1'), rate=Decimal('100'))

    def test_the_same_item_at_a_different_bin_is_allowed(self):
        """Different physical locations are genuinely different picks."""
        from spares.models import CounterSaleItem
        sale, item, rack = self._sale_and_item('b')
        for n in range(2):
            CounterSaleItem.objects.create(
                sale=sale, item=item, rack=rack,
                bin=Bin.objects.create(name=f'G3I B b{n}', rack=rack),
                quantity=Decimal('1'), rate=Decimal('100'))

    def test_the_same_item_on_a_different_sale_is_allowed(self):
        from spares.models import CounterSaleItem
        for tag in ('c1', 'c2'):
            sale, item, rack = self._sale_and_item(tag)
            CounterSaleItem.objects.create(sale=sale, item=item, rack=rack,
                                           quantity=Decimal('1'), rate=Decimal('100'))
