"""The seven reports the client's 13-Aug-2026 review scored ABSENT.

docs/audit/DOCTYPE_SCORECARD.csv rows 59-70 mark Vehicle Stock Room, ATOZ -
Sales, Protection Plus Purchase Report, AMC Purchase Report, Number Plate Issue
Report, RTO Income Creation Report and Dealer Stock Report as having no report
view at all. In every case the underlying data was already there and already
tested -- what was missing was a screen that reads it.

These tests assert reachability first, then that a row an operator actually
created shows up, then that the date range narrows it, then that an empty
result renders as an empty state rather than a blank table. The last one
matters more than it looks: a report whose source field is never populated
renders exactly like a report with no data, and this codebase has shipped that
mistake before.
"""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import Branch, User
from customers.models import BikeModel, Customer, VehicleStock

TODAY = datetime.date(2026, 8, 13)
LAST_YEAR = datetime.date(2025, 8, 13)
# A window that contains TODAY but not LAST_YEAR.
IN_RANGE = {'from_date': '2026-08-01', 'to_date': '2026-08-31'}
# A window that contains neither.
NO_RANGE = {'from_date': '2020-01-01', 'to_date': '2020-01-31'}


def _superuser(username):
    return User.objects.create_superuser(
        username=username, email=f'{username}@example.com', password='Test-Pass-123!')


def _used_vehicle_model(code):
    from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                      UsedVehicleSubGroup)
    company, _ = ManufacturingCompany.objects.get_or_create(name='Hero')
    group, _ = UsedVehicleSubGroup.objects.get_or_create(name='Commuter')
    return UsedVehicleModel.objects.create(
        code=code, manufacturer=company, sub_group=group,
        used_vehicle_name='Splendor Plus')


class MissingReportsReachableTests(TestCase):
    """Every report the review names must resolve to a URL.

    This is the defect the whole file exists to prevent and it is invisible to
    a model-level suite: the data was queryable the whole time.
    """

    EXPECTED = [
        'accounts:vehicle_stock_room_report',
        'accounts:atoz_sales_report',
        'accounts:protection_plus_purchase_report',
        'accounts:amc_purchase_report',
        'accounts:number_plate_issue_report',
        'accounts:rto_income_report',
        'accounts:dealer_stock_report',
    ]

    def test_every_named_report_has_a_url(self):
        missing = []
        for name in self.EXPECTED:
            try:
                reverse(name)
            except NoReverseMatch:
                missing.append(name)
        self.assertEqual(missing, [], f'unreachable reports: {missing}')


