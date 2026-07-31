"""
Tier 9b main-nav batch round 17 (2026-07-30) -- closing the tail.

The headline item is VehicleConditionItem: the reference models the vehicle
inspection checklist as 8 parallel child doctypes repeated across 5 parents
(40 near-identical tables). This collapses them into one table with a section
discriminator and nullable parent FKs -- the same shape already used by
vas.VASStockLedger and used_vehicles.UsedVehicleComplaintDetail.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, VehicleStock
from masters.models import Supplier
from service.test_tier9b_batch import _customer, _order, _register_no


def _job_card(sfx):
    from service.models import JobCard
    advisor = User.objects.create_user(
        username=f't9b17_{sfx}', email=f't9b17{sfx}@example.com', password='Test-Pass-123!',
    )
    bm = BikeModel.objects.create(brand=f'T9B17{sfx}', model_name='M', ex_showroom_price=Decimal('90000'))
    veh = VehicleStock.objects.create(bike_model=bm, chassis_no=f'T9B17CH{sfx}')
    cv = CustomerVehicle.objects.create(customer=_customer(f'4{sfx}'), vehicle=veh)
    return JobCard.objects.create(customer_vehicle=cv, service_advisor=advisor)


class VehicleConditionItemTests(TestCase):
    """One shared checklist table across all 5 reference parents."""

    def test_attaches_to_new_vehicle_job_card(self):
        from service.models import VehicleConditionItem
        jc = _job_card('a')
        VehicleConditionItem.objects.create(
            job_card=jc, section=VehicleConditionItem.Section.ENGINE,
            item_name='Engine Oil', condition=VehicleConditionItem.Condition.OK,
        )
        VehicleConditionItem.objects.create(
            job_card=jc, section=VehicleConditionItem.Section.BRAKE,
            item_name='Front Brake', condition=VehicleConditionItem.Condition.NOT_OK,
            remarks='Pads worn',
        )
        self.assertEqual(jc.condition_items.count(), 2)
        self.assertEqual(jc.condition_items.filter(section='engine').count(), 1)

    def test_attaches_to_used_vehicle_job_card(self):
        from service.models import VehicleConditionItem
        from used_vehicles.models import UsedVehicleJobCard
        reg = _register_no('41')
        uvjc = UsedVehicleJobCard.objects.create(register_no=reg)
        VehicleConditionItem.objects.create(
            used_vehicle_job_card=uvjc, section=VehicleConditionItem.Section.LIGHTS,
            item_name='Headlamp', condition=VehicleConditionItem.Condition.OK,
        )
        self.assertEqual(uvjc.condition_items.count(), 1)

    def test_attaches_to_insurance_claim_and_estimation(self):
        from service.models import InsuranceClaim, InsuranceEstimation, VehicleConditionItem
        jc = _job_card('b')
        claim = InsuranceClaim.objects.create(job_card=jc, claim_number='T9B17-CLM-1', claim_amount=Decimal('0'))
        est = InsuranceEstimation.objects.create(job_card=jc)
        VehicleConditionItem.objects.create(
            insurance_claim=claim, section=VehicleConditionItem.Section.SUPERVISOR_OBSERVATION,
            item_name='Overall damage', remarks='Front fairing cracked',
        )
        VehicleConditionItem.objects.create(
            insurance_estimation=est, section=VehicleConditionItem.Section.FORK,
            item_name='Front Fork', condition=VehicleConditionItem.Condition.NOT_OK,
        )
        self.assertEqual(claim.condition_items.count(), 1)
        self.assertEqual(est.condition_items.count(), 1)

    def test_attaches_to_final_inspection(self):
        from service.models import FinalInspection, VehicleConditionItem
        jc = _job_card('c')
        fi = FinalInspection.objects.create(job_card=jc, final_inspection_remarks='ok')
        VehicleConditionItem.objects.create(
            final_inspection=fi, section=VehicleConditionItem.Section.CABLES,
            item_name='Clutch Cable', condition=VehicleConditionItem.Condition.NA,
        )
        self.assertEqual(fi.condition_items.count(), 1)

    def test_all_eight_reference_sections_are_representable(self):
        from service.models import VehicleConditionItem
        expected = {'engine', 'brake', 'fork', 'lights', 'cables', 'bulbs', 'others',
                    'supervisor_observation'}
        self.assertEqual({c[0] for c in VehicleConditionItem.Section.choices}, expected)


class Round17FieldTests(TestCase):
    def test_exchange_vehicle_identity_fields(self):
        from sales.models import ExchangeVehicle
        order = _order('42')
        ex = ExchangeVehicle.objects.create(
            sales_order=order, entry_date=date(2026, 8, 1),
            exchange_vehicle_name='Old Splendor', party_name='Ravi',
            registration_number='TN01XY9999', engine_number='ENG-9',
            vehicle_amount=Decimal('25000'), rc_book_received='yes',
        )
        ex.refresh_from_db()
        self.assertEqual(ex.registration_number, 'TN01XY9999')
        self.assertEqual(ex.vehicle_amount, Decimal('25000'))
        self.assertEqual(ex.docstatus, ex.DocStatus.DRAFT)

    def test_insurance_claim_and_estimation_fields(self):
        from service.models import InsuranceClaim, InsuranceEstimation
        jc = _job_card('d')
        claim = InsuranceClaim.objects.create(
            job_card=jc, claim_number='T9B17-CLM-2', claim_amount=Decimal('0'),
            claim_date=date(2026, 8, 1),
            has_insurance=True, estimation_cost=Decimal('12000'),
            advance_payment=Decimal('2000'), old_parts_and_new_parts_photo_by_surveyor=True,
            final_approval_by_surveyor=True,
        )
        claim.refresh_from_db()
        self.assertTrue(claim.has_insurance)
        self.assertEqual(claim.estimation_cost, Decimal('12000'))

        est = InsuranceEstimation.objects.create(
            job_card=jc, estimation_date=date(2026, 8, 2),
            estimation_amount=Decimal('11000'), status_change=True,
        )
        est.refresh_from_db()
        self.assertEqual(est.estimation_amount, Decimal('11000'))
        self.assertTrue(est.status_change)

    def test_service_invoice_rollups(self):
        from service.models import ServiceInvoice
        jc = _job_card('e')
        inv = ServiceInvoice.objects.create(
            job_card=jc, warehouse_status='In Stock',
            spares_total_amount=Decimal('500'), labour_total_amount=Decimal('300'),
            outwork_total_amount=Decimal('200'), update_total=Decimal('1000'),
            ledger_voucher_no='LV-1',
        )
        inv.refresh_from_db()
        self.assertEqual(inv.spares_total_amount, Decimal('500'))
        self.assertEqual(inv.ledger_voucher_no, 'LV-1')

    def test_spares_issue_alteration_rollups(self):
        from masters.models import Warehouse
        from spares.models import SparesIssueAlteration
        jc = _job_card('f')
        alt = SparesIssueAlteration.objects.create(
            job_card=jc, date=date(2026, 8, 1),
            godown=Warehouse.objects.create(name='T9B17 Godown'),
            mechanic=Supplier.objects.create(supplier_name='T9B17 Mech'),
            date_time='2026-08-01 10:00', spares_total_amount=Decimal('400'),
            labour_total_amount=Decimal('250'), outwork_total_amount=Decimal('100'),
        )
        alt.refresh_from_db()
        self.assertEqual(alt.spares_total_amount, Decimal('400'))
        self.assertEqual(alt.date_time, '2026-08-01 10:00')

    def test_supplier_payment_bank_cluster(self):
        from billing.models import SupplierPayment
        from masters.models import Account
        pay = SupplierPayment.objects.create(
            supplier=Supplier.objects.create(supplier_name='T9B17 Vendor'),
            payment_date=date(2026, 8, 1), account=Account.objects.get(name='Cash'),
            amount=Decimal('5000'), payment_type='bank', bank_name='HDFC',
            bank_ref_no='NEFT-1', bank_ref_date=date(2026, 8, 1),
            reference_date=date(2026, 8, 2),
        )
        pay.refresh_from_db()
        self.assertEqual(pay.payment_type, 'bank')
        self.assertEqual(pay.bank_ref_no, 'NEFT-1')

    def test_sales_enquiry_finance_terms(self):
        from masters.models import FinanceCompany
        from sales.models import SalesEnquiry
        fin = FinanceCompany.objects.create(name='T9B17 Finance')
        enq = SalesEnquiry.objects.create(
            customer=_customer('43'), name1='Walk-in Ravi',
            down_payment=Decimal('10000'), emi=Decimal('3500'), tenure=24, which_finance=fin,
        )
        enq.refresh_from_db()
        self.assertEqual(enq.down_payment, Decimal('10000'))
        self.assertEqual(enq.tenure, 24)
        self.assertEqual(enq.which_finance, fin)

    def test_spares_item_helmet_cluster(self):
        from spares.models import SparesItem
        item = SparesItem.objects.create(
            item_name='Full Face Helmet', helmet_code='HLM-1',
            helmet_name='Studds Ninja', helmet_rate=Decimal('1500'),
        )
        item.refresh_from_db()
        self.assertEqual(item.helmet_code, 'HLM-1')
        self.assertEqual(item.helmet_rate, Decimal('1500'))

    def test_discount_master_per_document_caps(self):
        from masters.models import DiscountPriceMaster
        d = DiscountPriceMaster.objects.create(
            iym_percentage=Decimal('0'),
            labor_charge_discount=Decimal('10'),
            out_work_return_discount=Decimal('5'),
            spares_issue_alteration_discount=Decimal('7.5'),
        )
        d.refresh_from_db()
        self.assertEqual(d.labor_charge_discount, Decimal('10'))
        self.assertEqual(d.spares_issue_alteration_discount, Decimal('7.5'))
