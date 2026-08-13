"""Real-browser flows through the modules built in response to the client review.

The screen pass in test_all_doctype_screens.py proves every page opens. It does
not prove anyone can get work done on one. These drive the actual controls --
typing into inputs, choosing from selects, clicking Add Row, pressing Submit --
for the documents that were unreachable before this round.

Formset add-row is the specific thing worth exercising in a browser. It is
JavaScript that clones a row and renumbers its input names; if the regex behind
it is wrong the extra rows post under the wrong index and vanish silently, and
no Django test can see that because no Django test runs the script.
"""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from accounts.models import Branch, FuelSlip, FuelVoucherMaster
from e2e.base import PlaywrightTestCase
from masters.models import Account, BunkName, FuelFillPurpose, ModeOfPayment, Supplier
from spares.models import Batch, SerialNo, SparesItem


class FuelChainBrowserTests(PlaywrightTestCase):
    """Fuel Slip -> Fuel Voucher -> Fuel Supplier Payment, driven for real."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user('e2e_fuel', is_superuser=True)
        self.login_as(self.user)
        self.purpose = FuelFillPurpose.objects.create(purpose_name='E2E Delivery Run')
        self.bunk = BunkName.objects.create(name='E2E Highway Bunk')

    def test_an_operator_can_create_a_fuel_slip_and_submit_it(self):
        self.goto(reverse('accounts:fuel_slip_create'))
        page = self.page
        page.fill('#id_slip_date', '2026-08-10')
        page.select_option('#id_fuel_type', 'petrol')
        page.select_option('#id_purpose', str(self.purpose.pk))
        page.select_option('#id_bunk_name', str(self.bunk.pk))
        page.select_option('#id_slip_type', 'credit')
        page.select_option('#id_fuel_unit', 'litre')
        page.fill('#id_litre', '25')
        page.fill('#id_amount', '2500')
        page.click('button[form="fuel-form"]')
        page.wait_for_load_state('domcontentloaded')

        slip = FuelSlip.objects.order_by('-pk').first()
        self.assertIsNotNone(slip, 'the fuel slip form did not save anything')
        self.assertEqual(slip.amount, Decimal('2500'))
        self.assertEqual(slip.docstatus, FuelSlip.DocStatus.DRAFT)

        # Submit from the detail page's own button, not by calling the model.
        page.click('button:has-text("Submit")')
        page.wait_for_load_state('domcontentloaded')
        slip.refresh_from_db()
        self.assertEqual(slip.docstatus, FuelSlip.DocStatus.SUBMITTED)

    def test_the_zero_amount_voucher_gate_shows_a_message_not_a_crash(self):
        """The reference refuses a voucher worth nothing. A model error keyed to
        a field the form does not declare would 500 here instead of explaining
        itself, which is the failure this project has hit repeatedly."""
        slip = FuelSlip.objects.create(
            slip_date=date(2026, 8, 1), purpose=self.purpose,
            bunk_name=self.bunk, amount=Decimal('1500'))
        self.goto(reverse('accounts:fuel_voucher_create'))
        page = self.page
        page.select_option('#id_credit_voucher', str(slip.pk))
        page.fill('#id_amount', '0')
        page.click('button[form="fuel-form"]')
        page.wait_for_load_state('domcontentloaded')

        self.assertNotIn('Server Error', page.content())
        self.assertEqual(FuelVoucherMaster.objects.count(), 0)
        self.assertIn('greater than zero', page.content())


class FuelSupplierPaymentFormsetTests(PlaywrightTestCase):
    """The payment carries two child tables, each with its own Add Row script."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user('e2e_fsp', is_superuser=True)
        self.login_as(self.user)
        Branch.objects.create(branch_name='E2E Branch')
        Supplier.objects.create(supplier_name='E2E Bunk Fuels')
        ModeOfPayment.objects.create(name='E2E Bank Transfer')
        Account.objects.create(name='E2E Fuel Bank')

    def test_add_row_renumbers_both_child_tables_independently(self):
        self.goto(reverse('accounts:fuel_supplier_payment_create'))
        page = self.page

        before_details = page.locator('#details-body tr').count()
        before_items = page.locator('#items-body tr').count()

        page.click('.add-row[data-prefix="details"]')
        page.click('.add-row[data-prefix="items"]')
        page.click('.add-row[data-prefix="items"]')

        self.assertEqual(page.locator('#details-body tr').count(), before_details + 1)
        self.assertEqual(page.locator('#items-body tr').count(), before_items + 2)

        # The management forms must agree, or the extra rows post under an index
        # Django ignores and the operator's work disappears without an error.
        self.assertEqual(
            page.input_value('[name="details-TOTAL_FORMS"]'), str(before_details + 1))
        self.assertEqual(
            page.input_value('[name="items-TOTAL_FORMS"]'), str(before_items + 2))

        # And each cloned row must carry its own index, not a duplicate.
        names = page.eval_on_selector_all(
            '#items-body [name]', 'els => els.map(e => e.name)')
        indexed = [n for n in names if n.startswith('items-') and '-amount' in n]
        self.assertEqual(len(indexed), len(set(indexed)),
                         f'cloned rows share an input name: {indexed}')


