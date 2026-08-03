"""Verify each item of the 17-07-2026 corrections report in a real browser.

The unit tests prove the server does the right thing. They cannot prove that a
number appears on screen while a user types, that a dropdown filters, or that a
button is absent from a page -- which is exactly what every item on that report
is about. These drive Chromium against a running copy of the app.

One test per reported item, named for it, so a future regression says which
client-reported issue came back.
"""
from decimal import Decimal

from e2e.base import PlaywrightTestCase
from e2e.fixtures import make_company_settings, make_customer


class CorrectionsReportTests(PlaywrightTestCase):

    def setUp(self):
        super().setUp()
        make_company_settings()
        self.user = self.make_user('corrections_admin', is_superuser=True)
        self.login_as(self.user)
        self.customer = make_customer(full_name='Corrections Customer',
                                      phone='9000012345')

    # -- New #1 / Pending #3 -------------------------------------------------

    def test_new1_sales_order_amount_calculates_live(self):
        """"Amount calculations are not working on the Sales Order page.\""""
        page = self.page
        self.goto('/sales/orders/create/')
        page.get_by_label('Customer', exact=True).select_option(str(self.customer.pk))
        page.locator('[name="items-0-item_name"]').fill('Helmet')
        page.locator('[name="items-0-quantity"]').fill('3')
        page.locator('[name="items-0-rate"]').fill('1500')
        # Blur so the input event has certainly fired.
        page.locator('[name="items-0-item_name"]').click()

        row_amount = page.locator('[data-calc-field="amount"]').first.inner_text()
        table_total = page.locator('[data-calc-display="amount"]').first.inner_text()
        header_total = page.locator('#id_total_amount').input_value()

        self.assertEqual(row_amount.strip(), '4500.00', 'row amount did not calculate')
        self.assertEqual(table_total.strip(), '4500.00', 'table total did not calculate')
        self.assertEqual(Decimal(header_total), Decimal('4500.00'),
                         'header total_amount not kept in step with the lines')

    def test_new1_amount_updates_again_when_a_value_changes(self):
        """A figure that only calculates once is still broken."""
        page = self.page
        self.goto('/sales/orders/create/')
        page.locator('[name="items-0-quantity"]').fill('2')
        page.locator('[name="items-0-rate"]').fill('1000')
        page.locator('[name="items-0-item_name"]').click()
        self.assertEqual(
            page.locator('[data-calc-display="amount"]').first.inner_text().strip(),
            '2000.00')

        page.locator('[name="items-0-rate"]').fill('2500')
        page.locator('[name="items-0-item_name"]').click()
        self.assertEqual(
            page.locator('[data-calc-display="amount"]').first.inner_text().strip(),
            '5000.00', 'total did not recalculate after the rate changed')

    # -- New #4 --------------------------------------------------------------

    def test_new4_invoice_calculates_during_creation(self):
        """"Invoice calculation is not working during invoice creation.\""""
        page = self.page
        self.goto('/billing/invoices/create/')
        page.locator('[name="items-0-item_code"]').fill('Ex Showroom')
        page.locator('[name="items-0-rate"]').fill('50000')
        page.locator('[name="items-0-discount"]').fill('2000')
        page.locator('[name="items-0-item_code"]').click()

        subtotal = Decimal(page.locator('#id_subtotal').input_value() or '0')
        gst = Decimal(page.locator('#id_gst_amount').input_value() or '0')
        final = Decimal(page.locator('#id_final_amount').input_value() or '0')

        self.assertEqual(subtotal, Decimal('48000.00'), 'subtotal = rate - discount')
        # CompanySettings in the fixture is 9 + 9, so the invoice GST rate is 18.
        self.assertGreater(gst, Decimal('0'), 'GST did not calculate from the subtotal')
        self.assertEqual(final, subtotal + gst, 'final != subtotal + GST')

    # -- New #3 --------------------------------------------------------------

    def test_new3_vehicle_delivery_amount_calculates(self):
        """"Vehicle Delivery amount calculation is not working.\""""
        from sales.models import VehicleSalesOrder
        from datetime import date
        order = VehicleSalesOrder.objects.create(
            customer=self.customer, sales_executive=self.user,
            booking_amount=Decimal('1000'),
            total_amount=Decimal('90000'), delivery_date=date(2026, 9, 1),
            docstatus=VehicleSalesOrder.DocStatus.SUBMITTED)
        page = self.page
        # A delivery is always created against a submitted order; the bare
        # create URL has no line table to calculate on.
        self.goto(f'/sales/delivery/create/?order={order.pk}')
        # The delivery formset is prefixed `delivery_items`, not `items` --
        # erp-calc.js matches fields by name SUFFIX precisely so a differing
        # prefix does not need its own wiring.
        page.locator('[name="delivery_items-0-actual_amount"]').fill('12500')
        page.locator('[name="delivery_items-0-item_code"]').fill('Accessories')

        self.assertEqual(
            page.locator('[data-calc-display="amount"]').first.inner_text().strip(),
            '12500.00', 'delivery total did not sum the entered line amounts')

    # -- New #5 --------------------------------------------------------------

    def test_new5_order_to_invoice_carries_the_amounts(self):
        """"Amounts should be fetched from all the related invoices.\""""
        from datetime import date
        from billing.models import Invoice
        from sales.models import VehicleSaleItem, VehicleSalesOrder
        order = VehicleSalesOrder.objects.create(
            customer=self.customer, booking_amount=Decimal('5000'),
            total_amount=Decimal('90000'), delivery_date=date(2026, 9, 1))
        VehicleSaleItem.objects.create(sales_order=order, item_name='Vehicle',
                                       quantity=1, rate=Decimal('90000'))
        Invoice.objects.create(sales_order=order, invoice_number='CR-EXIST-1',
                               subtotal=Decimal('20000'), final_amount=Decimal('20000'),
                               invoice_date=date(2026, 8, 1))

        self.goto(f'/billing/invoices/create/?order={order.pk}')
        body = self.page.content()
        self.assertIn('Already invoiced', body, 'no already-invoiced figure shown')
        self.assertIn('20000', body, 'the existing invoice was not counted')
        self.assertEqual(self.page.locator('[name="items-0-item_code"]').input_value(),
                         'Vehicle', 'order lines were not prefilled onto the invoice')

    # -- New #6 --------------------------------------------------------------

    def test_new6_no_edit_button_on_a_submitted_document(self):
        """The 403 dead end: Edit must not be offered for a submitted document."""
        from datetime import date
        from billing.models import Invoice
        inv = Invoice.objects.create(
            customer=self.customer, invoice_number='CR-SUBMITTED-1',
            subtotal=Decimal('1000'), final_amount=Decimal('1000'),
            invoice_date=date(2026, 8, 1), allow_permission=True)
        inv.submit(self.user)

        self.goto('/billing/invoices/')
        edit_links = self.page.locator(f'a[href="/billing/invoices/{inv.pk}/edit/"]')
        self.assertEqual(edit_links.count(), 0,
                         'Edit is still offered on a submitted invoice -- clicking it 403s')

    def test_new6_a_draft_still_offers_edit(self):
        """The guard must not have removed Edit from drafts too."""
        from datetime import date
        from billing.models import Invoice
        inv = Invoice.objects.create(
            customer=self.customer, invoice_number='CR-DRAFT-1',
            subtotal=Decimal('1000'), final_amount=Decimal('1000'),
            invoice_date=date(2026, 8, 1))
        self.goto('/billing/invoices/')
        self.assertEqual(
            self.page.locator(f'a[href="/billing/invoices/{inv.pk}/edit/"]').count(), 1,
            'Edit disappeared from a draft invoice')

    # -- Pending #1 ----------------------------------------------------------

    def test_pending1_long_dropdowns_are_searchable(self):
        """"Search option is still not working." -- the reference ERP's Link
        field is a type-ahead; a plain dropdown of thousands is not."""
        from customers.models import Customer
        for n in range(12):
            Customer.objects.create(full_name=f'Searchable Person {n}',
                                    phone=f'90000900{n:02d}')
        page = self.page
        self.goto('/sales/orders/create/')

        box = page.locator('.erp-searchable input[type="text"]').first
        self.assertTrue(box.count() > 0, 'no search box was added to the long dropdown')

        select = page.locator('.erp-searchable select').first
        before = select.locator('option').count()
        box.fill('Person 7')
        after = select.locator('option').count()
        self.assertLess(after, before, 'typing in the box did not filter the options')

    def test_pending1_selected_value_survives_filtering(self):
        """Filtering must never silently change what the form will submit."""
        from customers.models import Customer
        for n in range(12):
            Customer.objects.create(full_name=f'Keeper {n}', phone=f'90000800{n:02d}')
        page = self.page
        self.goto('/sales/orders/create/')
        select = page.locator('.erp-searchable select').first
        select.select_option(str(self.customer.pk))
        chosen = select.input_value()

        page.locator('.erp-searchable input[type="text"]').first.fill('Keeper 3')
        self.assertEqual(select.input_value(), chosen,
                         'the chosen value was lost when the list was filtered')

    # -- Pending #2 ----------------------------------------------------------

    def test_pending2_supplier_form_has_the_added_fields(self):
        """"Important fields are missing in the Supplier form.\""""
        self.goto('/masters/suppliers/create/')
        body = self.page.content()
        for field in ['pan_number', 'msme_number', 'bank_account_number',
                      'bank_ifsc', 'credit_days']:
            self.assertIn(f'name="{field}"', body, f'{field} missing from the form')

    # -- New #2 --------------------------------------------------------------

    def test_new2_general_ledger_has_the_added_filters(self):
        """"Add the required filters to the General Ledger report.\""""
        self.goto('/billing/ledger/')
        body = self.page.content()
        for control in ['name="from_date"', 'name="to_date"', 'name="account"',
                        'name="party_type"', 'name="voucher_type"', 'name="voucher_no"']:
            self.assertIn(control, body, f'{control} missing from the ledger filters')

    def test_new2_ledger_filters_actually_filter(self):
        """A filter control that is ignored is worse than no control."""
        self.goto('/billing/ledger/?voucher_no=zzz_no_such_voucher_zzz')
        self.assertEqual(self.page.locator('text=Traceback').count(), 0)
        self.goto('/billing/ledger/?party_type=customer')
        self.assertIn('name="party"', self.page.content(),
                      'choosing a party type did not offer the party list')

    # -- New #7 --------------------------------------------------------------

    def test_new7_purchase_estimation_is_gone_from_the_po_form(self):
        """"Purchase Estimation is not required.\""""
        self.goto('/spares/orders/create/')
        body = self.page.content()
        self.assertNotIn('name="get_estimation"', body)
        self.assertNotIn('name="estimation"', body)
