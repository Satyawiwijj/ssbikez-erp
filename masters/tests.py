"""
Regression tests for the Order Form Series batch-numbering generator
(Phase 8a) -- the numbering-series mechanism every downstream Sales Form/
RTO/Used-Vehicle document links to, and the ownership check on its own
cancel view (round-2 audit finding).
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Branch, Role, User
from masters.models import OrderFormSettings, OrderFormSeries


class OrderFormSeriesGenerateTests(TestCase):

    def setUp(self):
        self.branch = Branch.objects.create(branch_name='Main Branch')
        self.user = User.objects.create_superuser(username='mfg_admin', email='mfgadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def _configure(self, **overrides):
        instance = OrderFormSettings.get_instance()
        instance.new_vehicle = True
        instance.branch = self.branch
        instance.prefix = 'ORD-'
        instance.digits = 5
        instance.count = 3
        for k, v in overrides.items():
            setattr(instance, k, v)
        instance.save()
        return instance

    def test_generate_creates_the_right_count_correctly_numbered_and_submitted(self):
        self._configure()
        self.client.post(reverse('masters:order_form_settings_generate'))
        series = list(OrderFormSeries.objects.order_by('order_form_no'))
        self.assertEqual(len(series), 3)
        self.assertEqual([s.order_form_no for s in series], ['ORD-00001', 'ORD-00002', 'ORD-00003'])
        for s in series:
            self.assertEqual(s.docstatus, OrderFormSeries.DocStatus.SUBMITTED)
            self.assertEqual(s.status, 'unused')

    def test_second_generate_call_continues_from_the_previous_highest_with_no_collisions(self):
        self._configure()
        self.client.post(reverse('masters:order_form_settings_generate'))
        self.client.post(reverse('masters:order_form_settings_generate'))
        numbers = list(OrderFormSeries.objects.order_by('order_form_no').values_list('order_form_no', flat=True))
        self.assertEqual(len(numbers), 6)
        self.assertEqual(len(numbers), len(set(numbers)), f"duplicate order_form_no values: {numbers}")
        self.assertEqual(numbers[-1], 'ORD-00006')

    def test_generate_blocked_without_branch_prefix_or_count(self):
        instance = OrderFormSettings.get_instance()
        instance.new_vehicle = True
        instance.save()  # branch/prefix/count left unset
        self.client.post(reverse('masters:order_form_settings_generate'))
        self.assertEqual(OrderFormSeries.objects.count(), 0)


class OrderFormSeriesOwnershipTests(TestCase):
    """order_form_series_cancel -- no submit view exists (rows are
    auto-submitted at generation time), but cancel is still ownership-gated
    via created_by, per the round-2 audit fix."""

    def setUp(self):
        role, _ = Role.objects.get_or_create(role_name='Spares')
        self.branch = Branch.objects.create(branch_name='Second Branch')
        self.owner = User.objects.create_user(username='ofs_owner', email='ofsowner@example.com', password='Test-Pass-123!', role=role)
        self.other = User.objects.create_user(username='ofs_other', email='ofsother@example.com', password='Test-Pass-123!', role=role)
        self.series = OrderFormSeries.objects.create(
            order_form_no='ORD-90001', branch=self.branch, status='unused',
            docstatus=OrderFormSeries.DocStatus.SUBMITTED, created_by=self.owner,
        )

    def test_non_owner_cannot_cancel(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('masters:order_form_series_cancel', args=[self.series.pk]))
        self.assertEqual(response.status_code, 403)

    def test_owner_can_cancel(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('masters:order_form_series_cancel', args=[self.series.pk]))
        self.assertEqual(response.status_code, 302)
        self.series.refresh_from_db()
        self.assertEqual(self.series.docstatus, OrderFormSeries.DocStatus.CANCELLED)


from masters.models import Supplier as _Supplier, Warehouse as _Warehouse


class SupplierCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='sup_admin', email='supadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_then_detail_then_list(self):
        response = self.client.post(reverse('masters:supplier_create'), {
            'supplier_name': 'ACME Spares Pvt Ltd', 'country': 'India', 'supplier_type': 'company',
        })
        self.assertEqual(response.status_code, 302)
        supplier = _Supplier.objects.get(supplier_name='ACME Spares Pvt Ltd')

        response = self.client.get(reverse('masters:supplier_detail', args=[supplier.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.get(reverse('masters:supplier_list'))
        self.assertEqual(response.status_code, 200)

    def test_default_currency_payment_terms_tax_id_fields_save(self):
        """Live re-check of the reference server's Supplier doctype (Pending
        Correction #2) found default_currency, payment_terms and tax_id as
        real fields not covered by the earlier 5-field fix."""
        response = self.client.post(reverse('masters:supplier_create'), {
            'supplier_name': 'Precision Parts Co', 'country': 'India', 'supplier_type': 'company',
            'default_currency': 'INR', 'payment_terms': 'Net 30', 'tax_id': 'ABCDE1234F',
        })
        self.assertEqual(response.status_code, 302)
        supplier = _Supplier.objects.get(supplier_name='Precision Parts Co')
        self.assertEqual(supplier.default_currency, 'INR')
        self.assertEqual(supplier.payment_terms, 'Net 30')
        self.assertEqual(supplier.tax_id, 'ABCDE1234F')

        from masters.forms import SupplierForm
        form = SupplierForm()
        self.assertIn('default_currency', form.fields)
        self.assertIn('payment_terms', form.fields)
        self.assertIn('tax_id', form.fields)


class WarehouseCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='wh_admin', email='whadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_then_list(self):
        response = self.client.post(reverse('masters:warehouse_create'), {'name': 'Central Warehouse'})
        self.assertEqual(response.status_code, 302)
        warehouse = _Warehouse.objects.get(name='Central Warehouse')

        response = self.client.get(reverse('masters:warehouse_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(warehouse, response.context['warehouses'])


from masters.models import SparesCategory as _SparesCategory


class CategoryCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='cat_admin', email='catadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_then_list(self):
        response = self.client.post(reverse('masters:category_create'), {'name': 'Engine Parts'})
        self.assertEqual(response.status_code, 302)
        category = _SparesCategory.objects.get(name='Engine Parts')
        response = self.client.get(reverse('masters:category_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(category, response.context['categories'])


class ModelAndPriceCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='mp_admin', email='mpadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from customers.models import BikeModel
        self.bike_model = BikeModel.objects.create(brand='MP Brand', model_name='MP Model', ex_showroom_price=Decimal('100000'))

    def test_create_then_list(self):
        response = self.client.post(reverse('masters:model_and_price_create'), {'model_code': self.bike_model.pk})
        self.assertEqual(response.status_code, 302)
        from masters.models import ModelAndPrice
        self.assertTrue(ModelAndPrice.objects.filter(model_code=self.bike_model).exists())


class CustomerPriceCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='cp_admin', email='cpadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from customers.models import BikeModel
        self.bike_model = BikeModel.objects.create(brand='CP Brand2', model_name='CP Model2', ex_showroom_price=Decimal('90000'))

    def test_create_with_no_item_rows(self):
        payload = {
            'model_code': self.bike_model.pk,
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(reverse('masters:customer_price_create'), payload)
        self.assertEqual(response.status_code, 302)
        from masters.models import CustomerPrice
        self.assertTrue(CustomerPrice.objects.filter(model_code=self.bike_model).exists())


class DealerPriceListCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='dpl_admin', email='dpladmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from customers.models import Customer
        self.customer = Customer.objects.create(full_name='DPL Dealer', phone='9000000002')

    def test_create_with_no_item_rows(self):
        payload = {
            'dealer_name': self.customer.pk,
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(reverse('masters:dealer_price_list_create'), payload)
        self.assertEqual(response.status_code, 302)
        from masters.models import DealerPriceList
        self.assertTrue(DealerPriceList.objects.filter(dealer_name=self.customer).exists())


class VehicleFittingSparesCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='vfs_admin', email='vfsadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from customers.models import BikeModel
        self.bike_model = BikeModel.objects.create(brand='VFS2', model_name='VFS2 Model', ex_showroom_price=Decimal('90000'))

    def test_create_with_no_item_rows(self):
        payload = {
            'vehicle': self.bike_model.pk,
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(reverse('masters:vehicle_fitting_spares_create'), payload)
        self.assertEqual(response.status_code, 302)
        from masters.models import VehicleFittingSpares
        self.assertTrue(VehicleFittingSpares.objects.filter(vehicle=self.bike_model).exists())


class Tier9SimpleMastersTests(TestCase):
    """Tier 9 deep-parity-walk build-out: single/few-field admin-managed
    catalogs with no business logic of their own (docs/audit/
    TIER9_DEEP_PARITY_FINDINGS.md). One creation+str test per model is
    proportionate -- these are pure data masters, not workflow documents."""

    def test_bank_draft_type(self):
        from masters.models import BankDraftType
        obj = BankDraftType.objects.create(name='DD')
        self.assertEqual(str(obj), 'DD')

    def test_charges_indirect_income(self):
        from masters.models import ChargesIndirectIncome
        obj = ChargesIndirectIncome.objects.create(
            charge_name='Handling Charge', charge_percentage=Decimal('2.50'),
            hsn_code='9985', order_number=1
        )
        self.assertEqual(str(obj), 'Handling Charge')
        self.assertFalse(obj.is_taxable)

    def test_chasis_no_digit_master(self):
        from masters.models import ChasisNoDigitMaster
        obj = ChasisNoDigitMaster.objects.create(digit_count=17)
        self.assertEqual(str(obj), '17')

    def test_date_master(self):
        from masters.models import DateMaster
        obj = DateMaster.objects.create(number_of_days='30', days_label='30 Days')
        self.assertIn('30 Days', str(obj))

    def test_enquiry_status_master(self):
        from masters.models import EnquiryStatusMaster
        obj = EnquiryStatusMaster.objects.create(status_name='Interested', is_positive=True)
        self.assertEqual(str(obj), 'Interested')
        self.assertTrue(obj.is_positive)

    def test_form20_digit_master(self):
        from masters.models import Form20DigitMaster
        obj = Form20DigitMaster.objects.create(digits='10')
        self.assertEqual(str(obj), '10')

    def test_freight_tax_percentage(self):
        from masters.models import FreightTaxPercentage
        obj = FreightTaxPercentage.objects.create(tax_percentage=Decimal('5.00'))
        self.assertEqual(str(obj), '5.00%')

    def test_group_creation_master(self):
        from masters.models import GroupCreationMaster
        obj = GroupCreationMaster.objects.create(group_name='Two Wheeler')
        self.assertEqual(str(obj), 'Two Wheeler')

    def test_inspay_base_amount(self):
        from masters.models import InsPayBaseAmount
        obj = InsPayBaseAmount.objects.create(policy_no='POL-001', amount=Decimal('5000'))
        self.assertIn('POL-001', str(obj))

    def test_insurance_tax(self):
        from masters.models import InsuranceTax
        obj = InsuranceTax.objects.create(tax_percentage=Decimal('18.00'))
        self.assertEqual(str(obj), '18.00%')

    def test_ledger_name_list(self):
        from masters.models import LedgerNameList
        obj = LedgerNameList.objects.create(ledger_name='Sales Ledger', is_purchase_item=False)
        self.assertEqual(str(obj), 'Sales Ledger')

    def test_model_type(self):
        from masters.models import ModelType
        obj = ModelType.objects.create(type_name='Customer')
        self.assertEqual(str(obj), 'Customer')

    def test_model_series_generate_form(self):
        from masters.models import ModelType, ModelSeriesGenerateForm
        model_type = ModelType.objects.create(type_name='Customer')
        obj = ModelSeriesGenerateForm.objects.create(type=model_type, warranty=Decimal('1000'))
        self.assertIn('Customer', str(obj))

    def test_post_paid_insurance_supplier_limit(self):
        from masters.models import PostPaidInsuranceSupplierLimit
        obj = PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        self.assertEqual(obj.supplier_type, 'Post Paid')

    def test_relation(self):
        from masters.models import Relation
        obj = Relation.objects.create(relation_name='Father')
        self.assertEqual(str(obj), 'Father')

    def test_sales_vehicle_charges_setting_with_item(self):
        from masters.models import SalesVehicleChargesSetting, SalesVehicleChargesSettingItem
        setting = SalesVehicleChargesSetting.objects.create(vehicle_name='Splendor Plus')
        item = SalesVehicleChargesSettingItem.objects.create(setting=setting, item_name='Insurance', amount=Decimal('1500'))
        self.assertEqual(setting.splitup.count(), 1)
        self.assertIn('Insurance', str(item))

    def test_spares_purchase_order_qty_days(self):
        from masters.models import SparesPurchaseOrderQtyDays
        obj = SparesPurchaseOrderQtyDays.objects.create(used_order_qty_get_days=30)
        self.assertEqual(str(obj), '30')

    def test_stock_ageing_master(self):
        from masters.models import StockAgeingMaster
        obj = StockAgeingMaster.objects.create(first_cycle_from_days=0, first_cycle_to_days=30)
        self.assertEqual(obj.first_cycle_to_days, 30)

    def test_tcs_percentage(self):
        from masters.models import TCSPercentage
        obj = TCSPercentage.objects.create(tcs_percentage=Decimal('1.00'))
        self.assertEqual(str(obj), '1.00%')

    def test_voucher_type_master(self):
        from masters.models import VoucherTypeMaster
        obj = VoucherTypeMaster.objects.create(type_name='Journal')
        self.assertEqual(str(obj), 'Journal')

    def test_stock_liquidation_plan_with_detail(self):
        from masters.models import StockLiquidationPlan, StockLiquidationPlanDetail
        plan = StockLiquidationPlan.objects.create(
            plan_name='Aged Spares Clearance', based_on=StockLiquidationPlan.BasedOn.AGE_DAYS
        )
        detail = StockLiquidationPlanDetail.objects.create(
            plan=plan, from_days=0, to_days=30,
            cycle_name=StockLiquidationPlanDetail.CycleName.FIRST_CYCLE,
            action=StockLiquidationPlanDetail.Action.NORMAL_SALE
        )
        self.assertEqual(plan.details.count(), 1)
        self.assertEqual(str(detail), f"{plan} — first_cycle")

    def test_finance_company_address_fields(self):
        from masters.models import FinanceCompany
        obj = FinanceCompany.objects.create(
            name='Bajaj Finance', address_1='123 Main St', pincode='641001',
            phone_number='9876543210', city='Coimbatore', state='Tamil Nadu'
        )
        self.assertEqual(obj.city, 'Coimbatore')
        self.assertEqual(obj.pincode, '641001')

    def test_stock_liquidation_plan_submittable(self):
        from accounts.models import User
        from masters.models import StockLiquidationPlan
        user = User.objects.create_superuser(username='slp_admin', email='slpadmin@example.com', password='Test-Pass-123!')
        plan = StockLiquidationPlan.objects.create(
            plan_name='Dead Stock Plan', based_on=StockLiquidationPlan.BasedOn.LAST_SALES_DATE
        )
        plan.submit(user)
        self.assertEqual(plan.docstatus, StockLiquidationPlan.DocStatus.SUBMITTED)

    def test_delivery_note_feedback_question(self):
        from masters.models import DeliveryNoteFeedbackQuestion
        obj = DeliveryNoteFeedbackQuestion.objects.create(
            question_text='Was the vehicle delivered on time?',
            question_type=DeliveryNoteFeedbackQuestion.QuestionType.YES_NO
        )
        self.assertEqual(str(obj), 'Was the vehicle delivered on time?')

    def test_all_chasis_no_list(self):
        from masters.models import AllChasisNoList
        obj = AllChasisNoList.objects.create(chasis_no='CH12345', engine_no='EN98765', register_no='TN01AB1234')
        self.assertEqual(str(obj), 'CH12345')

    def test_discount_price_master(self):
        from masters.models import DiscountPriceMaster
        obj = DiscountPriceMaster.objects.create(percentage='10', iym_percentage=Decimal('2.5'))
        self.assertIn('10', str(obj))

    def test_discount_item_price_with_detail(self):
        from masters.models import DiscountItemPrice, DiscountItemPriceDetail
        header = DiscountItemPrice.objects.create(percentage='15')
        detail = DiscountItemPriceDetail.objects.create(
            header=header, percentage=Decimal('15.00'), overall_total=Decimal('50000')
        )
        self.assertEqual(header.discount_details.count(), 1)
        self.assertEqual(detail.overall_total, Decimal('50000'))


class DealerPricingClusterTests(TestCase):
    """Tier 9 deep-parity-walk build-out: the 10-doctype dealer wholesale
    pricing/fittings/spares cluster (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md
    Batch 3) -- a distinct B2B dealer sales channel, separate from the
    already-existing masters.DealerPriceList (matches the reference's
    separate 'Dealer Price List' output doctype) and sales.Dealer/
    ExchangeVehicleDealer (exchange-vehicle trade-in only)."""

    def setUp(self):
        from accounts.models import Branch
        from customers.models import BikeModel, Customer
        from sales.models import Dealer
        from masters.models import Warehouse
        self.bike_model = BikeModel.objects.create(brand='DealerTest', model_name='DT100', ex_showroom_price=Decimal('80000'))
        self.customer = Customer.objects.create(full_name='Wholesale Customer', phone='9000000020')
        warehouse = Warehouse.objects.create(name='Dealer Cluster Warehouse')
        branch = Branch.objects.create(branch_name='Dealer Cluster Branch')
        self.dealer = Dealer.objects.create(
            dealer_name='Test Wholesale Dealer', mobile_number='9000000021', warehouse=warehouse, branch=branch
        )

    def test_dealer_price_master_with_child_rows(self):
        from masters.models import DealerPriceMaster, DealerMasterChildTable
        master = DealerPriceMaster.objects.create(dealer_name=self.customer)
        row = DealerMasterChildTable.objects.create(master=master, item=self.bike_model, amount=1000)
        self.assertEqual(master.dealer_master_table.count(), 1)
        self.assertEqual(row.amount, 1000)

    def test_dealer_price_creation_with_fittings_children(self):
        from masters.models import (DealerPriceCreation, DealerMotorCycleFittings,
                                     DealerPremiumScooterFittings, DealerScooterFittings, DealerOthersChildTable)
        creation = DealerPriceCreation.objects.create(
            dealer_name=self.customer, fittings=True, iym=True, iym_percentage=Decimal('2.5')
        )
        fitting = DealerMotorCycleFittings.objects.create(
            price_creation=creation, item_code=self.bike_model, item_name='Mirror Set', quantity=2, rate=Decimal('150')
        )
        self.assertEqual(fitting.total, Decimal('300'))
        DealerPremiumScooterFittings.objects.create(
            price_creation=creation, item_code=self.bike_model, item_name='Seat Cover', quantity=1, rate=Decimal('500')
        )
        DealerScooterFittings.objects.create(
            price_creation=creation, item_code=self.bike_model, item_name='Grip Set', quantity=1, rate=Decimal('100')
        )
        other = DealerOthersChildTable.objects.create(price_creation=creation, amount=Decimal('250'))
        self.assertEqual(creation.motor_cycle_fittings.count(), 1)
        self.assertEqual(creation.premium_scooter_fittings.count(), 1)
        self.assertEqual(creation.scooter_fittings.count(), 1)
        self.assertEqual(creation.others_table.count(), 1)
        self.assertEqual(other.amount, Decimal('250'))

    def test_dealer_spares_price_rows_autocompute_total(self):
        from masters.models import DealerMotorCycleSpares, DealerPremiumScooterSpares, DealerScooterSpares
        mc = DealerMotorCycleSpares.objects.create(
            dealer_name=self.dealer, model_code=self.bike_model, model_name='DT100',
            item_code=self.bike_model, item_name='Brake Pad', quantity=4, rate=Decimal('75')
        )
        self.assertEqual(mc.total, Decimal('300'))
        ps = DealerPremiumScooterSpares.objects.create(
            dealer_name=self.dealer, model_code=self.bike_model, quantity=2, rate=Decimal('50')
        )
        self.assertEqual(ps.total, Decimal('100'))
        ss = DealerScooterSpares.objects.create(
            dealer_name=self.dealer, model_code=self.bike_model, model_name='DT100', quantity=3, rate=Decimal('20')
        )
        self.assertEqual(ss.total, Decimal('60'))

    def test_dealer_price_child_datas(self):
        from masters.models import DealerPriceChildDatas
        row = DealerPriceChildDatas.objects.create(
            dealer_name=self.dealer, model_name='DT100', amount=Decimal('75000'),
            discount=Decimal('2000'), mrp=Decimal('78000')
        )
        self.assertEqual(row.mrp, Decimal('78000'))

    def test_dealer_price_creation_fields_status(self):
        from masters.models import DealerPriceCreationFieldsStatus
        status = DealerPriceCreationFieldsStatus.objects.create(
            dealer_name=self.dealer, model_code=self.bike_model, model_name='DT100',
            ex_show_room=Decimal('80000'), iym_status=True, iym_percentage=Decimal('2.5')
        )
        self.assertTrue(status.iym_status)
        self.assertEqual(status.ex_show_room, Decimal('80000'))


class Tier9RemainingBatch4MastersTests(TestCase):
    """Tier 9 deep-parity-walk build-out: the rest of Batch 4's Missing
    items that landed in masters.py (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md)."""

    def test_sales_enquiry_feedback_days(self):
        from masters.models import SalesEnquiryFeedbackDays
        obj = SalesEnquiryFeedbackDays.objects.create(feedback_days=7)
        self.assertEqual(str(obj), '7')

    def test_service_enquiry_form_create_before_days(self):
        from masters.models import ServiceEnquiryFormCreateBeforeDays
        obj = ServiceEnquiryFormCreateBeforeDays.objects.create(before_days=3)
        self.assertEqual(str(obj), '3')

    def test_service_enquiry_status_master(self):
        from masters.models import ServiceEnquiryStatusMaster
        obj = ServiceEnquiryStatusMaster.objects.create(status_name='Not Interested', is_negative=True)
        self.assertEqual(str(obj), 'Not Interested')
        self.assertTrue(obj.is_negative)

    def test_sales_feedback_question_master(self):
        from masters.models import SalesFeedbackQuestionMaster
        obj = SalesFeedbackQuestionMaster.objects.create(question_text='Would you recommend us?')
        self.assertEqual(str(obj), 'Would you recommend us?')

    def test_material_transfer_detail(self):
        from masters.models import MaterialTransferDetail
        obj = MaterialTransferDetail.objects.create(chasis_number='MTDCH0001', status=MaterialTransferDetail.Status.OUT)
        self.assertIn('MTDCH0001', str(obj))

    def test_opening_stock_vehicle_child(self):
        from masters.models import OpeningStockVehicleChild
        obj = OpeningStockVehicleChild.objects.create(chasis_number='OSVCCH0001', model='Model X')
        self.assertIn('OSVCCH0001', str(obj))

    def test_vehicle_number_child(self):
        from masters.models import VehicleNumberChild
        obj = VehicleNumberChild.objects.create(chasis_number='VNCCH0001', model='Model Y')
        self.assertIn('VNCCH0001', str(obj))

    def test_supplier_names_child(self):
        from masters.models import Supplier, SupplierNamesChild
        supplier = Supplier.objects.create(supplier_name='Names Child Supplier')
        obj = SupplierNamesChild.objects.create(supplier=supplier)
        self.assertEqual(str(obj), 'Names Child Supplier')

    def test_workshop_voucher_creation(self):
        from masters.models import WorkshopVoucherCreation
        obj = WorkshopVoucherCreation.objects.create(customer_name='WVC Customer', amount=Decimal('500'))
        self.assertIn('WVC Customer', str(obj))

    def test_job_card_pre_service_topic_and_condition(self):
        from masters.models import JobCardPreServiceTopic, JobCardParentCondition
        topic = JobCardPreServiceTopic.objects.create(topic='Brake Check')
        condition = JobCardParentCondition.objects.create(topic=topic, condition_text='Front brake worn')
        self.assertEqual(topic.conditions.count(), 1)
        self.assertIn('Front brake worn', str(condition))

    def test_used_vehicle_job_card_pre_service_topic(self):
        from masters.models import UsedVehicleJobCardPreServiceTopic
        obj = UsedVehicleJobCardPreServiceTopic.objects.create(topic='Tyre Check')
        self.assertEqual(str(obj), 'Tyre Check')
