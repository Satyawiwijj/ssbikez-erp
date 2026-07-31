"""
Tier 9b main-nav batch round 18 (2026-08-01) -- the last real field gaps.
See docs/audit/TIER9B_MAIN_NAV_FINDINGS.md and docs/audit/DEVIATIONS.md.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch
from masters.models import Supplier
from service.test_tier9b_batch import _customer, _register_no


class VASTypeMasterTests(TestCase):
    def test_branch_and_reference_number_on_all_three_type_masters(self):
        from vas.models import AMCType, RSAType, WarrantyType
        branch = Branch.objects.create(branch_name='T9B18 Branch')
        amc = AMCType.objects.create(code='T9B18-AMC', name='Gold AMC', branch=branch,
                                     reference_number='REF-A1')
        rsa = RSAType.objects.create(code='T9B18-RSA', name='RSA 1Y', branch=branch,
                                     reference_number='REF-R1')
        war = WarrantyType.objects.create(code='T9B18-WAR', name='PP 2Y', branch=branch,
                                          reference_number='REF-W1')
        for obj, ref in ((amc, 'REF-A1'), (rsa, 'REF-R1'), (war, 'REF-W1')):
            obj.refresh_from_db()
            self.assertEqual(obj.branch, branch)
            self.assertEqual(obj.reference_number, ref)

    def test_vas_supplier_invoice_item_scheduling_fields(self):
        from vas.models import AMCType, VASSupplierInvoice, VASSupplierInvoiceItem
        branch = Branch.objects.create(branch_name='T9B18 Inv Branch')
        inv = VASSupplierInvoice.objects.create(
            supplier=Supplier.objects.create(supplier_name='T9B18 VAS Vendor'),
            invoice_date=date(2026, 8, 1),
        )
        item = VASSupplierInvoiceItem.objects.create(
            invoice=inv, amc_type=AMCType.objects.create(code='T9B18-A2', name='A2'),
            quantity=5, rate=Decimal('1000'), amount=Decimal('5000'),
            expected_date=date(2026, 8, 10), pending_amount=Decimal('2000'),
            pay_now=True, branch=branch, update_quantity=3,
        )
        item.refresh_from_db()
        self.assertEqual(item.expected_date, date(2026, 8, 10))
        self.assertEqual(item.pending_amount, Decimal('2000'))
        self.assertTrue(item.pay_now)
        self.assertEqual(item.update_quantity, 3)


class UsedVehicleTailTests(TestCase):
    def test_advance_payment_entry_tracking(self):
        from masters.models import BankDraftType
        from used_vehicles.models import UsedVehicleAdvancePayment, UsedVehicleSale
        reg = _register_no('50')
        sale = UsedVehicleSale.objects.create(
            vehicle_number=reg, customer=_customer('50'), sale_amount=Decimal('50000'),
            delivery_date=date(2026, 8, 1),
        )
        adv = UsedVehicleAdvancePayment.objects.create(
            sale=sale, date=date(2026, 8, 1), amount=Decimal('5000'),
            payment_entry_id='PE-1', advance_entry_status='Confirmed',
            draft_type=BankDraftType.objects.create(name='T9B18 Draft'),
            swipe_charges=Decimal('50'), ref_no='REF-9', ref_date=date(2026, 8, 2),
        )
        adv.refresh_from_db()
        self.assertEqual(adv.payment_entry_id, 'PE-1')
        self.assertEqual(adv.swipe_charges, Decimal('50'))
        self.assertEqual(adv.ref_date, date(2026, 8, 2))

    def test_fitting_stock_location(self):
        from masters.models import Bin, Rack, Warehouse
        from used_vehicles.models import UsedVehicleFitting, UsedVehicleSale
        reg = _register_no('51')
        sale = UsedVehicleSale.objects.create(
            vehicle_number=reg, customer=_customer('51'), sale_amount=Decimal('50000'),
            delivery_date=date(2026, 8, 1),
        )
        wh = Warehouse.objects.create(name='T9B18 WH')
        rack = Rack.objects.create(name='R1', warehouse=wh)
        fit = UsedVehicleFitting.objects.create(
            sale=sale, item_code='FIT-1', item_name='Mudguard',
            rack=rack, bin=Bin.objects.create(name='B1', rack=rack),
            balance_count=4, uom='Nos',
        )
        fit.refresh_from_db()
        self.assertEqual(fit.rack, rack)
        self.assertEqual(fit.balance_count, 4)
        self.assertEqual(fit.uom, 'Nos')

    def test_rc_book_issue_routing(self):
        from used_vehicles.models import UsedVehicleSale, UsedVechileRCBookIssue
        reg = _register_no('52')
        sale = UsedVehicleSale.objects.create(
            vehicle_number=reg, customer=_customer('52'), sale_amount=Decimal('50000'),
            delivery_date=date(2026, 8, 1),
        )
        frm = Branch.objects.create(branch_name='T9B18 From')
        to = Branch.objects.create(branch_name='T9B18 To')
        issue = UsedVechileRCBookIssue.objects.create(
            sale=sale, rc_number='RC-18',
            issue_type=UsedVechileRCBookIssue.IssueType.BRANCH,
            from_branch=frm, to_branch=to,
            sub_dealer_name=Supplier.objects.create(supplier_name='T9B18 SubDealer'),
        )
        issue.refresh_from_db()
        self.assertEqual(issue.issue_type, 'branch')
        self.assertEqual(issue.from_branch, frm)
        self.assertEqual(issue.to_branch, to)


class MasterTailTests(TestCase):
    def test_bunk_name_mobile_and_service_type_default(self):
        from masters.models import BunkName, ServiceTypeMaster
        b = BunkName.objects.create(name='T9B18 Bunk', mobile_number='9000000123')
        b.refresh_from_db()
        self.assertEqual(b.mobile_number, '9000000123')

        s = ServiceTypeMaster.objects.create(name='Free Service 1', is_default=True)
        s.refresh_from_db()
        self.assertTrue(s.is_default)

    def test_vehicle_service_master_branch(self):
        from customers.models import BikeModel
        from service.models import VehicleServiceMaster
        bm = BikeModel.objects.create(brand='T9B18', model_name='VSM', ex_showroom_price=Decimal('80000'))
        branch = Branch.objects.create(branch_name='T9B18 VSM Branch')
        vsm = VehicleServiceMaster.objects.create(bike_model=bm, branch=branch)
        vsm.refresh_from_db()
        self.assertEqual(vsm.branch, branch)


class InspectionSectionCoverageTests(TestCase):
    """Round 17 built one shared checklist table; round 18 confirms every
    remaining reference per-part section maps onto it via section=others,
    rather than needing 15 more tables."""

    def test_arbitrary_part_sections_all_fit_one_table(self):
        from service.models import VehicleConditionItem
        from used_vehicles.models import UsedVehicleJobCard
        reg = _register_no('53')
        jc = UsedVehicleJobCard.objects.create(register_no=reg)
        for part in ('Oil Seals', 'Packing', 'Handle Bar', 'Number Plate', 'Chain', 'Clutch'):
            VehicleConditionItem.objects.create(
                used_vehicle_job_card=jc, section=VehicleConditionItem.Section.OTHERS,
                item_name=part, condition=VehicleConditionItem.Condition.OK,
            )
        self.assertEqual(jc.condition_items.count(), 6)
        self.assertEqual(
            set(jc.condition_items.values_list('item_name', flat=True)),
            {'Oil Seals', 'Packing', 'Handle Bar', 'Number Plate', 'Chain', 'Clutch'},
        )
