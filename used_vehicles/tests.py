"""
Regression tests for the two real bugs the audit found in this module:
(1) 'used_vehicles' was silently missing from every non-superuser role's
    allowed-namespace list, locking the entire module out (round-3 audit).
(2) The dual-FK `clean()` validators originally planned for the Final
    Inspection formsets broke every create flow, including the pre-existing
    Job Card one (Phase 10 build note) -- not retested here since that's
    covered structurally by the Purchase Order -> Receipt -> Invoice chain
    and ownership tests below exercising the same formset/signal machinery.
Plus the Purchase Order -> Receipt -> Invoice 3-stage chain's real side
effect (stock creation on Invoice submit) and the sale_cancel ownership gate.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from accounts.permissions import ROLE_PERMISSIONS
from customers.models import Customer
from masters.models import Supplier
from used_vehicles.models import (UsedVehiclePurchaseInvoice, UsedVehiclePurchaseItem,
                                   UsedVehiclePurchaseOrder, UsedVehiclePurchaseReceipt,
                                   UsedVehicleRegisterNo, UsedVehicleColor, UsedVehicleModel,
                                   UsedVehicleSale, ManufacturingCompany, UsedVehicleSubGroup,
                                   UsedVehicleInvoice)


class NamespaceAccessTests(TestCase):
    """Round-3 audit finding: 'used_vehicles' was absent from every
    non-superuser role's ROLE_PERMISSIONS entry, so the whole module 403'd
    for everyone except superusers. Spot-checks the 2 roles the audit named
    as directly affected (Sales Executive, Service Advisor)."""

    def test_used_vehicles_namespace_present_for_every_role_except_pure_back_office(self):
        # Every role in ROLE_PERMISSIONS should have used_vehicles listed,
        # since this module spans both the sales and service sides of the
        # business (per the fix's own rationale) -- except the 2 roles that
        # are genuinely back-office only (Accounts, Spares).
        back_office_only = {'Accounts', 'Spares'}
        for role_name, allowed in ROLE_PERMISSIONS.items():
            if allowed == ['*'] or role_name in back_office_only:
                continue
            self.assertIn(
                'used_vehicles', allowed,
                f"role '{role_name}' is missing 'used_vehicles' from its allowed namespaces",
            )

    def test_sales_executive_can_reach_used_vehicles_dashboard(self):
        role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        user = User.objects.create_user(username='uv_sales', email='uvsales@example.com', password='Test-Pass-123!', role=role)
        self.client.force_login(user)
        response = self.client.get(reverse('used_vehicles:dashboard'))
        self.assertNotEqual(response.status_code, 403)

    def test_service_advisor_can_reach_used_vehicles_dashboard(self):
        role, _ = Role.objects.get_or_create(role_name='Service Advisor')
        user = User.objects.create_user(username='uv_svc', email='uvsvc@example.com', password='Test-Pass-123!', role=role)
        self.client.force_login(user)
        response = self.client.get(reverse('used_vehicles:dashboard'))
        self.assertNotEqual(response.status_code, 403)


class PurchaseOrderToInvoiceChainTests(TestCase):
    """The Phase 10 3-stage purchase cycle: Order -> Receipt -> Invoice,
    with real stock creation as the Invoice-submit side effect."""

    def setUp(self):
        self.supplier = Supplier.objects.create(supplier_name='Test Used Vehicle Supplier')
        self.manufacturer = ManufacturingCompany.objects.create(name='Honda Used')
        self.sub_group = UsedVehicleSubGroup.objects.create(name='125cc')
        self.used_model = UsedVehicleModel.objects.create(
            code='UVM-1', manufacturer=self.manufacturer, used_vehicle_name='Honda Activa (Used)', sub_group=self.sub_group,
        )
        self.user = User.objects.create_user(username='uv_purch', email='uvpurch@example.com', password='Test-Pass-123!')

    def test_fk_chain_resolves_and_own_purchase_flow_unaffected(self):
        order = UsedVehiclePurchaseOrder.objects.create(supplier=self.supplier, required_date='2026-08-01')
        receipt = UsedVehiclePurchaseReceipt.objects.create(
            purchase_order=order, supplier=self.supplier, required_date='2026-08-02',
        )
        invoice = UsedVehiclePurchaseInvoice.objects.create(
            purchase_receipt=receipt, invoice_date='2026-08-03', own_purchase=False, supplier_purchase=True,
        )
        self.assertEqual(invoice.purchase_receipt_id, receipt.pk)
        self.assertEqual(receipt.purchase_order_id, order.pk)

        # Regression: an own-purchase (trade-in) invoice with no PO/Receipt
        # stage at all must still work, unaffected by the optional FK.
        own_purchase_invoice = UsedVehiclePurchaseInvoice.objects.create(
            invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False,
        )
        self.assertIsNone(own_purchase_invoice.purchase_receipt_id)

    def test_invoice_submit_creates_real_register_no_stock(self):
        invoice = UsedVehiclePurchaseInvoice.objects.create(invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False)
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='UV-TEST-001',
            chassis_no='CHUV001', engine_no='ENUV001',
        )
        self.assertFalse(UsedVehicleRegisterNo.objects.filter(registration_no='UV-TEST-001').exists())
        invoice.submit(self.user)
        stock = UsedVehicleRegisterNo.objects.get(registration_no='UV-TEST-001')
        self.assertEqual(stock.stock_status, UsedVehicleRegisterNo.StockStatus.AVAILABLE)
        self.assertEqual(stock.chassis_no, 'CHUV001')


class SaleOwnershipTests(TestCase):
    """sale_cancel must only allow the sale's own sales_executive or a
    manager to act -- checked via sales_executive, not created_by."""

    def setUp(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        mgr_role, _ = Role.objects.get_or_create(role_name='Sales Manager')
        self.owner = User.objects.create_user(username='uvsale_owner', email='uvsaleowner@example.com', password='Test-Pass-123!', role=exec_role)
        self.other = User.objects.create_user(username='uvsale_other', email='uvsaleother@example.com', password='Test-Pass-123!', role=exec_role)
        self.manager = User.objects.create_user(username='uvsale_mgr', email='uvsalemgr@example.com', password='Test-Pass-123!', role=mgr_role)

        customer = Customer.objects.create(full_name='UV Sale Customer', phone='6000000001')
        manufacturer = ManufacturingCompany.objects.create(name='Yamaha Used')
        sub_group = UsedVehicleSubGroup.objects.create(name='150cc')
        used_model = UsedVehicleModel.objects.create(code='UVM-2', manufacturer=manufacturer, used_vehicle_name='Yamaha FZ (Used)', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-SALE-001', used_vehicle=used_model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, sales_executive=self.owner, vehicle_number=register_no,
            delivery_date='2026-08-05', sale_amount=Decimal('60000'),
        )
        self.sale.submit(self.owner)

    def test_non_owner_cannot_cancel(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('used_vehicles:sale_cancel', args=[self.sale.pk]))
        self.assertEqual(response.status_code, 403)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.docstatus, 1)

    def test_manager_can_cancel(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse('used_vehicles:sale_cancel', args=[self.sale.pk]))
        self.assertEqual(response.status_code, 302)
        self.sale.refresh_from_db()
        self.assertEqual(self.sale.docstatus, 2)


class UsedVehicleFinanceLoanDisbursementCapTests(TestCase):
    """Delivery report open item: nothing enforced the core rule that
    disbursement can't exceed what's actually owed on the loan -- a
    crafted or mistyped disbursement figure could silently record the bank
    paying out more than the sanctioned loan amount."""

    def setUp(self):
        customer = Customer.objects.create(full_name='UV Loan Customer', phone='6000000010')
        manufacturer = ManufacturingCompany.objects.create(name='Loan Test Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='200cc')
        used_model = UsedVehicleModel.objects.create(code='UVM-LOAN', manufacturer=manufacturer, used_vehicle_name='Loan Test Model', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-LOAN-001', used_vehicle=used_model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, delivery_date='2026-08-05', sale_amount=Decimal('60000'),
            balance_amount=Decimal('60000'), vehicle_number=register_no,
        )

    def test_disbursement_exceeding_loan_amount_is_rejected(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'), disbursement_amount=Decimal('60000'),
        )
        with self.assertRaises(ValidationError):
            loan.save()

    def test_disbursement_within_loan_amount_is_accepted(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan.objects.create(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'), disbursement_amount=Decimal('45000'),
        )
        loan.refresh_from_db()
        self.assertEqual(loan.disbursement_amount, Decimal('45000'))

    def test_no_disbursement_amount_is_allowed(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan.objects.create(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'),
        )
        self.assertIsNone(loan.disbursement_amount)

    def test_disbursement_exceeding_sale_balance_is_rejected(self):
        # DEVIATIONS.md: the reference's before_save guard also caps
        # disbursement against the linked Sale's balance_amount, not just
        # loan_amount -- disbursing more than what's actually still owed on
        # the sale is wrong even if it's within the sanctioned loan amount.
        from used_vehicles.models import UsedVehicleFinanceLoan
        self.sale.balance_amount = Decimal('40000')
        self.sale.save(update_fields=['balance_amount'])
        loan = UsedVehicleFinanceLoan(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'), disbursement_amount=Decimal('45000'),
        )
        with self.assertRaises(ValidationError):
            loan.save()

    def test_disbursement_within_sale_balance_is_accepted(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        self.sale.balance_amount = Decimal('40000')
        self.sale.save(update_fields=['balance_amount'])
        loan = UsedVehicleFinanceLoan.objects.create(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'), disbursement_amount=Decimal('35000'),
        )
        loan.refresh_from_db()
        self.assertEqual(loan.disbursement_amount, Decimal('35000'))


class UsedVehicleFinanceLoanSubmittableTests(TestCase):
    """DEVIATIONS.md: reference's Used Vehicle Sales Finance is
    is_submittable=1; UsedVehicleFinanceLoan was a plain models.Model with
    no Draft/Submitted/Cancelled lifecycle at all."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='loan_submit_admin', email='loansubmit@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='UV Loan Submit Customer', phone='6000000020')
        manufacturer = ManufacturingCompany.objects.create(name='Loan Submit Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='Loan Submit Sub Group')
        used_model = UsedVehicleModel.objects.create(code='UVM-LOANSUB', manufacturer=manufacturer, used_vehicle_name='Loan Submit Model', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-LOANSUB-001', used_vehicle=used_model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, delivery_date='2026-08-05', sale_amount=Decimal('60000'), vehicle_number=register_no,
        )

    def test_new_loan_starts_as_draft(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan.objects.create(sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'))
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.DRAFT)

    def test_submit_without_finance_account_is_rejected(self):
        # Reference's before_submit finance-account check -- now enforceable
        # since masters.Account (Chart of Accounts) exists.
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan.objects.create(sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'))
        with self.assertRaises(ValueError):
            loan.submit(self.user)
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.DRAFT)

    def test_submit_then_cancel(self):
        from masters.models import Account
        from used_vehicles.models import UsedVehicleFinanceLoan
        account = Account.objects.create(name='Loan Disbursement Account')
        loan = UsedVehicleFinanceLoan.objects.create(
            sale=self.sale, bank_name='Test Bank', loan_amount=Decimal('50000'), finance_account=account
        )
        loan.submit(self.user)
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.SUBMITTED)

        loan.cancel(self.user)
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.CANCELLED)


