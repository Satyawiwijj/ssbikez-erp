"""
Tier 9b main-nav batch round 15 (2026-07-30) -- one test module covering the
11-doctype batch fixed in a single pass, rather than scattering one class per
app. See docs/audit/TIER9B_MAIN_NAV_FINDINGS.md and docs/audit/DEVIATIONS.md.
"""
from datetime import date, time
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch, User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, FinanceCompany, ModeOfPayment, Supplier, Warehouse
from sales.models import VehicleSalesOrder


def _customer(sfx):
    return Customer.objects.create(full_name=f'T9B15 {sfx}', phone=f'955000{sfx}')


def _order(sfx):
    return VehicleSalesOrder.objects.create(
        customer=_customer(sfx), booking_amount=Decimal('1000'), total_amount=Decimal('70000'),
    )


def _register_no(sfx):
    """UsedVehicleRegisterNo needs a real used-vehicle model chain behind it."""
    from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                      UsedVehicleRegisterNo, UsedVehicleSubGroup)
    mfr = ManufacturingCompany.objects.create(name=f'T9B15 Mfr {sfx}')
    sg = UsedVehicleSubGroup.objects.create(name=f'T9B15 SG {sfx}')
    model = UsedVehicleModel.objects.create(
        code=f'T9B15-UVM-{sfx}', manufacturer=mfr, used_vehicle_name=f'T9B15 Bike {sfx}', sub_group=sg,
    )
    return UsedVehicleRegisterNo.objects.create(registration_no=f'T9B15-UV-{sfx}', used_vehicle=model)


class UsedVehicleInvoiceTier9bTests(TestCase):
    def test_financial_breakdown_and_advance_child(self):
        from used_vehicles.models import (UsedVehicleInvoice, UsedVehicleInvoiceAdvancePayment,
                                          UsedVehicleSale)
        reg = _register_no('01')
        sale = UsedVehicleSale.objects.create(
            vehicle_number=reg, customer=_customer('01'), sale_amount=Decimal('50000'),
            delivery_date=date(2026, 8, 1),
        )
        inv = UsedVehicleInvoice.objects.create(
            sale=sale, subtotal=Decimal('50000'), final_amount=Decimal('50000'), invoice_date=date(2026, 8, 1),
            has_exchange=True, finance_closing=UsedVehicleInvoice.FinanceClosing.YES,
            exchange_amount=Decimal('5000'), item_qty=1, base_rate=Decimal('48000'),
            additional_discount=Decimal('500'), delivery_discount=Decimal('250'),
            advance_payment=Decimal('10000'), finance_amount=Decimal('30000'),
            invoice_paid_amount=Decimal('40000'), balance_amount=Decimal('10000'),
        )
        UsedVehicleInvoiceAdvancePayment.objects.create(
            invoice=inv, payment_date=date(2026, 7, 20), payment_mode='Cash',
            reference_no='ADV-01', amount=Decimal('10000'),
        )
        inv.refresh_from_db()
        self.assertTrue(inv.has_exchange)
        self.assertEqual(inv.exchange_amount, Decimal('5000'))
        self.assertEqual(inv.balance_amount, Decimal('10000'))
        self.assertEqual(inv.advance_payment_details.count(), 1)


class UsedVehicleServiceInvoiceTier9bTests(TestCase):
    def test_snapshot_fields(self):
        from used_vehicles.models import UsedVehicleJobCard, UsedVehicleServiceInvoice
        reg = _register_no('02')
        jc = UsedVehicleJobCard.objects.create(register_no=reg)
        cust = _customer('02')
        inv = UsedVehicleServiceInvoice.objects.create(
            job_card=jc, invoice_date=date(2026, 8, 1), warehouse_status='In Stock',
            vehicle_no='TN01AB1234', vehicle_name='Activa 6G', party_name=cust,
            email='t9b15@example.com',
        )
        inv.refresh_from_db()
        self.assertEqual(inv.party_name, cust)
        self.assertEqual(inv.vehicle_no, 'TN01AB1234')
        self.assertEqual(inv.warehouse_status, 'In Stock')