class VehicleStockRoomReportTests(TestCase):
    def setUp(self):
        self.client.force_login(_superuser('rep_room'))
        self.url = reverse('accounts:vehicle_stock_room_report')
        self.branch = Branch.objects.create(branch_name='Coimbatore Main')
        self.model = BikeModel.objects.create(
            brand='Yamaha', model_name='FZ-S', ex_showroom_price=Decimal('125000'))
        self.stock = VehicleStock.objects.create(
            bike_model=self.model, branch=self.branch, chassis_no='CH-ROOM-1',
            engine_no='EN-ROOM-1', warehouse_location='Showroom Bay 1',
            stock_status=VehicleStock.StockStatus.AVAILABLE, purchase_date=TODAY)

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_a_vehicle_and_its_room(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'CH-ROOM-1')
        self.assertContains(r, 'Showroom Bay 1')

    def test_sold_vehicles_are_not_physically_in_stock(self):
        VehicleStock.objects.create(
            bike_model=self.model, branch=self.branch, chassis_no='CH-SOLD-1',
            warehouse_location='Showroom Bay 1',
            stock_status=VehicleStock.StockStatus.SOLD, purchase_date=TODAY)
        r = self.client.get(self.url)
        self.assertContains(r, 'CH-ROOM-1')
        self.assertNotContains(r, 'CH-SOLD-1')

    def test_date_range_narrows_by_intake_date(self):
        VehicleStock.objects.create(
            bike_model=self.model, branch=self.branch, chassis_no='CH-OLD-1',
            warehouse_location='Rear Yard', purchase_date=LAST_YEAR)
        r = self.client.get(self.url, IN_RANGE)
        self.assertContains(r, 'CH-ROOM-1')
        self.assertNotContains(r, 'CH-OLD-1')

    def test_text_filter_matches_the_room(self):
        VehicleStock.objects.create(
            bike_model=self.model, branch=self.branch, chassis_no='CH-YARD-1',
            warehouse_location='Rear Yard', purchase_date=TODAY)
        r = self.client.get(self.url, {'q': 'Rear Yard'})
        self.assertContains(r, 'CH-YARD-1')
        self.assertNotContains(r, 'CH-ROOM-1')

    def test_totals_row_counts_the_vehicles(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_vehicles'], 1)

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No vehicles in stock for this filter.')


class AtozSalesReportTests(TestCase):
    def setUp(self):
        from billing.models import Invoice
        from sales.models import VehicleSalesOrder

        self.client.force_login(_superuser('rep_atoz'))
        self.url = reverse('accounts:atoz_sales_report')
        self.customer = Customer.objects.create(full_name='Anitha R', phone='9000000001')
        self.model = BikeModel.objects.create(
            brand='Yamaha', model_name='R15', ex_showroom_price=Decimal('180000'))
        self.stock = VehicleStock.objects.create(
            bike_model=self.model, chassis_no='CH-ATOZ-1', engine_no='EN-ATOZ-1')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, vehicle=self.stock, total_amount=Decimal('195000'),
            delivery_date=TODAY)
        self.invoice = Invoice.objects.create(
            sales_order=self.order, invoice_number='INV-ATOZ-1',
            subtotal=Decimal('165254.24'), gst_amount=Decimal('29745.76'),
            final_amount=Decimal('195000'), invoice_date=TODAY)

    def _backdate(self, order, when):
        # created_at is auto_now_add, so it can only be moved with a queryset
        # update -- the sales order carries no order-date field of its own.
        type(order).objects.filter(pk=order.pk).update(
            created_at=datetime.datetime.combine(
                when, datetime.time(9, 0), tzinfo=datetime.timezone.utc))

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_sale_line(self):
        r = self.client.get(self.url)
        self.assertContains(r, self.order.order_number)
        self.assertContains(r, 'Anitha R')
        self.assertContains(r, 'CH-ATOZ-1')
        self.assertContains(r, 'INV-ATOZ-1')

    def test_date_range_narrows_the_register(self):
        from sales.models import VehicleSalesOrder
        old = VehicleSalesOrder.objects.create(
            customer=self.customer, total_amount=Decimal('50000'),
            is_spares_only=True, delivery_date=LAST_YEAR)
        self._backdate(old, LAST_YEAR)
        self._backdate(self.order, TODAY)
        r = self.client.get(self.url, IN_RANGE)
        self.assertContains(r, self.order.order_number)
        self.assertNotContains(r, old.order_number)

    def test_text_filter_matches_the_customer(self):
        from sales.models import VehicleSalesOrder
        other = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name='Bala K', phone='9000000002'),
            total_amount=Decimal('70000'), is_spares_only=True, delivery_date=TODAY)
        r = self.client.get(self.url, {'q': 'Anitha'})
        self.assertContains(r, self.order.order_number)
        self.assertNotContains(r, other.order_number)

    def test_totals_row_sums_the_order_and_invoice_values(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_order_amount'], Decimal('195000'))
        self.assertEqual(r.context['total_invoiced_amount'], Decimal('195000'))

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No sales in this period.')


class ProtectionPlusPurchaseReportTests(TestCase):
    def setUp(self):
        from masters.models import Supplier
        from vas.models import VASStockLedger, VASStockMovement, WarrantyType

        self.client.force_login(_superuser('rep_pp'))
        self.url = reverse('accounts:protection_plus_purchase_report')
        self.branch = Branch.objects.create(branch_name='Coimbatore Main')
        self.supplier = Supplier.objects.create(supplier_name='Yamaha Warranty Co')
        self.warranty = WarrantyType.objects.create(code='PP-2Y', name='Protection Plus 2 Year')
        self.ledger = VASStockLedger.get_or_create_for(warranty_type=self.warranty)
        self.movement = VASStockMovement.objects.create(
            ledger=self.ledger, date=TODAY, branch=self.branch, supplier=self.supplier,
            movement_type=VASStockMovement.MovementType.PURCHASE, quantity=10)

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_purchase(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'Protection Plus 2 Year')
        self.assertContains(r, 'Yamaha Warranty Co')

    def test_amc_stock_does_not_leak_into_the_protection_plus_report(self):
        from vas.models import AMCType, VASStockLedger, VASStockMovement
        amc = AMCType.objects.create(code='AMC-1Y', name='AMC One Year')
        VASStockMovement.objects.create(
            ledger=VASStockLedger.get_or_create_for(amc_type=amc), date=TODAY,
            movement_type=VASStockMovement.MovementType.PURCHASE, quantity=4)
        r = self.client.get(self.url)
        self.assertNotContains(r, 'AMC One Year')

    def test_date_range_narrows_the_movements(self):
        from vas.models import VASStockMovement
        VASStockMovement.objects.create(
            ledger=self.ledger, date=LAST_YEAR, supplier=self.supplier,
            movement_type=VASStockMovement.MovementType.PURCHASE, quantity=7)
        r = self.client.get(self.url, IN_RANGE)
        self.assertEqual(r.context['total_purchased'], 10)

    def test_totals_split_purchased_from_sold(self):
        from vas.models import VASStockMovement
        VASStockMovement.objects.create(
            ledger=self.ledger, date=TODAY,
            movement_type=VASStockMovement.MovementType.SALE, quantity=-3)
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_purchased'], 10)
        self.assertEqual(r.context['total_sold'], 3)

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No Protection Plus stock movements in this period.')


class AmcPurchaseReportTests(TestCase):
    def setUp(self):
        from masters.models import Supplier
        from vas.models import AMCType, VASStockLedger, VASStockMovement

        self.client.force_login(_superuser('rep_amc'))
        self.url = reverse('accounts:amc_purchase_report')
        self.supplier = Supplier.objects.create(supplier_name='SS AMC Supplies')
        self.amc = AMCType.objects.create(code='AMC-3Y', name='AMC Three Year')
        self.ledger = VASStockLedger.get_or_create_for(amc_type=self.amc)
        VASStockMovement.objects.create(
            ledger=self.ledger, date=TODAY, supplier=self.supplier,
            movement_type=VASStockMovement.MovementType.PURCHASE, quantity=12)

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_purchase(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'AMC Three Year')
        self.assertContains(r, 'SS AMC Supplies')

    def test_date_range_narrows_the_movements(self):
        from vas.models import VASStockMovement
        VASStockMovement.objects.create(
            ledger=self.ledger, date=LAST_YEAR, supplier=self.supplier,
            movement_type=VASStockMovement.MovementType.PURCHASE, quantity=5)
        r = self.client.get(self.url, IN_RANGE)
        self.assertEqual(r.context['total_purchased'], 12)

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No AMC stock movements in this period.')


class NumberPlateIssueReportTests(TestCase):
    def setUp(self):
        from masters.models import Supplier
        from rto.models import (NumberOrderEntryCreation, NumberPlateIssue,
                                NumberPlateIssueItem, NumberReceiptEntryCreation)
        from sales.models import VehicleSalesOrder

        self.client.force_login(_superuser('rep_plate'))
        self.url = reverse('accounts:number_plate_issue_report')
        self.customer = Customer.objects.create(full_name='Chandran M', phone='9000000003')
        self.order = VehicleSalesOrder.objects.create(
            customer=self.customer, total_amount=Decimal('120000'),
            is_spares_only=True, delivery_date=TODAY)
        agent = Supplier.objects.create(supplier_name='RTO Agent One')
        order_entry = NumberOrderEntryCreation.objects.create(
            sales_order=self.order, agent=agent)
        self.receipt = NumberReceiptEntryCreation.objects.create(
            order_entry=order_entry, agent=agent, rate=Decimal('1000'),
            payment_type=NumberReceiptEntryCreation.PaymentType.CASH)
        self.issue = NumberPlateIssue.objects.create(
            receipt_entry=self.receipt, issue_date=TODAY,
            number_plate_count=2,
            number_plate_fitting_charges=Decimal('330'))
        NumberPlateIssueItem.objects.create(
            issue=self.issue, sales_order=self.order, party_name='Chandran M',
            register_no='TN37AB1234', amount=Decimal('330'))

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_issue_and_its_vehicle(self):
        r = self.client.get(self.url)
        self.assertContains(r, f'NUMISS-{self.issue.pk}')
        self.assertContains(r, 'TN37AB1234')

    def test_date_range_narrows_the_issues(self):
        from rto.models import NumberPlateIssue
        old = NumberPlateIssue.objects.create(
            receipt_entry=self.receipt, issue_date=LAST_YEAR)
        r = self.client.get(self.url, IN_RANGE)
        self.assertContains(r, f'NUMISS-{self.issue.pk}')
        self.assertNotContains(r, f'NUMISS-{old.pk}')

    def test_an_issue_with_no_issue_date_still_appears(self):
        # The create form does not expose issue_date, so every plate issue an
        # operator makes on screen has it NULL. A report keyed to issue_date
        # alone would list nothing at all -- the exact failure this file guards.
        from rto.models import NumberPlateIssue
        undated = NumberPlateIssue.objects.create(receipt_entry=self.receipt)
        r = self.client.get(self.url)
        self.assertContains(r, f'NUMISS-{undated.pk}')

    def test_totals_row_sums_the_money_collected(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_collected'], Decimal('330'))

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No number plates issued in this period.')


class RtoIncomeReportTests(TestCase):
    def setUp(self):
        from rto.models import RTOIncome, RTORegistration
        from sales.models import VehicleSalesOrder

        self.client.force_login(_superuser('rep_rtoinc'))
        self.url = reverse('accounts:rto_income_report')
        self.customer = Customer.objects.create(full_name='Deepa S', phone='9000000004')
        order = VehicleSalesOrder.objects.create(
            customer=self.customer, total_amount=Decimal('98000'),
            is_spares_only=True, delivery_date=TODAY)
        self.reg = RTORegistration.objects.create(
            sales_order=order, registration_number='TN37XY9999',
            rto_charges=Decimal('5000'))
        self.income = RTOIncome.objects.create(
            rto_registration=self.reg, income_type='Agent Commission',
            amount=Decimal('750'), collected_from='Deepa S', date=TODAY)

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_income_line(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'Agent Commission')
        self.assertContains(r, 'TN37XY9999')
        self.assertContains(r, 'Deepa S')

    def test_date_range_narrows_the_income(self):
        from rto.models import RTOIncome
        RTOIncome.objects.create(
            rto_registration=self.reg, income_type='Old Fee',
            amount=Decimal('100'), date=LAST_YEAR)
        r = self.client.get(self.url, IN_RANGE)
        self.assertContains(r, 'Agent Commission')
        self.assertNotContains(r, 'Old Fee')

    def test_text_filter_matches_the_income_type(self):
        from rto.models import RTOIncome
        RTOIncome.objects.create(
            rto_registration=self.reg, income_type='Smart Card',
            amount=Decimal('200'), date=TODAY)
        r = self.client.get(self.url, {'q': 'Smart'})
        self.assertContains(r, 'Smart Card')
        self.assertNotContains(r, 'Agent Commission')

    def test_totals_row_sums_the_amounts(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_amount'], Decimal('750'))

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No RTO income recorded in this period.')


class DealerStockReportTests(TestCase):
    def setUp(self):
        from masters.models import Warehouse
        from sales.models import (Dealer, ExchangeVehicleDealer,
                                  ExchangeVehicleDealerItem)
        from used_vehicles.models import UsedVehicleRegisterNo

        self.client.force_login(_superuser('rep_dealer'))
        self.url = reverse('accounts:dealer_stock_report')
        self.branch = Branch.objects.create(branch_name='Coimbatore Main')
        self.wh_from = Warehouse.objects.create(name='Used Vehicle Yard')
        self.wh_to = Warehouse.objects.create(name='Dealer Yard')
        self.dealer = Dealer.objects.create(
            dealer_name='Sathy Motors', gstin='33AAAAA0000A1Z5',
            mobile_number='9000000005', warehouse=self.wh_to, branch=self.branch)
        self.reg = UsedVehicleRegisterNo.objects.create(
            registration_no='TN37ZZ1111', used_vehicle=_used_vehicle_model('UV-M1'))
        self.transfer = ExchangeVehicleDealer.objects.create(
            date=TODAY, from_warehouse=self.wh_from, to_warehouse=self.wh_to,
            dealer=self.dealer)
        ExchangeVehicleDealerItem.objects.create(
            transfer=self.transfer, vehicle_name='Splendor Plus',
            registration_number=self.reg, vehicle_code='UV-001',
            vehicle_amount=Decimal('42000'), vehicle_value=Decimal('40000'))
        self.transfer.docstatus = ExchangeVehicleDealer.DocStatus.SUBMITTED
        self.transfer.save()

    def test_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_shows_the_dealer_and_the_vehicle_it_holds(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'Sathy Motors')
        self.assertContains(r, 'TN37ZZ1111')
        self.assertContains(r, self.transfer.transfer_no)

    def test_a_draft_transfer_is_not_dealer_stock_yet(self):
        from sales.models import (ExchangeVehicleDealer,
                                  ExchangeVehicleDealerItem)
        from used_vehicles.models import UsedVehicleRegisterNo
        draft = ExchangeVehicleDealer.objects.create(
            date=TODAY, from_warehouse=self.wh_from, to_warehouse=self.wh_to,
            dealer=self.dealer)
        reg2 = UsedVehicleRegisterNo.objects.create(
            registration_no='TN37ZZ2222', used_vehicle=_used_vehicle_model('UV-M2'))
        ExchangeVehicleDealerItem.objects.create(
            transfer=draft, registration_number=reg2, vehicle_code='UV-002',
            vehicle_amount=Decimal('30000'))
        r = self.client.get(self.url)
        self.assertNotContains(r, 'TN37ZZ2222')

    def test_date_range_narrows_the_transfers(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertNotContains(r, 'TN37ZZ1111')

    def test_text_filter_matches_the_dealer(self):
        r = self.client.get(self.url, {'q': 'Sathy'})
        self.assertContains(r, 'TN37ZZ1111')

    def test_totals_row_counts_and_values_the_stock(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context['total_vehicles'], 1)
        self.assertEqual(r.context['total_amount'], Decimal('42000'))

    def test_empty_state(self):
        r = self.client.get(self.url, NO_RANGE)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No vehicles held by any dealer for this filter.')