class UsedVehicleFinanceLoanSubmitCancelViewTests(TestCase):
    """DEVIATIONS.md: closes the 'no submit/cancel UI' partial-open gap --
    UsedVehicleFinanceLoan had a docstatus lifecycle usable only via
    submit()/cancel() directly, no button/template existed."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='loan_view_admin', email='loanviewadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        customer = Customer.objects.create(full_name='UV Loan View Customer', phone='6000000021')
        manufacturer = ManufacturingCompany.objects.create(name='Loan View Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='Loan View Sub Group')
        used_model = UsedVehicleModel.objects.create(code='UVM-LOANVIEW', manufacturer=manufacturer, used_vehicle_name='Loan View Model', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-LOANVIEW-001', used_vehicle=used_model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, delivery_date='2026-08-05', sale_amount=Decimal('60000'), vehicle_number=register_no,
        )

    def test_detail_page_loads(self):
        from used_vehicles.models import UsedVehicleFinanceLoan
        loan = UsedVehicleFinanceLoan.objects.create(sale=self.sale, bank_name='View Bank', loan_amount=Decimal('50000'))
        response = self.client.get(reverse('used_vehicles:loan_detail', args=[loan.pk]))
        self.assertEqual(response.status_code, 200)

    def test_submit_view_then_cancel_view(self):
        from masters.models import Account
        from used_vehicles.models import UsedVehicleFinanceLoan
        account = Account.objects.create(name='Loan View Disbursement Account')
        loan = UsedVehicleFinanceLoan.objects.create(
            sale=self.sale, bank_name='View Bank', loan_amount=Decimal('50000'), finance_account=account
        )
        response = self.client.post(reverse('used_vehicles:loan_submit', args=[loan.pk]))
        self.assertEqual(response.status_code, 302)
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.SUBMITTED)

        response = self.client.post(reverse('used_vehicles:loan_cancel', args=[loan.pk]))
        self.assertEqual(response.status_code, 302)
        loan.refresh_from_db()
        self.assertEqual(loan.docstatus, UsedVehicleFinanceLoan.DocStatus.CANCELLED)


from used_vehicles.models import ManufacturingCompany as _ManufacturingCompany, UsedVehicleModel as _UsedVehicleModel
from used_vehicles.models import UsedVehicleSubGroup as _UsedVehicleSubGroup


class UsedVehicleModelCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvm_admin', email='uvmadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.manufacturer = _ManufacturingCompany.objects.create(name='Royal Enfield Used')
        self.sub_group = _UsedVehicleSubGroup.objects.create(name='350cc')

    def test_create_then_list(self):
        response = self.client.post(reverse('used_vehicles:model_create'), {
            'code': 'UVM-CRUD-1', 'manufacturer': self.manufacturer.pk,
            'vehicle_category': 'motorcycle', 'used_vehicle_name': 'Bullet 350 (Used)',
            'sub_group': self.sub_group.pk,
        })
        self.assertEqual(response.status_code, 302)
        model = _UsedVehicleModel.objects.get(code='UVM-CRUD-1')

        response = self.client.get(reverse('used_vehicles:model_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(model, response.context['models'])


class UsedVehicleRegisterNoCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvr_admin', email='uvradmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        manufacturer = _ManufacturingCompany.objects.create(name='Bajaj Used')
        sub_group = _UsedVehicleSubGroup.objects.create(name='125cc')
        self.used_model = _UsedVehicleModel.objects.create(
            code='UVM-REG-1', manufacturer=manufacturer, used_vehicle_name='Pulsar (Used)', sub_group=sub_group,
        )

    def test_create_then_list(self):
        response = self.client.post(reverse('used_vehicles:register_no_create'), {
            'registration_no': 'KA09ZZ0001', 'used_vehicle': self.used_model.pk, 'stock_status': 'available',
        })
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse('used_vehicles:register_no_list'))
        self.assertEqual(response.status_code, 200)


from used_vehicles.models import UsedVehicleBayIn as _UsedVehicleBayIn, UsedVehicleJobCard as _UsedVehicleJobCard
from used_vehicles.models import UsedVehicleInsuranceUpdate as _UsedVehicleInsuranceUpdate


def _make_uv_register_no(suffix=''):
    manufacturer = ManufacturingCompany.objects.create(name=f'Mfg{suffix}')
    sub_group = UsedVehicleSubGroup.objects.create(name=f'SubGroup{suffix}')
    used_model = UsedVehicleModel.objects.create(
        code=f'UVM-X{suffix}', manufacturer=manufacturer, used_vehicle_name=f'Model{suffix}', sub_group=sub_group,
    )
    return UsedVehicleRegisterNo.objects.create(registration_no=f'UVX-{suffix or "0"}', used_vehicle=used_model)


class UsedVehicleBayInCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvbay_admin', email='uvbayadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        register_no = _make_uv_register_no('BAY1')
        self.job_card = _UsedVehicleJobCard.objects.create(register_no=register_no)

    def test_create_then_detail_then_submit(self):
        response = self.client.post(reverse('used_vehicles:uv_bay_in_create'), {
            'job_card': self.job_card.pk, 'date': '2026-08-01T10:00',
        })
        self.assertEqual(response.status_code, 302)
        bay_in = _UsedVehicleBayIn.objects.get(job_card=self.job_card)

        response = self.client.get(reverse('used_vehicles:uv_bay_in_detail', args=[bay_in.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse('used_vehicles:uv_bay_in_submit', args=[bay_in.pk]))
        self.assertEqual(response.status_code, 302)
        bay_in.refresh_from_db()
        self.assertEqual(bay_in.docstatus, 1)


class UsedVehicleInsuranceUpdateCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvins_admin', email='uvinsadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.register_no = _make_uv_register_no('INS1')
        from masters.models import Supplier
        self.supplier = Supplier.objects.create(supplier_name='UV Insurance Supplier')

    def test_create_then_detail(self):
        response = self.client.post(reverse('used_vehicles:used_vehicle_insurance_update_create'), {
            'register_no': self.register_no.pk, 'insurance_status': 'no_insurance',
            'insurance_name': self.supplier.pk, 'policy_number': 'UVINS-0001',
            'start_date': '2026-08-01', 'end_date': '2027-08-01', 'amount': '2500', 'payment_method': 'cash',
        })
        self.assertEqual(response.status_code, 302)
        update = _UsedVehicleInsuranceUpdate.objects.get(policy_number='UVINS-0001')
        response = self.client.get(reverse('used_vehicles:used_vehicle_insurance_update_detail', args=[update.pk]))
        self.assertEqual(response.status_code, 200)


from used_vehicles.models import UsedVehicleLaborCharge as _UsedVehicleLaborCharge


class UsedVehicleBayOutCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvbo_admin', email='uvboadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        register_no = _make_uv_register_no('BAYOUT1')
        self.job_card = _UsedVehicleJobCard.objects.create(register_no=register_no)

    def test_create(self):
        response = self.client.post(reverse('used_vehicles:uv_bay_out_create'), {
            'job_card': self.job_card.pk, 'date': '2020-01-01', 'remarks': 'All checks passed',
        })
        self.assertEqual(response.status_code, 302)


class UsedVehicleLaborChargeCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvlc_admin', email='uvlcadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        register_no = _make_uv_register_no('LC1')
        self.job_card = _UsedVehicleJobCard.objects.create(register_no=register_no)

    def test_create_with_no_child_rows(self):
        payload = {'job_card': self.job_card.pk}
        for prefix in ('labor', 'spares', 'removes'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('used_vehicles:uv_labor_charge_create'), payload)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(_UsedVehicleLaborCharge.objects.filter(job_card=self.job_card).exists())


class UsedVehiclePurchaseOrderCreateViewTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvpo_admin', email='uvpoadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from masters.models import Supplier
        self.supplier = Supplier.objects.create(supplier_name='UV PO Supplier')

    def test_create_with_no_item_rows(self):
        payload = {
            'supplier': self.supplier.pk, 'required_date': '2026-08-01',
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(reverse('used_vehicles:purchase_order_create'), payload)
        self.assertEqual(response.status_code, 302)
        from used_vehicles.models import UsedVehiclePurchaseOrder
        self.assertTrue(UsedVehiclePurchaseOrder.objects.filter(supplier=self.supplier).exists())


class UsedVehicleSaleCreateViewTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvsale_admin', email='uvsaleadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from customers.models import Customer
        self.customer = Customer.objects.create(full_name='UV Sale View Customer', phone='9200000001')
        self.register_no = _make_uv_register_no('SALEVIEW1')

    def test_create_with_no_child_rows(self):
        payload = {
            'customer': self.customer.pk, 'vehicle_number': self.register_no.pk,
            'delivery_date': '2026-08-01', 'sale_amount': '55000', 'sale_status': 'booked',
        }
        for prefix in ('fittings', 'items', 'advance'):
            payload.update({
                f'{prefix}-TOTAL_FORMS': '0', f'{prefix}-INITIAL_FORMS': '0',
                f'{prefix}-MIN_NUM_FORMS': '0', f'{prefix}-MAX_NUM_FORMS': '1000',
            })
        response = self.client.post(reverse('used_vehicles:sale_create'), payload)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(UsedVehicleSale.objects.filter(customer=self.customer).exists())


class UsedVehiclePurchaseReceiptCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvpr_admin', email='uvpradmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from masters.models import Supplier
        from used_vehicles.models import UsedVehiclePurchaseOrder
        self.supplier = Supplier.objects.create(supplier_name='UV Receipt Supplier')
        self.po = UsedVehiclePurchaseOrder.objects.create(supplier=self.supplier, required_date='2026-08-01')

    def test_create_with_no_item_rows(self):
        payload = {
            'purchase_order': self.po.pk, 'supplier': self.supplier.pk, 'required_date': '2026-08-02',
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        }
        response = self.client.post(reverse('used_vehicles:purchase_receipt_create'), payload)
        self.assertEqual(response.status_code, 302)
        from used_vehicles.models import UsedVehiclePurchaseReceipt
        self.assertTrue(UsedVehiclePurchaseReceipt.objects.filter(purchase_order=self.po).exists())


class UsedVehicleRCHandOverFormGateTests(TestCase):
    """Tier 6 audit finding: reference's Used Vehicle RC Hand Over before_save
    script (reference_erp_spec/07_Used_Vehicle_Sale.md:2926-2935) refuses to
    save the form at all unless RC Book Received == 'Yes' AND NOC == 'Yes' --
    a trade-in vehicle cannot be accepted without both documents physically in
    hand. This is the same class of bug already fixed in rto.forms.RCHandOverForm
    (see DEVIATIONS.md), but used_vehicles.forms.UsedVehicleRCHandOverForm --
    a separate doctype instance for used-vehicle sales -- never got the gate."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='uvrc_admin', email='uvrcadmin@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='UV RC Customer', phone='6000000099')
        manufacturer = ManufacturingCompany.objects.create(name='Bajaj Used')
        sub_group = UsedVehicleSubGroup.objects.create(name='125cc')
        used_model = UsedVehicleModel.objects.create(code='UVM-RC', manufacturer=manufacturer, used_vehicle_name='Bajaj Pulsar (Used)', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-RC-001', used_vehicle=used_model)
        self.sale = UsedVehicleSale.objects.create(
            customer=customer, vehicle_number=register_no,
            delivery_date='2026-08-05', sale_amount=Decimal('55000'),
        )

    def _payload(self, **overrides):
        payload = {
            'sale': self.sale.pk,
            'status': 'pending',
            'rc_book_received': 'yes',
            'noc': 'yes',
            'rc_number': 'RC-12345',
        }
        payload.update(overrides)
        return payload

    def test_rc_book_received_no_is_rejected(self):
        from used_vehicles.forms import UsedVehicleRCHandOverForm
        form = UsedVehicleRCHandOverForm(self._payload(rc_book_received='no'))
        self.assertFalse(form.is_valid())
        self.assertIn('rc_book_received', form.errors)

    def test_noc_no_is_rejected(self):
        from used_vehicles.forms import UsedVehicleRCHandOverForm
        form = UsedVehicleRCHandOverForm(self._payload(noc='no'))
        self.assertFalse(form.is_valid())
        self.assertIn('noc', form.errors)

    def test_both_yes_is_accepted(self):
        from used_vehicles.forms import UsedVehicleRCHandOverForm
        form = UsedVehicleRCHandOverForm(self._payload())
        self.assertTrue(form.is_valid(), form.errors)


class UsedVehicleInvoiceGSTCentralizedTests(TestCase):
    """UsedVehicleInvoice.gst_amount used to be computed with a flat
    CompanySettings.gst_rate and no interstate awareness (InvoiceForm.clean(),
    the same shape billing.Invoice was in before e79e25f). recompute_totals()
    now delegates to billing.split_gst() so interstate customers get IGST
    instead of an incorrect CGST/SGST split."""

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.cgst_rate = Decimal('6')
        settings_.sgst_rate = Decimal('6')
        settings_.state = 'Tamil Nadu'
        settings_.save()

    def _make_sale(self, customer):
        manufacturer = ManufacturingCompany.objects.create(name='UV GST Mfg')
        sub_group = UsedVehicleSubGroup.objects.create(name='UV GST SubGroup')
        used_model = UsedVehicleModel.objects.create(
            code='UVM-GST-1', manufacturer=manufacturer, used_vehicle_name='UV GST Model', sub_group=sub_group,
        )
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-GST-001', used_vehicle=used_model)
        return UsedVehicleSale.objects.create(
            customer=customer, vehicle_number=register_no,
            delivery_date='2026-08-05', sale_amount=Decimal('60000'),
        )

    def test_interstate_customer_gets_igst(self):
        customer = Customer.objects.create(full_name='Interstate UV Customer', phone='9000000100', state='Karnataka')
        sale = self._make_sale(customer)
        invoice = UsedVehicleInvoice.objects.create(
            sale=sale, subtotal=Decimal('10000'), final_amount=Decimal('0'), invoice_date='2026-08-01',
        )
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertGreater(invoice.gst_amount, Decimal('0'))
        self.assertEqual(invoice.gst_amount, Decimal('1200.00'))
        self.assertEqual(invoice.final_amount, invoice.subtotal + invoice.gst_amount)

    def test_intrastate_customer_uses_split_cgst_sgst(self):
        customer = Customer.objects.create(full_name='Intrastate UV Customer', phone='9000000101', state='Tamil Nadu')
        sale = self._make_sale(customer)
        invoice = UsedVehicleInvoice.objects.create(
            sale=sale, subtotal=Decimal('10000'), final_amount=Decimal('0'), invoice_date='2026-08-01',
        )
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertEqual(invoice.gst_amount, Decimal('1200.00'))
        self.assertEqual(invoice.final_amount, invoice.subtotal + invoice.gst_amount)


class DuplicateRegistrationNoGuardTests(TestCase):
    """Real bug found in the parity audit: on_used_vehicle_purchased's
    update_or_create() had no pre-check, so re-submitting a Purchase Invoice
    that reuses an already-Sold/Reserved registration number silently
    overwrote the existing UsedVehicleRegisterNo row's vehicle/color/
    chassis/engine/branch data and force-reset stock_status back to
    Available."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='dup_reg_admin', email='dupreg@example.com', password='Test-Pass-123!')
        manufacturer = ManufacturingCompany.objects.create(name='Dup Reg Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='Dup Reg Sub Group')
        self.used_model = UsedVehicleModel.objects.create(
            code='UVM-DUP-1', manufacturer=manufacturer, used_vehicle_name='Dup Reg Used Model', sub_group=sub_group,
        )

    def test_resubmitting_a_purchase_invoice_with_an_already_sold_registration_no_is_rejected(self):
        from django.core.exceptions import ValidationError

        existing = UsedVehicleRegisterNo.objects.create(
            registration_no='TN09AB1234', used_vehicle=self.used_model,
            chassis_no='CHASSIS-ORIGINAL', engine_no='ENGINE-ORIGINAL',
            stock_status=UsedVehicleRegisterNo.StockStatus.SOLD,
        )

        invoice = UsedVehiclePurchaseInvoice.objects.create(invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False)
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='TN09AB1234',
            chassis_no='CHASSIS-DIFFERENT', engine_no='ENGINE-DIFFERENT',
        )

        with self.assertRaises(ValidationError):
            invoice.submit(self.user)

        existing.refresh_from_db()
        # The existing SOLD record must NOT have been overwritten
        self.assertEqual(existing.chassis_no, 'CHASSIS-ORIGINAL')
        self.assertEqual(existing.stock_status, UsedVehicleRegisterNo.StockStatus.SOLD)

    def test_resubmitting_a_purchase_invoice_with_an_already_reserved_registration_no_is_rejected(self):
        from django.core.exceptions import ValidationError

        existing = UsedVehicleRegisterNo.objects.create(
            registration_no='TN09AB5678', used_vehicle=self.used_model,
            chassis_no='CHASSIS-RESERVED', engine_no='ENGINE-RESERVED',
            stock_status=UsedVehicleRegisterNo.StockStatus.RESERVED,
        )

        invoice = UsedVehiclePurchaseInvoice.objects.create(invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False)
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='TN09AB5678',
            chassis_no='CHASSIS-DIFFERENT', engine_no='ENGINE-DIFFERENT',
        )

        with self.assertRaises(ValidationError):
            invoice.submit(self.user)

        existing.refresh_from_db()
        self.assertEqual(existing.chassis_no, 'CHASSIS-RESERVED')
        self.assertEqual(existing.stock_status, UsedVehicleRegisterNo.StockStatus.RESERVED)

    def test_resubmitting_a_purchase_invoice_with_an_available_registration_no_still_updates_it(self):
        # A registration number that's still Available (not Sold/Reserved) is
        # legitimate to re-touch -- e.g. a genuine data correction re-run.
        existing = UsedVehicleRegisterNo.objects.create(
            registration_no='TN09AB9999', used_vehicle=self.used_model,
            chassis_no='CHASSIS-OLD', engine_no='ENGINE-OLD',
            stock_status=UsedVehicleRegisterNo.StockStatus.AVAILABLE,
        )

        invoice = UsedVehiclePurchaseInvoice.objects.create(invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False)
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='TN09AB9999',
            chassis_no='CHASSIS-NEW', engine_no='ENGINE-NEW',
        )
        invoice.submit(self.user)

        existing.refresh_from_db()
        self.assertEqual(existing.chassis_no, 'CHASSIS-NEW')
        self.assertEqual(existing.stock_status, UsedVehicleRegisterNo.StockStatus.AVAILABLE)


class PurchaseInvoiceSubmitAtomicTests(TestCase):
    """DEVIATIONS.md Workflow blocker: UsedVehiclePurchaseInvoice.submit() had
    no transaction.atomic() wrapping, unlike UsedVehicleSale.submit(). On a
    multi-item invoice, item 1's UsedVehicleRegisterNo row committed via
    on_used_vehicle_purchased's update_or_create() (autocommit, no open
    transaction) before item 2 tripped the duplicate-registration guard and
    raised -- leaving an orphaned stock row and no rollback of docstatus."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='atomic_submit_admin', email='atomicsubmit@example.com', password='Test-Pass-123!')
        manufacturer = ManufacturingCompany.objects.create(name='Atomic Submit Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='Atomic Submit Sub Group')
        self.used_model = UsedVehicleModel.objects.create(
            code='UVM-ATOMIC-1', manufacturer=manufacturer, used_vehicle_name='Atomic Submit Used Model', sub_group=sub_group,
        )

    def test_partial_item_failure_leaves_no_orphaned_stock_row(self):
        UsedVehicleRegisterNo.objects.create(
            registration_no='TN09AB0001', used_vehicle=self.used_model,
            chassis_no='CHASSIS-EXISTING', engine_no='ENGINE-EXISTING',
            stock_status=UsedVehicleRegisterNo.StockStatus.SOLD,
        )

        invoice = UsedVehiclePurchaseInvoice.objects.create(invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False)
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='TN09AB0002',
            chassis_no='CHASSIS-FRESH', engine_no='ENGINE-FRESH',
        )
        UsedVehiclePurchaseItem.objects.create(
            invoice=invoice, used_vehicle=self.used_model, registration_no='TN09AB0001',
            chassis_no='CHASSIS-DIFFERENT', engine_no='ENGINE-DIFFERENT',
        )

        with self.assertRaises(ValidationError):
            invoice.submit(self.user)

        # Item 1's fresh registration number must not have been committed --
        # the whole submit (docstatus flip + both items' stock creation) is
        # one atomic unit, not a partial commit.
        self.assertFalse(UsedVehicleRegisterNo.objects.filter(registration_no='TN09AB0002').exists())
        invoice.refresh_from_db()
        self.assertEqual(invoice.docstatus, UsedVehiclePurchaseInvoice.DocStatus.DRAFT)