class SalesAppointmentTier9bTests(TestCase):
    def test_new_fields_and_submittable(self):
        from sales.models import SalesAppointment, SalesEnquiry
        enquiry = SalesEnquiry.objects.create(customer=_customer('03'))
        appt = SalesAppointment.objects.create(
            enquiry=enquiry, appointment_date='2026-08-05T10:00:00Z',
            appointment_time=time(10, 0), name1='Walk-in Ravi', duplicate_data=True,
        )
        appt.refresh_from_db()
        self.assertEqual(appt.appointment_time, time(10, 0))
        self.assertEqual(appt.name1, 'Walk-in Ravi')
        self.assertTrue(appt.duplicate_data)
        self.assertEqual(appt.docstatus, appt.DocStatus.DRAFT)


class NumberReceiptEntryTier9bTests(TestCase):
    def test_payment_fields_and_party_child(self):
        from rto.models import (NumberOrderEntryCreation, NumberReceiptEntryCreation,
                                NumberReceiptEntryItem, RegistrationArea)
        order = _order('04')
        agent = Supplier.objects.create(supplier_name='T9B15 Agent')
        area = RegistrationArea.objects.create(name='T9B15 Area')
        oe = NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent)
        rec = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'),
            pay_mode=ModeOfPayment.objects.create(name='T9B15 Cash'),
            registration_area=area, invoice_no='RCPT-01',
            pending_amount=Decimal('100'), payment_status='paid', rate=Decimal('500'),
        )
        NumberReceiptEntryItem.objects.create(
            receipt_entry=rec, sales_order=order, party_name='Ravi', amount=Decimal('500'),
        )
        rec.refresh_from_db()
        self.assertEqual(rec.registration_area, area)
        self.assertEqual(rec.payment_status, 'paid')
        self.assertEqual(rec.items.count(), 1)


class NumberPlateIssueTier9bTests(TestCase):
    def test_new_fields_and_party_child(self):
        from rto.models import (NumberOrderEntryCreation, NumberPlateIssue, NumberPlateIssueItem,
                                NumberReceiptEntryCreation)
        order = _order('05')
        agent = Supplier.objects.create(supplier_name='T9B15 Agent2')
        oe = NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent)
        rec = NumberReceiptEntryCreation.objects.create(order_entry=oe, agent=agent, rate=Decimal('500'))
        branch = Branch.objects.create(branch_name='T9B15 Branch')
        issue = NumberPlateIssue.objects.create(
            receipt_entry=rec, issue_date=date(2026, 8, 2), branch=branch,
            number_plate_count=2, number_plate_fitting_charges=Decimal('150'),
            cash_account=Account.objects.get(name='Cash'),
        )
        NumberPlateIssueItem.objects.create(
            issue=issue, sales_order=order, party_name='Ravi', register_no='TN01AB1234', amount=Decimal('150'),
        )
        issue.refresh_from_db()
        self.assertEqual(issue.branch, branch)
        # branch (document owner) stays distinct from transfer_to_branch (destination)
        self.assertIsNone(issue.transfer_to_branch)
        self.assertEqual(issue.number_plate_count, 2)
        self.assertEqual(issue.items.count(), 1)


class PurchaseOrderTier9bTests(TestCase):
    def test_warehouse_and_remarks(self):
        from spares.models import PurchaseOrder
        wh = Warehouse.objects.create(name='T9B15 WH')
        po = PurchaseOrder.objects.create(
            supplier=Supplier.objects.create(supplier_name='T9B15 Spares Vendor'),
            date=date(2026, 8, 1), warehouse=wh, remarks='Urgent restock',
        )
        po.refresh_from_db()
        self.assertEqual(po.warehouse, wh)
        self.assertEqual(po.remarks, 'Urgent restock')


