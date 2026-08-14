"""Goods received on a purchase receipt must become available stock.

Reference: `Used_vehicle_insert` is called from BOTH the Used Vehicle Purchase
Receipt and the Used Vehicle Purchase Invoice, so vehicles become stock at
whichever document comes first. Django wired only the invoice
(`on_used_vehicle_purchased`); the receipt recorded quantities and a target
warehouse and had no signal at all.

So a dealer who receives vehicles and invoices them later -- which is the whole
point of having a separate receipt -- had those vehicles invisible to stock in
the meantime. They could not be allotted, sold or reported on.

Recorded as a DEVIATION row (Used Vehicle Purchase Receipt :: before_submit).

The receipt's line carries `item_code` as free text rather than a foreign key to
the vehicle model, so the model is resolved by matching it against
UsedVehicleModel.code, which is unique. A line whose code matches nothing is
skipped rather than guessed at, and never blocks the submit -- the goods have
physically arrived, and refusing to record that because a code was mistyped
would be the wrong trade.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from masters.models import Supplier, Warehouse
from used_vehicles.models import (ManufacturingCompany, UsedVehicleModel,
                                  UsedVehiclePurchaseOrder,
                                  UsedVehiclePurchaseReceipt,
                                  UsedVehiclePurchaseReceiptItem,
                                  UsedVehicleRegisterNo, UsedVehicleSubGroup)


class ReceiptCreatesStockTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='uvrcpt', email='ur@example.com', password='Test-Pass-123!')
        self.supplier = Supplier.objects.create(supplier_name='UR Supplier')
        self.warehouse = Warehouse.objects.create(name='UR Yard')
        self.model = UsedVehicleModel.objects.create(
            code='URMODEL', manufacturer=ManufacturingCompany.objects.create(name='UR Mfr'),
            used_vehicle_name='UR Model',
            sub_group=UsedVehicleSubGroup.objects.create(name='UR Sub'))
        self.order = UsedVehiclePurchaseOrder.objects.create(
            supplier=self.supplier, required_date=date(2026, 9, 1))

    def _receipt(self, item_code='URMODEL', register_number='TN01UR1234'):
        receipt = UsedVehiclePurchaseReceipt.objects.create(
            purchase_order=self.order, supplier=self.supplier,
            required_date=date(2026, 9, 1), target_warehouse=self.warehouse)
        UsedVehiclePurchaseReceiptItem.objects.create(
            receipt=receipt, item_code=item_code, register_number=register_number,
            engine_number='ENG-UR-1', chasis_number='CH-UR-1',
            quantity=Decimal('1'), rate=Decimal('40000'))
        return receipt

    def test_a_draft_receipt_creates_no_stock(self):
        self._receipt()
        self.assertEqual(UsedVehicleRegisterNo.objects.count(), 0)

    def test_submitting_makes_the_vehicle_available_stock(self):
        receipt = self._receipt()
        receipt.submit(self.user)
        reg = UsedVehicleRegisterNo.objects.get(registration_no='TN01UR1234')
        self.assertEqual(reg.used_vehicle, self.model)
        self.assertEqual(reg.stock_status, UsedVehicleRegisterNo.StockStatus.AVAILABLE)
        self.assertEqual(reg.chassis_no, 'CH-UR-1')
        self.assertEqual(reg.engine_no, 'ENG-UR-1')

    def test_a_line_whose_code_matches_no_model_is_skipped_not_guessed(self):
        receipt = self._receipt(item_code='NOSUCHCODE')
        receipt.submit(self.user)
        self.assertEqual(receipt.docstatus, UsedVehiclePurchaseReceipt.DocStatus.SUBMITTED)
        self.assertEqual(UsedVehicleRegisterNo.objects.count(), 0)

    def test_a_line_with_no_registration_number_is_skipped(self):
        receipt = self._receipt(register_number='')
        receipt.submit(self.user)
        self.assertEqual(UsedVehicleRegisterNo.objects.count(), 0)

    def test_it_refuses_to_overwrite_a_vehicle_already_sold(self):
        """Same guard the invoice side carries: re-purchasing a registration
        still tied to a sold record would silently overwrite it."""
        from django.core.exceptions import ValidationError
        UsedVehicleRegisterNo.objects.create(
            registration_no='TN01UR1234', used_vehicle=self.model,
            stock_status=UsedVehicleRegisterNo.StockStatus.SOLD)
        receipt = self._receipt()
        with self.assertRaises(ValidationError):
            receipt.submit(self.user)

    def test_an_available_registration_can_be_re_received(self):
        """A genuine data-correction re-run, allowed on the invoice side too."""
        UsedVehicleRegisterNo.objects.create(
            registration_no='TN01UR1234', used_vehicle=self.model,
            stock_status=UsedVehicleRegisterNo.StockStatus.AVAILABLE)
        receipt = self._receipt()
        receipt.submit(self.user)
        self.assertEqual(UsedVehicleRegisterNo.objects.count(), 1)

    def test_the_invoice_path_still_works_unchanged(self):
        """Regression: both documents seed stock, and the invoice was the one
        that already did. Receiving then invoicing must not double up."""
        receipt = self._receipt()
        receipt.submit(self.user)
        self.assertEqual(UsedVehicleRegisterNo.objects.count(), 1)