class InventoryTrackingBrowserTests(PlaywrightTestCase):
    """The tracking flags gate the Serial No and Batch screens entirely."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user('e2e_inv', is_superuser=True)
        self.login_as(self.user)

    def test_flagging_an_item_makes_it_selectable_on_the_serial_screen(self):
        """The flags were on the model and the form but never on the page, so
        nothing could be flagged and both screens offered an empty list."""
        self.goto(reverse('spares:item_create'))
        page = self.page
        page.fill('#id_item_name', 'E2E Tracked Part')
        # These carry model defaults but are required by the form, so a real
        # operator fills them too.
        for field, value in (('uom', 'Nos'), ('opening_stock', '0'),
                             ('valuation_rate', '0'), ('standard_selling_rate', '0'),
                             ('mrp', '0'), ('max_discount', '0'), ('sgst', '9'),
                             ('cgst', '9'), ('reorder_level', '0'),
                             ('reorder_qty', '0'), ('warranty_period_days', '0')):
            page.fill(f'#id_{field}', value)
        page.check('#id_has_serial_no')
        page.check('#id_has_batch_no')
        page.click('button[form="item-form"]')
        page.wait_for_load_state('domcontentloaded')

        item = SparesItem.objects.filter(item_name='E2E Tracked Part').first()
        if item is None:
            shown = page.eval_on_selector_all(
                '.form-error, .text-danger', 'els => els.map(e => e.textContent.trim())')
            self.fail(f'the item form did not save; page reported: {shown}')
        self.assertTrue(item.has_serial_no)

        self.goto(reverse('spares:serial_no_create'))
        options = self.page.eval_on_selector_all(
            '#id_item option', 'els => els.map(e => e.textContent.trim())')
        self.assertTrue(any('E2E Tracked Part' in o for o in options),
                        f'the flagged item is not offered on the serial screen: {options}')

    def test_a_serial_number_can_be_recorded_through_the_screen(self):
        item = SparesItem.objects.create(item_name='E2E Serial Item', has_serial_no=True)
        self.goto(reverse('spares:serial_no_create'))
        page = self.page
        page.fill('#id_serial_no', 'E2E-SN-0001')
        page.select_option('#id_item', str(item.pk))
        page.click('button[form="inv-form"]')
        page.wait_for_load_state('domcontentloaded')
        self.assertTrue(SerialNo.objects.filter(serial_no='E2E-SN-0001').exists())

    def test_a_batch_with_an_impossible_expiry_is_refused_on_screen(self):
        item = SparesItem.objects.create(item_name='E2E Batch Item', has_batch_no=True)
        self.goto(reverse('spares:batch_create'))
        page = self.page
        page.fill('#id_batch_id', 'E2E-B-BAD')
        page.select_option('#id_item', str(item.pk))
        page.fill('#id_manufacturing_date', '2026-06-01')
        page.fill('#id_expiry_date', '2026-01-01')
        page.click('button[form="inv-form"]')
        page.wait_for_load_state('domcontentloaded')

        self.assertNotIn('Server Error', page.content())
        self.assertFalse(Batch.objects.filter(batch_id='E2E-B-BAD').exists())
        self.assertIn('before the manufacturing date', page.content())
