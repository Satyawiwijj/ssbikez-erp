"""Behaviour parity Phase 3m (2026-08-02): the phone-collision gate and the
issue-alteration duplicate row.

`Job Card Creation.before_submit` checks that a phone number being moved onto a
customer is not already someone else's. Django's `Customer.phone` is not unique
and making it so would retroactively invalidate whatever duplicates already
exist, so the check is scoped exactly the way the reference scopes it: it fires
on the change, against other customers, and says nothing about the rest of the
table.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer

UNRELATED = ['floor_supervisor', 'odometer_reading', 'service_type',
             'opening_time', 'closing_time', 'service_appointment', 'branch']


def _user(s):
    return User.objects.create_user(username=f'g3m_{s}', email=f'g3m{s}@example.com',
                                    password='Test-Pass-123!')


def _job_card(tag, phone, **kw):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3M{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3M {tag}', phone=phone),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3M{tag}'))
    return JobCard(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'), **kw)


class PhoneCollisionTests(TestCase):
    """`Given Phone Number Already Exist`."""

    def test_moving_to_a_number_another_customer_holds_is_rejected(self):
        Customer.objects.create(full_name='G3M Incumbent', phone='9700000001')
        jc = _job_card('1', '9700000002', phone_number_change=True,
                       new_phone_number='9700000001')
        with self.assertRaises(ValidationError) as ctx:
            jc.full_clean(exclude=UNRELATED)
        self.assertIn('new_phone_number', ctx.exception.message_dict)
        self.assertIn('already', str(ctx.exception).lower())

    def test_moving_to_an_unused_number_is_accepted(self):
        jc = _job_card('2', '9700000003', phone_number_change=True,
                       new_phone_number='9700000009')
        jc.full_clean(exclude=UNRELATED)

    def test_no_change_requested_means_no_collision_check(self):
        """An existing duplicate elsewhere in the table is not this card's
        problem -- the reference only checks the number being introduced."""
        Customer.objects.create(full_name='G3M Other', phone='9700000004')
        _job_card('3', '9700000004').full_clean(exclude=UNRELATED)


class IssueAlterationDuplicateItemTests(TestCase):
    """`Given Item Code Already In Above.. So Update Quantity..`

    Unlike Counter Sale, the reference compares item code alone here, not
    item-plus-location -- so the constraint is on (alteration, item).
    """

    def _alteration(self, tag):
        from masters.models import Warehouse
        from spares.models import SparesIssueAlteration
        from datetime import date
        return SparesIssueAlteration.objects.create(
            godown=Warehouse.objects.create(name=f'G3M WH {tag}'), date=date(2026, 8, 1))

    def test_the_same_item_cannot_appear_twice(self):
        from spares.models import SparesIssueAlterationItem, SparesItem
        alt = self._alteration('a')
        item = SparesItem.objects.create(item_name='G3M Spare a')
        SparesIssueAlterationItem.objects.create(alteration=alt, item=item,
                                                 quantity=Decimal('1'))
        with self.assertRaises(IntegrityError):
            SparesIssueAlterationItem.objects.create(alteration=alt, item=item,
                                                     quantity=Decimal('2'))

    def test_the_same_item_on_a_different_alteration_is_fine(self):
        from spares.models import SparesIssueAlterationItem, SparesItem
        item = SparesItem.objects.create(item_name='G3M Spare b')
        for tag in ('b1', 'b2'):
            SparesIssueAlterationItem.objects.create(
                alteration=self._alteration(tag), item=item, quantity=Decimal('1'))


class PurchaseItemAlreadyEnforcedTests(TestCase):
    """`Please Select Item Code` on Spares Purchase Invoice needs no gate."""

    def test_a_purchase_invoice_row_cannot_exist_without_an_item(self):
        from spares.models import PurchaseInvoiceItem
        field = PurchaseInvoiceItem._meta.get_field('item')
        self.assertFalse(field.null)
        self.assertFalse(field.blank)


class UsedVehicleOutworkStockTests(TestCase):
    """`Given Item Stock Have Less Count` -- the used-vehicle mirror of the
    spares stock check, against the live StockLedger rather than a row snapshot."""

    def _row(self, tag, quantity, on_hand):
        from datetime import date

        from masters.models import Supplier, Warehouse
        from spares.models import SparesItem, StockLedger
        from used_vehicles.models import (ManufacturingCompany,
                                          UsedVehicleJobCard, UsedVehicleModel,
                                          UsedVehicleOutworkEntryIssue,
                                          UsedVehicleOutworkSpareItem,
                                          UsedVehicleRegisterNo, UsedVehicleSubGroup)
        wh = Warehouse.objects.create(name=f'G3M OW {tag}')
        item = SparesItem.objects.create(item_name=f'G3M OW Spare {tag}')
        StockLedger.objects.create(item=item, warehouse=wh, quantity=Decimal(on_hand))
        model = UsedVehicleModel.objects.create(
            code=f'G3M-UV-{tag}', used_vehicle_name=f'G3M Model {tag}',
            manufacturer=ManufacturingCompany.objects.create(name=f'G3M Mfr {tag}'),
            sub_group=UsedVehicleSubGroup.objects.create(name=f'G3M SG {tag}'))
        jc = UsedVehicleJobCard.objects.create(
            register_no=UsedVehicleRegisterNo.objects.create(
                registration_no=f'G3M-RN-{tag}', used_vehicle=model))
        issue = UsedVehicleOutworkEntryIssue.objects.create(
            job_card=jc, godown=wh,
            vendor_name=Supplier.objects.create(supplier_name=f'G3M OW V {tag}'))
        return UsedVehicleOutworkSpareItem(outwork_issue=issue, item=item,
                                           quantity=Decimal(quantity))

    def test_issuing_more_than_stock_is_rejected(self):
        row = self._row('a', quantity='5', on_hand='2')
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('quantity', ctx.exception.message_dict)

    def test_issuing_within_stock_is_accepted(self):
        self._row('b', quantity='2', on_hand='5').full_clean()
