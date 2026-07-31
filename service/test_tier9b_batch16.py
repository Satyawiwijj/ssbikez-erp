"""
Tier 9b main-nav batch round 16 (2026-07-30) -- the long-tail batch.
See docs/audit/TIER9B_MAIN_NAV_FINDINGS.md and docs/audit/DEVIATIONS.md.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch, User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, Supplier
from sales.models import VehicleSalesOrder
from service.test_tier9b_batch import _customer, _order, _register_no


class Round16NewModelsTests(TestCase):
    def test_delivery_note_feedback_with_answers(self):
        from masters.models import DeliveryNoteFeedbackQuestion
        from sales.models import DeliveryNoteFeedback, DeliveryNoteFeedbackAnswer
        fb = DeliveryNoteFeedback.objects.create(
            customer=_customer('20'), vehicle_code='VC-1', vehicle_name='Activa 6G',
        )
        q = DeliveryNoteFeedbackQuestion.objects.create(question_text='Was the delivery on time?')
        DeliveryNoteFeedbackAnswer.objects.create(feedback=fb, question=q, answer='Yes')
        fb.refresh_from_db()
        self.assertEqual(fb.docstatus, fb.DocStatus.DRAFT)
        self.assertEqual(fb.feed_backs.count(), 1)

    def test_sales_feedback_submittable_with_answers(self):
        from masters.models import SalesFeedbackQuestionMaster
        from sales.models import SalesEnquiry, SalesFeedback, SalesFeedbackAnswer
        enq = SalesEnquiry.objects.create(customer=_customer('21'))
        fb = SalesFeedback.objects.create(enquiry=enq)
        q = SalesFeedbackQuestionMaster.objects.create(question_text='Rate the sales experience')
        SalesFeedbackAnswer.objects.create(feedback=fb, question=q, answer='5')
        fb.refresh_from_db()
        self.assertEqual(fb.docstatus, fb.DocStatus.DRAFT)
        self.assertEqual(fb.feed_backs.count(), 1)

    def test_used_vehicle_sales_finance_entry(self):
        from used_vehicles.models import (UsedVehicleFinanceLoan, UsedVehicleSale,
                                          UsedVehicleSalesFinanceEntry,
                                          UsedVehicleSalesFinanceEntryItem)
        reg = _register_no('22')
        sale = UsedVehicleSale.objects.create(
            vehicle_number=reg, customer=_customer('22'), sale_amount=Decimal('50000'),
            delivery_date=date(2026, 8, 1),
        )
        loan = UsedVehicleFinanceLoan.objects.create(sale=sale, bank_name='HDFC', loan_amount=Decimal('40000'))
        entry = UsedVehicleSalesFinanceEntry.objects.create(
            entry_date=date(2026, 8, 3), bank_name=Account.objects.get(name='Cash'),
            payment_entry=UsedVehicleSalesFinanceEntry.PaymentEntry.BANK,
            reference_no='UVTRF-1', total_amount=Decimal('40000'),
        )
        UsedVehicleSalesFinanceEntryItem.objects.create(entry=entry, finance_loan=loan, amount=Decimal('40000'))
        self.assertEqual(entry.items.count(), 1)
        self.assertEqual(entry.docstatus, entry.DocStatus.DRAFT)

    def test_number_order_entry_party_child(self):
        from rto.models import NumberOrderEntryCreation, NumberOrderEntryItem
        order = _order('23')
        agent = Supplier.objects.create(supplier_name='T9B16 Agent')
        oe = NumberOrderEntryCreation.objects.create(
            sales_order=order, agent=agent, entry_date=date(2026, 8, 1),
        )
        NumberOrderEntryItem.objects.create(
            order_entry=oe, sales_order=order, party_name='Ravi', chassis_no='CH-1',
        )
        oe.refresh_from_db()
        self.assertEqual(oe.entry_date, date(2026, 8, 1))
        self.assertEqual(oe.items.count(), 1)

    def test_dealer_price_list_item(self):
        from masters.models import DealerPriceList, DealerPriceListItem
        bm = BikeModel.objects.create(brand='T9B16', model_name='DPL', ex_showroom_price=Decimal('80000'))
        dpl = DealerPriceList.objects.create(
            dealer_name=_customer('24'), model_code=bm, total_amount=Decimal('85000'),
        )
        DealerPriceListItem.objects.create(price_list=dpl, component='Insurance', amount=Decimal('3000'))
        self.assertEqual(dpl.dealer_price_table.count(), 1)


class Round16ExtendedFieldsTests(TestCase):
    def test_allocation_snapshot_fields(self):
        from billing.models import Invoice, Payment, PaymentAllocation
        order = _order('25')
        inv = Invoice.objects.create(
            sales_order=order, invoice_number='T9B16-INV-1', subtotal=Decimal('1000'),
            final_amount=Decimal('1000'), invoice_date=date(2026, 8, 1),
        )
        inv2 = Invoice.objects.create(
            sales_order=order, invoice_number='T9B16-INV-1b', subtotal=Decimal('500'),
            final_amount=Decimal('500'), invoice_date=date(2026, 8, 1),
        )
        pay = Payment.objects.create(invoice=inv, amount=Decimal('1000'), payment_date='2026-08-01T00:00:00Z')
        # Allocating to a SECOND invoice -- the model correctly rejects an
        # allocation row pointing back at the payment's own primary invoice.
        alloc = PaymentAllocation.objects.create(
            payment=pay, invoice=inv2, allocated_amount=Decimal('600'),
            total_amount=Decimal('1000'), balance_amount=Decimal('400'), is_selected=True,
        )
        alloc.refresh_from_db()
        self.assertEqual(alloc.balance_amount, Decimal('400'))
        self.assertTrue(alloc.is_selected)

    def test_invoice_gst_bill_fields(self):
        from billing.models import Invoice
        from masters.models import Warehouse
        order = _order('26')
        wh = Warehouse.objects.create(name='T9B16 WH')
        branch = Branch.objects.create(branch_name='T9B16 Branch')
        inv = Invoice.objects.create(
            sales_order=order, invoice_number='T9B16-INV-2', subtotal=Decimal('1000'),
            final_amount=Decimal('1000'), invoice_date=date(2026, 8, 1),
            generate_gst_bill=True, warehouse=wh, branch=branch,
        )
        inv.refresh_from_db()
        self.assertTrue(inv.generate_gst_bill)
        self.assertEqual(inv.warehouse, wh)
        self.assertEqual(inv.branch, branch)

    def test_service_stage_rollups_and_dates(self):
        from service.models import BayInCreation, JobCard, OutworkEntryIssue
        advisor = User.objects.create_user(
            username='t9b16_adv', email='t9b16adv@example.com', password='Test-Pass-123!',
        )
        bm = BikeModel.objects.create(brand='T9B16b', model_name='Svc', ex_showroom_price=Decimal('90000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no='T9B16SVC01')
        cv = CustomerVehicle.objects.create(customer=_customer('27'), vehicle=veh)
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=advisor)

        bay = BayInCreation.objects.create(
            job_card=jc, date_time='2026-08-01T09:00:00Z', vehicle_name='Activa',
            spares_total_amount=Decimal('100'), labour_total_amount=Decimal('200'),
            outwork_total_amount=Decimal('50'),
        )
        self.assertEqual(bay.outwork_total_amount, Decimal('50'))

        issue = OutworkEntryIssue.objects.create(
            job_card=jc, vendor_name=Supplier.objects.create(supplier_name='T9B16 Vendor'),
            entry_date=date(2026, 8, 1), spares_total_amount=Decimal('75'),
            labour_total_amount=Decimal('125'),
        )
        self.assertEqual(issue.entry_date, date(2026, 8, 1))
        self.assertEqual(issue.labour_total_amount, Decimal('125'))

    def test_labour_work_and_supplier_quote(self):
        from masters.models import LabourWork, Warehouse
        from spares.models import SupplierQuote
        lw = LabourWork.objects.create(
            code='T9B16-LW', name='Wheel Align', standard_rate=Decimal('300'),
            gst=Decimal('18'), hsn_code='998714', vehicle='Activa 6G',
        )
        self.assertEqual(lw.gst, Decimal('18'))
        self.assertEqual(lw.hsn_code, '998714')

        wh = Warehouse.objects.create(name='T9B16 SQ WH')
        sq = SupplierQuote.objects.create(
            supplier=Supplier.objects.create(supplier_name='T9B16 SQ Vendor'),
            date=date(2026, 8, 1), required_date=date(2026, 8, 10), warehouse=wh,
        )
        sq.refresh_from_db()
        self.assertEqual(sq.warehouse, wh)
        self.assertEqual(sq.required_date, date(2026, 8, 10))

    def test_used_vehicle_purchase_item_doc_fields(self):
        from used_vehicles.models import UsedVehiclePurchaseInvoice, UsedVehiclePurchaseItem
        reg = _register_no('28')
        inv = UsedVehiclePurchaseInvoice.objects.create(
            supplier=Supplier.objects.create(supplier_name='T9B16 UV Vendor'),
            invoice_date=date(2026, 8, 1),
        )
        item = UsedVehiclePurchaseItem.objects.create(
            invoice=inv, used_vehicle=reg.used_vehicle, year='2019',
            rc_book_number='RC-9', to_received='yes', noc='yes', insurance='no',
            uom='Nos', challan_amount=Decimal('250'),
        )
        item.refresh_from_db()
        self.assertEqual(item.rc_book_number, 'RC-9')
        self.assertEqual(item.to_received, 'yes')
        self.assertEqual(item.challan_amount, Decimal('250'))

    def test_rto_payment_and_uv_outwork_return_fields(self):
        from masters.models import ModeOfPayment
        from rto.models import RTOPayment
        from used_vehicles.models import (UsedVehicleJobCard, UsedVehicleOutworkEntryIssue,
                                          UsedVehicleOutworkEntryReturn)
        branch = Branch.objects.create(branch_name='T9B16 RTO Branch')
        mode = ModeOfPayment.objects.create(name='T9B16 Mode')
        pay = RTOPayment.objects.create(
            direction=RTOPayment.Direction.EXPENSE, entry_date=date(2026, 8, 1),
            branch=branch, invoice_no='RTOX-1', pay_mode=mode, pending_amount=Decimal('50'),
        )
        pay.refresh_from_db()
        self.assertEqual(pay.branch, branch)
        self.assertEqual(pay.pay_mode, mode)
        self.assertEqual(pay.pending_amount, Decimal('50'))

        reg = _register_no('29')
        jc = UsedVehicleJobCard.objects.create(register_no=reg)
        issue = UsedVehicleOutworkEntryIssue.objects.create(
            job_card=jc, vendor_name=Supplier.objects.create(supplier_name='T9B16 UV OW'),
        )
        ret = UsedVehicleOutworkEntryReturn.objects.create(
            outwork_issue=issue, job_card=jc, entry_date=date(2026, 8, 2),
            pay_mode=mode, cash_account=Account.objects.get(name='Cash'),
            actual_amount=Decimal('0'), billing_amount=Decimal('0'),
        )
        ret.refresh_from_db()
        self.assertEqual(ret.entry_date, date(2026, 8, 2))
        self.assertEqual(ret.cash_account.name, 'Cash')

    def test_job_card_revisit_date(self):
        from service.models import JobCard, JobCardRevisit
        advisor = User.objects.create_user(
            username='t9b16_adv2', email='t9b16adv2@example.com', password='Test-Pass-123!',
        )
        bm = BikeModel.objects.create(brand='T9B16c', model_name='Rev', ex_showroom_price=Decimal('90000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no='T9B16REV01')
        cv = CustomerVehicle.objects.create(customer=_customer('30'), vehicle=veh)
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=advisor)
        rv = JobCardRevisit.objects.create(
            job_card=jc, revisit_date=date(2026, 8, 5), next_service_km=5000, next_service_days=90,
        )
        rv.refresh_from_db()
        self.assertEqual(rv.revisit_date, date(2026, 8, 5))