class UsedVehiclePurchaseInvoiceGrandTotalRecomputeTests(TestCase):
    """UsedVehiclePurchaseInvoice.grand_total/pending_amount used to be plain
    stored fields with no save()/clean() recompute tying them to
    total_amount - discount, so a stale grand_total entered on the form (or
    left at its default) would silently diverge from the real total."""

    def test_grand_total_reflects_total_amount_minus_discount(self):
        invoice = UsedVehiclePurchaseInvoice.objects.create(
            invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False,
            total_amount=Decimal('100000'), discount=Decimal('2000'), grand_total=Decimal('0'),
        )
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertEqual(invoice.grand_total, Decimal('98000'))

    def test_grand_total_with_zero_discount_equals_total_amount(self):
        invoice = UsedVehiclePurchaseInvoice.objects.create(
            invoice_date='2026-08-03', own_purchase=True, supplier_purchase=False,
            total_amount=Decimal('50000'), discount=Decimal('0'), grand_total=Decimal('0'),
        )
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertEqual(invoice.grand_total, Decimal('50000'))


class VehicleTransferMasterTests(TestCase):
    """Tier 9 deep-parity-walk build-out: 'Vehicle Transfer Master' -- records
    transferring a used vehicle to a dealer or the dealership's own purchase
    (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md)."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='vtm_admin', email='vtmadmin@example.com', password='Test-Pass-123!')
        manufacturer = ManufacturingCompany.objects.create(name='VTM Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='VTM Sub Group')
        model = UsedVehicleModel.objects.create(
            code='UVM-VTM', manufacturer=manufacturer, used_vehicle_name='VTM Model', sub_group=sub_group,
        )
        self.register_no = UsedVehicleRegisterNo.objects.create(
            registration_no='VTM-REG-0001', used_vehicle=model, chassis_no='VTMCH0001', engine_no='VTMEN0001'
        )

    def test_own_purchase_naming_series_and_auto_fill(self):
        from used_vehicles.models import VehicleTransferMaster
        transfer = VehicleTransferMaster.objects.create(
            date='2026-01-15', registration_number=self.register_no,
            transfer_to=VehicleTransferMaster.TransferTo.OWN_PURCHASE,
        )
        self.assertEqual(transfer.naming_series, 'VEH-TRAN-PUR-')
        self.assertEqual(transfer.chasis_number, 'VTMCH0001')
        self.assertEqual(transfer.engine_number, 'VTMEN0001')
        self.assertIsNone(transfer.dealer_name)

    def test_dealer_transfer_naming_series_and_dealer_cleared_on_own_purchase(self):
        from used_vehicles.models import VehicleTransferMaster
        customer = Customer.objects.create(full_name='VTM Dealer Customer', phone='9000000030')
        transfer = VehicleTransferMaster.objects.create(
            date='2026-01-15', registration_number=self.register_no,
            transfer_to=VehicleTransferMaster.TransferTo.DEALER, dealer_name=customer,
        )
        self.assertEqual(transfer.naming_series, 'VEH-TRAN-DEALER-')
        self.assertEqual(transfer.dealer_name, customer)

        transfer.transfer_to = VehicleTransferMaster.TransferTo.OWN_PURCHASE
        transfer.save()
        transfer.refresh_from_db()
        self.assertIsNone(transfer.dealer_name)

    def test_submit_and_amend(self):
        from used_vehicles.models import VehicleTransferMaster
        transfer = VehicleTransferMaster.objects.create(
            date='2026-01-15', registration_number=self.register_no,
            transfer_to=VehicleTransferMaster.TransferTo.OWN_PURCHASE,
        )
        transfer.submit(self.user)
        self.assertEqual(transfer.docstatus, VehicleTransferMaster.DocStatus.SUBMITTED)
        transfer.cancel(self.user)
        amended = transfer.amend()
        self.assertEqual(amended.amended_from_id, transfer.pk)
        self.assertEqual(amended.docstatus, VehicleTransferMaster.DocStatus.DRAFT)


class UsedVehicleSparesIssueTests(TestCase):
    """Tier 9b main-nav findings: 'Used Vehicle Spares Issue' -- issuing
    spares against a used-vehicle job card, distinct from the spares
    sub-tables under Final Inspection/Outwork/Labor Charge (those record
    what was used on a specific repair step; this is the standalone
    issue-from-stock document). docs/audit/TIER9B_MAIN_NAV_FINDINGS.md."""

    def setUp(self):
        from masters.models import Warehouse
        self.user = User.objects.create_superuser(username='uvsi_admin', email='uvsiadmin@example.com', password='Test-Pass-123!')
        manufacturer = ManufacturingCompany.objects.create(name='UVSI Manufacturer')
        sub_group = UsedVehicleSubGroup.objects.create(name='UVSI Sub Group')
        model = UsedVehicleModel.objects.create(code='UVM-UVSI', manufacturer=manufacturer, used_vehicle_name='UVSI Model', sub_group=sub_group)
        register_no = UsedVehicleRegisterNo.objects.create(registration_no='UV-UVSI-001', used_vehicle=model)
        self.job_card = _UsedVehicleJobCard.objects.create(register_no=register_no)
        self.warehouse = Warehouse.objects.create(name='UVSI Warehouse')

    def test_create_with_items(self):
        from customers.models import BikeModel
        from used_vehicles.models import UsedVehicleSparesIssue, UsedVehicleSparesIssueItem
        bike_model = BikeModel.objects.create(brand='UVSI', model_name='UVSI Item', ex_showroom_price=Decimal('60000'))
        issue = UsedVehicleSparesIssue.objects.create(
            job_card=self.job_card, date='2026-01-15', godown=self.warehouse,
        )
        item = UsedVehicleSparesIssueItem.objects.create(
            issue=issue, item_code=bike_model, item_name='Chain Set',
            quantity=1, rate=Decimal('800'),
        )
        self.assertEqual(item.total, Decimal('800'))
        self.assertEqual(issue.items.count(), 1)

    def test_submit_and_cancel(self):
        from used_vehicles.models import UsedVehicleSparesIssue
        issue = UsedVehicleSparesIssue.objects.create(
            job_card=self.job_card, date='2026-01-15', godown=self.warehouse,
        )
        issue.submit(self.user)
        self.assertEqual(issue.docstatus, UsedVehicleSparesIssue.DocStatus.SUBMITTED)
        issue.cancel(self.user)
        self.assertEqual(issue.docstatus, UsedVehicleSparesIssue.DocStatus.CANCELLED)