class BayOutCreationTier9bTests(TestCase):
    def test_new_fields(self):
        from service.models import BayOutCreation, JobCard
        advisor = User.objects.create_user(username='t9b15_adv', email='t9b15adv@example.com', password='Test-Pass-123!')
        bm = BikeModel.objects.create(brand='T9B15', model_name='Bay', ex_showroom_price=Decimal('90000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no='T9B15BAY01')
        cv = CustomerVehicle.objects.create(customer=_customer('06'), vehicle=veh)
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=advisor)
        bay = BayOutCreation.objects.create(
            job_card=jc, remarks='done', date_time='2026-08-01T12:00:00Z',
            vehicle_name='Activa 6G', vehicle_number='TN01AB1234',
            spares_total_amount=Decimal('400'), labour_total_amount=Decimal('300'),
            outwork_total_amount=Decimal('100'), total_amount=Decimal('800'),
        )
        bay.refresh_from_db()
        self.assertEqual(bay.vehicle_number, 'TN01AB1234')
        self.assertEqual(bay.total_amount, Decimal('800'))


class BikeModelTier9bTests(TestCase):
    def test_catalog_fields_and_children(self):
        from customers.models import BikeModelColor, BikeModelSpecialHelmet
        from masters.models import VehicleType
        vt = VehicleType.objects.create(name='Scooter')
        bm = BikeModel.objects.create(
            brand='Honda', model_name='Activa 6G', ex_showroom_price=Decimal('80000'),
            item_code='VEH-0001', item_group='Vehicle', item_subgroup='Scooter',
            vehicle_category=vt, hsn_sac='87112019',
        )
        BikeModelColor.objects.create(bike_model=bm, color_name='Pearl White', color_code='NH-1')
        BikeModelSpecialHelmet.objects.create(bike_model=bm, helmet_name='Honda Full Face', price=Decimal('1500'))
        bm.refresh_from_db()
        self.assertEqual(bm.item_code, 'VEH-0001')
        self.assertEqual(bm.vehicle_category, vt)
        self.assertEqual(bm.hsn_sac, '87112019')
        self.assertEqual(bm.colors.count(), 1)
        self.assertEqual(bm.special_helmets.count(), 1)


class SalesFinanceEntryTier9bTests(TestCase):
    def test_new_doctype_with_child(self):
        from billing.models import FinanceLoan, SalesFinanceEntry, SalesFinanceEntryItem
        order = _order('07')
        loan = FinanceLoan.objects.create(sales_order=order, bank_name='HDFC', loan_amount=Decimal('60000'))
        entry = SalesFinanceEntry.objects.create(
            entry_date=date(2026, 8, 1),
            finance=FinanceCompany.objects.create(name='T9B15 Finance'),
            bank_name=Account.objects.get(name='Cash'),
            payment_type=SalesFinanceEntry.PaymentType.BANK,
            reference_no='TRF-001', reference_date=date(2026, 8, 2),
            payment_status='completed', total_amount=Decimal('60000'),
        )
        SalesFinanceEntryItem.objects.create(entry=entry, finance_loan=loan, amount=Decimal('60000'))
        entry.refresh_from_db()
        self.assertEqual(entry.payment_status, 'completed')
        self.assertEqual(entry.docstatus, entry.DocStatus.DRAFT)
        self.assertEqual(entry.items.count(), 1)
        self.assertEqual(entry.items.first().finance_loan, loan)


class JobCardUpdateApprovalTier9bTests(TestCase):
    def test_new_doctype_and_pre_service_items(self):
        from masters.models import JobCardPreServiceTopic
        from service.models import JobCard, JobCardPreServiceItem, JobCardUpdateApproval
        advisor = User.objects.create_user(username='t9b15_adv2', email='t9b15adv2@example.com', password='Test-Pass-123!')
        bm = BikeModel.objects.create(brand='T9B15b', model_name='Upd', ex_showroom_price=Decimal('90000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no='T9B15UPD01')
        cv = CustomerVehicle.objects.create(customer=_customer('08'), vehicle=veh)
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=advisor)

        appr = JobCardUpdateApproval.objects.create(
            job_card=jc, old_phone_number='9000000001', new_phone_number='9000000002',
            old_address='Old St', address_line_1='New St', city='Chennai',
            state='Tamil Nadu', pincode='600001',
        )
        appr.refresh_from_db()
        self.assertEqual(appr.new_phone_number, '9000000002')
        self.assertEqual(appr.docstatus, appr.DocStatus.DRAFT)

        topic = JobCardPreServiceTopic.objects.create(topic='Engine')
        item = JobCardPreServiceItem.objects.create(
            job_card=jc, topic=topic, item='Engine Oil Level', ok=True, mention_area=True,
        )
        # Independent checkboxes -- a row can legitimately be both ok and mention_area
        self.assertTrue(item.ok)
        self.assertTrue(item.mention_area)
        self.assertFalse(item.bad)
        self.assertEqual(jc.pre_service_items.count(), 1)
