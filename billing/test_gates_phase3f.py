"""Behaviour parity Phase 3f (2026-08-02): the used-vehicle mirrors and the
duplicate family.

The used-vehicle module repeats rules the new-vehicle module already has --
the reference literally duplicates the doctype and its client script. Where the
Django models mirror each other, so should the gates; a rule enforced on new
vehicles and not on used ones is worse than one enforced on neither, because it
reads as covered.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer
from masters.models import Rack, Warehouse


def _user(s):
    return User.objects.create_user(username=f'g3f_{s}', email=f'g3f{s}@example.com',
                                    password='Test-Pass-123!')


class UsedVehicleFinanceEntryTests(TestCase):
    """Mirror of `SalesFinanceEntry` (Phase 3c): an empty disbursement batch."""

    def test_an_empty_entry_cannot_submit(self):
        from used_vehicles.models import UsedVehicleSalesFinanceEntry
        entry = UsedVehicleSalesFinanceEntry.objects.create(entry_date=date(2026, 8, 1))
        with self.assertRaises(ValueError) as ctx:
            entry.submit(_user('uvfe'))
        self.assertIn('at least one', str(ctx.exception).lower())


class UsedVehicleFinalInspectionTests(TestCase):
    """Mirror of `FinalInspection` (Phase 3c): rework and complaint completion."""

    def _inspection(self, tag, rework=False):
        from used_vehicles.models import (UsedVehicleFinalInspection, UsedVehicleJobCard,
                                          UsedVehicleRegisterNo)
        from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                          UsedVehicleSubGroup)
        model = UsedVehicleModel.objects.create(
            code=f'G3F-UV-{tag}', used_vehicle_name=f'G3F Model {tag}',
            manufacturer=ManufacturingCompany.objects.create(name=f'G3F Mfr {tag}'),
            sub_group=UsedVehicleSubGroup.objects.create(name=f'G3F SG {tag}'))
        jc = UsedVehicleJobCard.objects.create(
            register_no=UsedVehicleRegisterNo.objects.create(
                registration_no=f'G3F-RN-{tag}', used_vehicle=model))
        self.job_card = jc
        return UsedVehicleFinalInspection.objects.create(job_card=jc, rework=rework)

    def _complaint(self, inspection, status):
        from masters.models import JobcardComplaintMaster
        from used_vehicles.models import UsedVehicleComplaintDetail
        return UsedVehicleComplaintDetail.objects.create(
            final_inspection=inspection,
            customer_complaint=JobcardComplaintMaster.objects.create(
                name_text=f'G3F C {inspection.pk}{status}'),
            status=status)

    def test_rework_still_flagged_blocks_submit(self):
        fi = self._inspection('1', rework=True)
        with self.assertRaises(ValueError) as ctx:
            fi.submit(_user('uvfi1'))
        self.assertIn('rework', str(ctx.exception).lower())

    def test_an_incomplete_complaint_blocks_submit(self):
        fi = self._inspection('2')
        self._complaint(fi, 'pending')
        with self.assertRaises(ValueError) as ctx:
            fi.submit(_user('uvfi2'))
        self.assertIn('complaint', str(ctx.exception).lower())

    def test_a_clean_inspection_submits(self):
        fi = self._inspection('3')
        self._complaint(fi, 'completed')
        fi.submit(_user('uvfi3'))
        fi.refresh_from_db()
        self.assertEqual(fi.docstatus, fi.DocStatus.SUBMITTED)


class DuplicateRowTests(TestCase):
    """`Duplicate Spare found in Items table. Each Spare must be unique.`"""

    def test_the_same_spare_cannot_appear_twice_on_one_quote_request(self):
        from django.db import IntegrityError
        from spares.models import RequestSupplierQuote, RequestSupplierQuoteItem, SparesItem
        rsq = RequestSupplierQuote.objects.create(date=date(2026, 8, 1))
        spare = SparesItem.objects.create(item_name='G3F Filter')
        RequestSupplierQuoteItem.objects.create(request=rsq, spare=spare, qty=Decimal('2'))
        with self.assertRaises(IntegrityError):
            RequestSupplierQuoteItem.objects.create(request=rsq, spare=spare, qty=Decimal('3'))

    def test_the_same_spare_on_a_different_request_is_fine(self):
        from spares.models import RequestSupplierQuote, RequestSupplierQuoteItem, SparesItem
        spare = SparesItem.objects.create(item_name='G3F Plug')
        for n in range(2):
            rsq = RequestSupplierQuote.objects.create(date=date(2026, 8, 1))
            RequestSupplierQuoteItem.objects.create(request=rsq, spare=spare, qty=Decimal('1'))


class PrimaryRackBinTests(TestCase):
    """`Need One Primary Rack and Bin... Please Check Atleast One Is Primary Check Box`.

    A spare stored in several rack/bin locations needs one nominated as primary,
    or picking has nowhere to default to. Django had no notion of a primary
    location at all -- this adds the field as well as the rule.
    """

    def _item(self, tag):
        from spares.models import SparesItem
        return SparesItem.objects.create(item_name=f'G3F Item {tag}')

    def _rack(self, tag):
        return Rack.objects.create(name=f'G3F Rack {tag}',
                                   warehouse=Warehouse.objects.create(name=f'G3F WH {tag}'))

    def test_a_lone_location_is_primary_by_default(self):
        from spares.models import ItemRackBin
        rb = ItemRackBin.objects.create(item=self._item('1'), rack=self._rack('1'))
        self.assertTrue(rb.is_primary, 'the only location must default to primary')

    def test_an_item_with_no_primary_location_is_rejected(self):
        from spares.models import ItemRackBin, SparesItem
        item = self._item('2')
        ItemRackBin.objects.create(item=item, rack=self._rack('2a'), is_primary=False)
        ItemRackBin.objects.create(item=item, rack=self._rack('2b'), is_primary=False)
        with self.assertRaises(ValidationError) as ctx:
            SparesItem.objects.get(pk=item.pk).clean()
        self.assertIn('primary', str(ctx.exception).lower())

    def test_an_item_with_a_primary_location_is_accepted(self):
        from spares.models import ItemRackBin, SparesItem
        item = self._item('3')
        ItemRackBin.objects.create(item=item, rack=self._rack('3a'), is_primary=True)
        ItemRackBin.objects.create(item=item, rack=self._rack('3b'), is_primary=False)
        SparesItem.objects.get(pk=item.pk).clean()      # must not raise

    def test_an_item_with_no_locations_at_all_is_not_gated(self):
        """A spare that is not stocked anywhere yet has nothing to nominate."""
        from spares.models import SparesItem
        SparesItem.objects.get(pk=self._item('4').pk).clean()


class AlreadyEnforcedDuplicateTests(TestCase):
    """`Item Code already exist` needs no gate -- and could not be violated if it did."""

    def test_spares_item_codes_are_generated_and_unique(self):
        from spares.models import SparesItem
        a = SparesItem.objects.create(item_name='G3F A')
        b = SparesItem.objects.create(item_name='G3F B')
        self.assertNotEqual(a.item_code, b.item_code)
        self.assertTrue(SparesItem._meta.get_field('item_code').unique)
        self.assertFalse(SparesItem._meta.get_field('item_code').editable,
                         'a user-editable code could collide; a generated one cannot')
