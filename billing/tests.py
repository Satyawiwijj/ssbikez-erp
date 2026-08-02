"""
Regression tests for the negative-discount validator gap found in round 4
of the audit: several discount fields fed directly into a real financial
subtraction with no lower bound, so a negative value would silently
*increase* a computed total/profit figure instead of being rejected.

These test the model field's own validators in isolation (not a full
object graph) since the defect and the fix are both at the field level.
"""
from django.core.exceptions import ValidationError
from django.test import TestCase

from billing.models import Invoice, InvoiceItem


class NegativeDiscountValidatorTests(TestCase):

    def test_invoiceitem_discount_rejects_negative(self):
        field = InvoiceItem._meta.get_field('discount')
        with self.assertRaises(ValidationError):
            field.clean(-10, None)

    def test_invoiceitem_discount_accepts_zero_and_positive(self):
        field = InvoiceItem._meta.get_field('discount')
        field.clean(0, None)
        field.clean(50, None)

    def test_invoice_discount_amount_rejects_negative(self):
        field = Invoice._meta.get_field('discount_amount')
        with self.assertRaises(ValidationError):
            field.clean(-1, None)

    def test_invoice_delivery_discount_rejects_negative(self):
        field = Invoice._meta.get_field('delivery_discount')
        with self.assertRaises(ValidationError):
            field.clean(-1, None)

    def test_invoice_sales_order_discount_amount_rejects_negative(self):
        field = Invoice._meta.get_field('sales_order_discount_amount')
        with self.assertRaises(ValidationError):
            field.clean(-1, None)


from decimal import Decimal as _Decimal

from django.test import TestCase as _TestCase
from django.urls import reverse as _reverse

from accounts.models import User as _User
from customers.models import Customer as _Customer
from sales.models import VehicleSalesOrder as _VehicleSalesOrder


def _make_order(suffix=''):
    customer = _Customer.objects.create(full_name=f'Billing Customer{suffix}', phone=f'400000000{suffix or "0"}')
    return _VehicleSalesOrder.objects.create(
        customer=customer, booking_amount=_Decimal('1000'), total_amount=_Decimal('100000'),
    )


class InsurancePolicyCRUDTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='ins_admin', email='insadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_detail_update_round_trip(self):
        order = _make_order('IP1')
        response = self.client.post(_reverse('billing:insurance_policy_create'), {
            'sales_order': order.pk, 'provider_name': 'ICICI Lombard', 'policy_number': 'POL-0001',
            'premium_amount': '3500', 'start_date': '2026-08-01', 'end_date': '2027-08-01',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import InsurancePolicy
        policy = InsurancePolicy.objects.get(policy_number='POL-0001')

        response = self.client.get(_reverse('billing:insurance_policy_detail', args=[policy.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(_reverse('billing:insurance_policy_update', args=[policy.pk]), {
            'sales_order': order.pk, 'provider_name': 'ICICI Lombard', 'policy_number': 'POL-0001',
            'premium_amount': '4000', 'start_date': '2026-08-01', 'end_date': '2027-08-01',
        })
        self.assertEqual(response.status_code, 302)
        policy.refresh_from_db()
        self.assertEqual(policy.premium_amount, _Decimal('4000'))


class FinanceLoanCRUDTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='loan_admin', email='loanadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_detail_update_round_trip(self):
        order = _make_order('LN1')
        response = self.client.post(_reverse('billing:loan_create'), {
            'sales_order': order.pk, 'bank_name': 'HDFC Bank', 'loan_amount': '60000',
            'loan_status': 'active', 'hp_status': 'not_applicable',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import FinanceLoan
        loan = FinanceLoan.objects.get(sales_order=order)

        response = self.client.get(_reverse('billing:loan_detail', args=[loan.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.get(_reverse('billing:loan_list'))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(_reverse('billing:loan_update', args=[loan.pk]), {
            'sales_order': order.pk, 'bank_name': 'HDFC Bank', 'loan_amount': '65000',
            'loan_status': 'closed', 'hp_status': 'not_applicable',
        })
        self.assertEqual(response.status_code, 302)
        loan.refresh_from_db()
        self.assertEqual(loan.loan_status, 'closed')


class FinanceLoanTier9bFieldsTests(_TestCase):
    """Tier 9b main-nav findings: Sales Finance's real field gaps against
    billing.FinanceLoan -- DocStatusMixin conversion + 11 new fields, mirroring
    the same conversion already done for used_vehicles.UsedVehicleFinanceLoan
    (reference_erp_spec/18_Sales_Form.md:2340-2364,
    docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from customers.models import BikeModel, Customer
        from masters.models import FinanceCompany, OrderFormSeries
        from accounts.models import Branch
        from billing.models import FinanceLoan

        order = _make_order('LN9B')
        customer = Customer.objects.create(full_name='LN9B Customer', phone='9000000900')
        bike_model = BikeModel.objects.create(brand='Honda', model_name='LN9B Activa', ex_showroom_price=_Decimal('80000'))
        branch = Branch.objects.create(branch_name='LN9B Branch')
        order_form = OrderFormSeries.objects.create(order_form_no='LN9B-ORD-0001', branch=branch)
        finance = FinanceCompany.objects.create(name='LN9B Finance Co')

        loan = FinanceLoan.objects.create(
            sales_order=order, bank_name='HDFC Bank', loan_amount=_Decimal('60000'),
            entry_date='2026-08-01', order_form=order_form, customer_name=customer,
            vehicle_name=bike_model, branch=branch, edit_finance_name=True, finance_name=finance,
            emi_months=12, pfdc_amount=_Decimal('500'), disbursement_amount=_Decimal('59500'),
            approval_date='2026-08-02', approval_no='APR-9B-001',
        )
        loan.refresh_from_db()
        self.assertEqual(loan.order_form, order_form)
        self.assertEqual(loan.customer_name, customer)
        self.assertEqual(loan.vehicle_name, bike_model)
        self.assertTrue(loan.edit_finance_name)
        self.assertEqual(loan.finance_name, finance)
        self.assertEqual(loan.emi_months, 12)
        self.assertEqual(loan.pfdc_amount, _Decimal('500'))
        self.assertEqual(loan.disbursement_amount, _Decimal('59500'))
        self.assertEqual(loan.approval_no, 'APR-9B-001')
        self.assertEqual(loan.docstatus, loan.DocStatus.DRAFT)


class PaymentTier9bFieldsTests(_TestCase):
    """Tier 9b main-nav findings: Customer Payment's real field gaps against
    billing.Payment (reference_erp_spec/14_Receipts.md:3-29,
    docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from accounts.models import Branch
        from masters.models import ModeOfPayment
        from billing.models import Payment

        order = _make_order('PAY9B1')
        invoice = Invoice.objects.create(
            sales_order=order, invoice_number='PAY9B-INV-0001', subtotal=_Decimal('10000'),
            final_amount=_Decimal('10000'), invoice_date='2026-08-01',
        )
        branch = Branch.objects.create(branch_name='PAY9B Branch')
        mode = ModeOfPayment.objects.create(name='Bank Transfer')

        payment = Payment.objects.create(
            invoice=invoice, payment_method=Payment.Method.NEFT, amount=_Decimal('10000'),
            branch=branch, pay_mode=mode, bank_name='HDFC Bank', bank_ref_no='REF-9B-001',
            bank_ref_date='2026-08-02', payment_default_account='Default Bank Account',
        )
        payment.refresh_from_db()
        self.assertEqual(payment.branch, branch)
        self.assertEqual(payment.pay_mode, mode)
        self.assertEqual(payment.bank_name, 'HDFC Bank')
        self.assertEqual(payment.bank_ref_no, 'REF-9B-001')
        self.assertEqual(payment.payment_default_account, 'Default Bank Account')

    def test_customer_items_allocation_already_covers_multi_invoice(self):
        # PaymentAllocation already covers this -- see docs/audit/DEVIATIONS.md
        # ("Customer Payment multi-invoice allocation") and the Tier 9b
        # correction of the customer_items CSV row (was stale-Missing).
        from billing.models import Payment, PaymentAllocation
        order = _make_order('PAY9B2')
        invoice1 = Invoice.objects.create(
            sales_order=order, invoice_number='PAY9B-INV-0002', subtotal=_Decimal('5000'),
            final_amount=_Decimal('5000'), invoice_date='2026-08-01',
        )
        invoice2 = Invoice.objects.create(
            sales_order=order, invoice_number='PAY9B-INV-0003', subtotal=_Decimal('3000'),
            final_amount=_Decimal('3000'), invoice_date='2026-08-01',
        )
        payment = Payment.objects.create(
            invoice=invoice1, payment_method=Payment.Method.CASH, amount=_Decimal('8000'),
        )
        allocation = PaymentAllocation.objects.create(
            payment=payment, invoice=invoice2, allocated_amount=_Decimal('3000'),
        )
        self.assertEqual(payment.additional_allocations.count(), 1)
        self.assertEqual(allocation.invoice, invoice2)


class InvoiceLifecycleCRUDTests(_TestCase):
    """Invoice create (auto GST calc) -> MD approval gate -> submit,
    covering the real create view rather than direct model construction."""

    def setUp(self):
        self.user = _User.objects.create_superuser(username='inv_admin', email='invadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_invoice_create_computes_gst_from_subtotal(self):
        # subtotal is posted as '0' (not '100000') because Invoice.recompute_totals()
        # now derives subtotal from the InvoiceItem line items after the items
        # formset saves -- a posted subtotal is no longer authoritative. This test
        # previously posted subtotal=100000 with zero line items and asserted it
        # survived untouched, which was asserting the pre-fix bug (client report:
        # "Invoice calculation is not working during invoice creation").
        order = _make_order('INV1')
        response = self.client.post(_reverse('billing:invoice_create'), {
            'sales_order': order.pk, 'invoice_number': 'BILL-INV-0001', 'subtotal': '0', 'discount_amount': '0',
            'invoice_date': '2026-08-01', 'status': 'unpaid',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
            'items-0-item_code': 'FULL-KIT', 'items-0-rate': '100000', 'items-0-discount': '0', 'items-0-total': '100000',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import Invoice
        invoice = Invoice.objects.get(invoice_number='BILL-INV-0001')
        self.assertEqual(invoice.subtotal, _Decimal('100000'))
        self.assertGreater(invoice.gst_amount, 0)
        self.assertEqual(invoice.final_amount, invoice.subtotal + invoice.gst_amount - invoice.discount_amount)


class InvoiceSubtotalRecomputeTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='inv_recalc_admin', email='invrecalc@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_subtotal_reflects_summed_line_items_after_create(self):
        order = _make_order('INVRECALC1')
        response = self.client.post(_reverse('billing:invoice_create'), {
            'sales_order': order.pk, 'invoice_number': 'RECALC-INV-0001',
            'subtotal': '0', 'discount_amount': '0',
            'invoice_date': '2026-08-01', 'status': 'unpaid',
            'items-TOTAL_FORMS': '2', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
            'items-0-item_code': 'ENGINE-OIL', 'items-0-rate': '400', 'items-0-discount': '0', 'items-0-total': '400',
            'items-1-item_code': 'BRAKE-PAD', 'items-1-rate': '600', 'items-1-discount': '0', 'items-1-total': '600',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import Invoice
        invoice = Invoice.objects.get(invoice_number='RECALC-INV-0001')
        self.assertEqual(invoice.subtotal, _Decimal('1000'))
        self.assertEqual(invoice.final_amount, invoice.subtotal + invoice.gst_amount)


class PaymentCRUDTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='pay_admin', email='payadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from billing.models import Invoice
        order = _make_order('PAY1')
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='PAY-INV-0001', subtotal=_Decimal('50000'),
            final_amount=_Decimal('50000'), invoice_date='2026-08-01',
        )
        from masters.models import ModeOfPayment
        self.mode_of_payment = ModeOfPayment.objects.create(name='PayCRUD Cash')

    def test_create_payment(self):
        response = self.client.post(_reverse('billing:payment_create'), {
            'invoice': self.invoice.pk, 'amount': '20000', 'payment_status': 'completed',
            'payment_date': '2020-01-01', 'payment_method': 'cash',
            'pay_mode': self.mode_of_payment.pk,   # mandatory in the reference
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import Payment
        self.assertTrue(Payment.objects.filter(invoice=self.invoice, amount=_Decimal('20000')).exists())

    def test_payment_method_is_mandatory(self):
        # Both halves of the reference's payment gate: payment_method (Django's
        # collapsed field) and pay_mode, which Phase 3a made mandatory to match
        # Customer Payment.before_save. Posting neither must fail the form.
        response = self.client.post(_reverse('billing:payment_create'), {
            'invoice': self.invoice.pk, 'amount': '20000', 'payment_status': 'completed', 'payment_date': '2020-01-01',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context['form'], 'payment_method', 'This field is required.')


class PaymentNamingSeriesTests(_TestCase):
    """DEVIATIONS.md: reference uses a configurable naming series
    (CUS-PAY-/SUP-PAY-); Django displayed PAY-{pk} from the auto integer
    primary key. This app only has customer-side Payment today (no
    Supplier Payment model yet), so CUS-PAY- is the only prefix in play."""

    def setUp(self):
        from billing.models import Invoice
        order = _make_order('NAMESERIES1')
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='NAMESERIES-INV-0001', subtotal=_Decimal('50000'),
            final_amount=_Decimal('50000'), invoice_date='2026-08-01',
        )

    def test_payment_number_uses_cus_pay_prefix(self):
        from billing.models import Payment
        payment = Payment.objects.create(invoice=self.invoice, amount=_Decimal('1000'), payment_status='pending')
        self.assertTrue(payment.payment_number.startswith('CUS-PAY-'))

    def test_payment_number_increments(self):
        from billing.models import Payment
        first = Payment.objects.create(invoice=self.invoice, amount=_Decimal('1000'), payment_status='pending')
        second = Payment.objects.create(invoice=self.invoice, amount=_Decimal('2000'), payment_status='pending')
        first_seq = int(first.payment_number.rsplit('-', 1)[-1])
        second_seq = int(second.payment_number.rsplit('-', 1)[-1])
        self.assertEqual(second_seq, first_seq + 1)


class JournalEntryCreateTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='je_admin', email='jeadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_balanced_entry(self):
        from datetime import date
        from masters.models import Account
        cash = Account.objects.get(name='Cash')
        sales = Account.objects.get(name='Sales')
        payload = {
            'entry_date': date.today().isoformat(), 'description': 'Test balanced entry',
            'lines-TOTAL_FORMS': '2', 'lines-INITIAL_FORMS': '0',
            'lines-MIN_NUM_FORMS': '0', 'lines-MAX_NUM_FORMS': '1000',
            'lines-0-account': cash.pk, 'lines-0-debit': '1000', 'lines-0-credit': '0',
            'lines-1-account': sales.pk, 'lines-1-debit': '0', 'lines-1-credit': '1000',
        }
        response = self.client.post(_reverse('billing:journal_entry_create'), payload)
        self.assertEqual(response.status_code, 302)
        from billing.models import JournalEntry
        self.assertTrue(JournalEntry.objects.filter(description='Test balanced entry').exists())

    def test_unbalanced_entry_is_rejected(self):
        from masters.models import Account
        cash = Account.objects.get(name='Cash')
        sales = Account.objects.get(name='Sales')
        payload = {
            'entry_date': '2020-01-01', 'description': 'Unbalanced entry',
            'lines-TOTAL_FORMS': '2', 'lines-INITIAL_FORMS': '0',
            'lines-MIN_NUM_FORMS': '0', 'lines-MAX_NUM_FORMS': '1000',
            'lines-0-account': cash.pk, 'lines-0-debit': '1000', 'lines-0-credit': '0',
            'lines-1-account': sales.pk, 'lines-1-debit': '0', 'lines-1-credit': '500',
        }
        response = self.client.post(_reverse('billing:journal_entry_create'), payload)
        self.assertEqual(response.status_code, 200)
        from billing.models import JournalEntry
        self.assertFalse(JournalEntry.objects.filter(description='Unbalanced entry').exists())


class JournalEntryApprovalGateTests(_TestCase):
    """DEVIATIONS.md: reference's Ledger Creation is Submittable and its
    before_submit script throws unless the approve checkbox is set -- a
    manual voucher cannot go live without an approval step. JournalEntry
    was a plain models.Model with no docstatus/approve at all."""

    def setUp(self):
        self.user = _User.objects.create_superuser(username='je_approve_admin', email='jeapprove@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def _make_balanced_entry(self, approve=False):
        from billing.models import JournalEntry, JournalEntryLine
        from masters.models import Account
        cash, _ = Account.objects.get_or_create(name='Cash')
        sales, _ = Account.objects.get_or_create(name='Sales')
        entry = JournalEntry.objects.create(entry_date='2026-08-01', description='Approval gate test', approve=approve)
        JournalEntryLine.objects.create(entry=entry, account=cash, debit=_Decimal('1000'))
        JournalEntryLine.objects.create(entry=entry, account=sales, credit=_Decimal('1000'))
        return entry

    def test_new_entry_starts_as_draft(self):
        from billing.models import JournalEntry
        entry = self._make_balanced_entry()
        self.assertEqual(entry.docstatus, JournalEntry.DocStatus.DRAFT)

    def test_submit_without_approve_is_rejected(self):
        entry = self._make_balanced_entry(approve=False)
        with self.assertRaises(ValueError):
            entry.submit(self.user)

    def test_submit_with_approve_succeeds(self):
        from billing.models import JournalEntry
        entry = self._make_balanced_entry(approve=True)
        entry.submit(self.user)
        entry.refresh_from_db()
        self.assertEqual(entry.docstatus, JournalEntry.DocStatus.SUBMITTED)

    def test_unapproved_draft_entry_excluded_from_general_ledger(self):
        self._make_balanced_entry(approve=False)
        response = self.client.get(_reverse('billing:general_ledger'))
        account_names = {a['name'] for a in response.context['accounts']}
        self.assertNotIn('Cash', account_names)

    def test_submitted_entry_included_in_general_ledger(self):
        entry = self._make_balanced_entry(approve=True)
        entry.submit(self.user)
        response = self.client.get(_reverse('billing:general_ledger'))
        account_names = {a['name'] for a in response.context['accounts']}
        self.assertIn('Cash', account_names)

    def test_invoice_auto_posted_entry_is_already_submitted(self):
        # System auto-postings bypass the manual-voucher approval gate --
        # they're already Submitted+approved at creation.
        from billing.models import Invoice, JournalEntry
        order = _make_order('JEAUTOSUB1')
        invoice = Invoice.objects.create(
            sales_order=order, invoice_number='JEAUTOSUB-INV-0001', subtotal=_Decimal('50000'),
            final_amount=_Decimal('50000'), invoice_date='2026-08-01',
            # allow_permission: Phase 3r derived balance_payment, so an unpaid
            # invoice is refused at submit. This test is about the auto-posting
            # bypassing the manual-voucher approval gate.
            allow_permission=True,
        )
        invoice.submit(self.user)
        entry = JournalEntry.objects.get(source_invoice=invoice)
        self.assertEqual(entry.docstatus, JournalEntry.DocStatus.SUBMITTED)
        self.assertTrue(entry.approve)


class JournalEntryTier9bFieldsTests(_TestCase):
    """Tier 9b main-nav findings: Ledger Creation's real field gaps against
    billing.JournalEntry -- ledger_name/voucher_type are mandatory Links to
    masters already built in an earlier tier (LedgerNameList/
    VoucherTypeMaster) but never wired onto JournalEntry
    (reference_erp_spec/14_Receipts.md:694-722)."""

    def test_new_fields_round_trip(self):
        from customers.models import Customer
        from masters.models import Account, LedgerNameList, Supplier, VoucherTypeMaster
        from billing.models import JournalEntry

        ledger = LedgerNameList.objects.create(ledger_name='JE9B Ledger')
        voucher_type = VoucherTypeMaster.objects.create(type_name='Journal Entry')
        supplier = Supplier.objects.create(supplier_name='JE9B Supplier')
        customer = Customer.objects.create(full_name='JE9B Customer', phone='9000000800')
        from_account = Account.objects.get(name='Cash')
        to_account = Account.objects.create(name='JE9B To Account')

        entry = JournalEntry.objects.create(
            entry_date='2026-08-01', description='Tier 9b field test',
            ledger_name=ledger, voucher_type=voucher_type, supplier=supplier, customer=customer,
            voucher_name='PINV-001', voucher_name_sales='SINV-001',
            payment_mode='bank', bank_name=to_account, is_gst=True,
            from_account=from_account, to_account=to_account,
        )
        entry.refresh_from_db()
        self.assertEqual(entry.ledger_name, ledger)
        self.assertEqual(entry.voucher_type, voucher_type)
        self.assertEqual(entry.supplier, supplier)
        self.assertEqual(entry.customer, customer)
        self.assertEqual(entry.voucher_name, 'PINV-001')
        self.assertEqual(entry.voucher_name_sales, 'SINV-001')
        self.assertEqual(entry.payment_mode, 'bank')
        self.assertEqual(entry.bank_name, to_account)
        self.assertTrue(entry.is_gst)
        self.assertEqual(entry.from_account, from_account)
        self.assertEqual(entry.to_account, to_account)


class InvoiceCancelReversesJournalEntryTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(
            username='cancel_admin', email='canceladmin@example.com', password='Test-Pass-123!'
        )
        from billing.models import Invoice
        order = _make_order('CANCELJE1')
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='CANCEL-INV-0001',
            subtotal=_Decimal('50000'), final_amount=_Decimal('50000'),
            invoice_date='2026-08-01',
            # allow_permission: this fixture is not about the outstanding-balance
            # gate. Phase 3r derived balance_payment, so an unpaid invoice is now
            # correctly refused at submit -- the manager override keeps the test
            # on its own subject.
            allow_permission=True,
        )

    def test_cancel_posts_a_reversing_journal_entry(self):
        self.invoice.submit(self.user)
        original_entry = self.invoice.journal_entry
        self.assertEqual(original_entry.total_debit, _Decimal('50000.00'))

        self.invoice.cancel(self.user)

        from billing.models import JournalEntry
        reversal = JournalEntry.objects.filter(
            reference_doctype='billing.Invoice',
            reference_docname=str(self.invoice.pk),
        ).exclude(pk=original_entry.pk).first()
        self.assertIsNotNone(reversal, 'Expected a reversing JournalEntry after cancel')
        self.assertEqual(reversal.lines.get(account__name='Accounts Receivable').credit, _Decimal('50000.00'))
        self.assertEqual(reversal.lines.get(account__name='Sales Revenue').debit, _Decimal('50000.00'))

    def test_cancel_twice_does_not_double_reverse(self):
        self.invoice.submit(self.user)
        self.invoice.cancel(self.user)
        from billing.models import JournalEntry
        count_after_first_cancel = JournalEntry.objects.filter(
            reference_doctype='billing.Invoice', reference_docname=str(self.invoice.pk),
        ).count()
        with self.assertRaises(ValueError):
            self.invoice.cancel(self.user)  # DocStatusMixin.cancel already guards non-Submitted state
        count_after_second_attempt = JournalEntry.objects.filter(
            reference_doctype='billing.Invoice', reference_docname=str(self.invoice.pk),
        ).count()
        self.assertEqual(count_after_first_cancel, count_after_second_attempt)


class PaymentReconciliationPostsJournalEntryTests(_TestCase):
    """GAP found during Tier 2 (Billing/GL) parity audit: a Payment created
    Pending and later reconciled to Completed via the bulk payment_reconciliation
    view never posted its Dr Cash-or-Bank / Cr Accounts Receivable JournalEntry,
    because Payment.save() only auto-posted for a *newly created* already-Completed
    Payment (`is_new and status == COMPLETED`), and the reconciliation view used
    QuerySet.update() which bypasses save() entirely -- so neither path could ever
    fire the GL hook for a Pending -> Completed transition. Same class of bug as
    the Invoice.cancel() GL-reversal gap fixed earlier in this audit: a payment
    the UI shows as "Completed" with no corresponding General Ledger entry."""

    def setUp(self):
        self.user = _User.objects.create_superuser(
            username='recon_admin', email='reconadmin@example.com', password='Test-Pass-123!'
        )
        self.client.force_login(self.user)
        from billing.models import Invoice
        order = _make_order('RECON1')
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='RECON-INV-0001', subtotal=_Decimal('30000'),
            final_amount=_Decimal('30000'), invoice_date='2026-08-01',
        )

    def test_reconciling_a_pending_payment_posts_journal_entry(self):
        from billing.models import Payment
        payment = Payment.objects.create(
            invoice=self.invoice, amount=_Decimal('30000'),
            payment_method=Payment.Method.CASH,
            payment_status=Payment.PaymentStatus.PENDING,
            payment_date='2026-08-01',
        )
        self.assertFalse(hasattr(payment, 'journal_entry'))

        # start/end are read from GET (they scope the page's queryset), not
        # POST -- match the view's request.GET.get('start')/('end') contract.
        url = _reverse('billing:payment_reconciliation') + '?start=2026-07-01&end=2026-12-31'
        response = self.client.post(url, {
            'reconcile': '1', 'payment_ids': [str(payment.pk)],
        })
        self.assertEqual(response.status_code, 302)

        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, Payment.PaymentStatus.COMPLETED)
        self.assertTrue(hasattr(payment, 'journal_entry'))
        entry = payment.journal_entry
        self.assertEqual(entry.lines.get(account__name='Cash').debit, _Decimal('30000.00'))
        self.assertEqual(entry.lines.get(account__name='Accounts Receivable').credit, _Decimal('30000.00'))

    def test_reconciling_twice_does_not_double_post(self):
        from billing.models import JournalEntry, Payment
        payment = Payment.objects.create(
            invoice=self.invoice, amount=_Decimal('15000'),
            payment_method=Payment.Method.CASH,
            payment_status=Payment.PaymentStatus.PENDING,
            payment_date='2026-08-01',
        )
        payment.payment_status = Payment.PaymentStatus.COMPLETED
        payment.save()
        payment.save()  # second save while already Completed must not double-post
        count = JournalEntry.objects.filter(
            reference_doctype='billing.Payment', reference_docname=str(payment.pk),
        ).count()
        self.assertEqual(count, 1)


class RefundAdvanceCreateTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='ra_admin', email='raadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.customer = _Customer.objects.create(full_name='Refund Customer', phone='9100000001')

    def test_create(self):
        response = self.client.post(_reverse('billing:refund_advance_create'), {
            'customer': self.customer.pk, 'amount': '1000', 'transaction_type': 'refund',
            'reason': 'Cancelled booking', 'status': 'pending',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import RefundAdvance
        self.assertTrue(RefundAdvance.objects.filter(customer=self.customer).exists())


class PaymentMultiInvoiceAllocationTests(_TestCase):
    """DEVIATIONS.md: reference's Customer Payment lets one receipt
    allocate across several outstanding invoices via a customer_items
    child table; billing.Payment was a single mandatory FK to exactly
    one Invoice, with no way to record one payment against multiple
    invoices or a partial allocation split across documents."""

    def setUp(self):
        self.user = _User.objects.create_superuser(username='alloc_admin', email='allocadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from billing.models import Invoice, Payment
        order1 = _make_order('ALLOC1')
        order2 = _make_order('ALLOC2')
        self.invoice1 = Invoice.objects.create(
            sales_order=order1, invoice_number='ALLOC-INV-0001', subtotal=_Decimal('20000'),
            final_amount=_Decimal('20000'), invoice_date='2026-08-01',
        )
        self.invoice2 = Invoice.objects.create(
            sales_order=order2, invoice_number='ALLOC-INV-0002', subtotal=_Decimal('15000'),
            final_amount=_Decimal('15000'), invoice_date='2026-08-01',
        )
        self.payment = Payment.objects.create(
            invoice=self.invoice1, amount=_Decimal('35000'), payment_method='cash', payment_status='pending',
        )

    def test_allocate_part_of_a_payment_to_a_second_invoice(self):
        response = self.client.post(_reverse('billing:payment_allocation_create', args=[self.payment.pk]), {
            'invoice': self.invoice2.pk, 'allocated_amount': '15000',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import PaymentAllocation
        allocation = PaymentAllocation.objects.get(payment=self.payment, invoice=self.invoice2)
        self.assertEqual(allocation.allocated_amount, _Decimal('15000'))

    def test_cannot_allocate_more_than_the_payment_total(self):
        from billing.models import PaymentAllocation
        from django.core.exceptions import ValidationError
        allocation = PaymentAllocation(payment=self.payment, invoice=self.invoice2, allocated_amount=_Decimal('40000'))
        with self.assertRaises(ValidationError):
            allocation.save()

    def test_cannot_allocate_the_primary_invoice_again(self):
        from billing.models import PaymentAllocation
        from django.core.exceptions import ValidationError
        allocation = PaymentAllocation(payment=self.payment, invoice=self.invoice1, allocated_amount=_Decimal('1000'))
        with self.assertRaises(ValidationError):
            allocation.save()

    def test_multiple_allocations_cannot_together_exceed_payment_total(self):
        from billing.models import PaymentAllocation
        from django.core.exceptions import ValidationError
        from billing.models import Invoice
        order3 = _make_order('ALLOC3')
        invoice3 = Invoice.objects.create(
            sales_order=order3, invoice_number='ALLOC-INV-0003', subtotal=_Decimal('5000'),
            final_amount=_Decimal('5000'), invoice_date='2026-08-01',
        )
        PaymentAllocation.objects.create(payment=self.payment, invoice=self.invoice2, allocated_amount=_Decimal('15000'))
        second = PaymentAllocation(payment=self.payment, invoice=invoice3, allocated_amount=_Decimal('25000'))
        with self.assertRaises(ValidationError):
            second.save()


class SupplierPaymentTests(_TestCase):
    """DEVIATIONS.md: reference's Supplier Payment doctype tracks payments
    made TO suppliers against outstanding purchase documents; nothing
    recorded or tracked what's actually been paid to a supplier at all --
    no accounts-payable ledger on the Django side."""

    def setUp(self):
        self.user = _User.objects.create_superuser(username='sp_admin', email='spadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from masters.models import Supplier, Account
        from spares.models import PurchaseInvoice
        self.supplier = Supplier.objects.create(supplier_name='SP Test Supplier')
        self.cash = Account.objects.get(name='Cash')
        self.invoice = PurchaseInvoice.objects.create(supplier=self.supplier, date='2026-08-01', grand_total=_Decimal('10000'))

    def test_create_supplier_payment_with_allocation(self):
        response = self.client.post(_reverse('billing:supplier_payment_create'), {
            'supplier': self.supplier.pk, 'payment_date': '2026-08-05', 'account': self.cash.pk, 'amount': '10000',
            'payment_type': 'cash',   # mandatory in the reference
            'allocations-TOTAL_FORMS': '1', 'allocations-INITIAL_FORMS': '0',
            'allocations-MIN_NUM_FORMS': '0', 'allocations-MAX_NUM_FORMS': '1000',
            'allocations-0-purchase_invoice': self.invoice.pk, 'allocations-0-allocated_amount': '10000',
        })
        self.assertEqual(response.status_code, 302)
        from billing.models import SupplierPayment
        payment = SupplierPayment.objects.get(supplier=self.supplier)
        self.assertTrue(payment.payment_number.startswith('SUP-PAY-'))
        self.assertEqual(payment.docstatus, SupplierPayment.DocStatus.DRAFT)
        self.assertEqual(payment.allocations.count(), 1)

    def test_submit_posts_journal_entry_and_marks_invoice_paid(self):
        from billing.models import SupplierPayment, SupplierPaymentAllocation
        payment = SupplierPayment.objects.create(
            supplier=self.supplier, payment_date='2026-08-05', account=self.cash, amount=_Decimal('10000'),
        )
        SupplierPaymentAllocation.objects.create(payment=payment, purchase_invoice=self.invoice, allocated_amount=_Decimal('10000'))

        payment.submit(self.user)
        payment.refresh_from_db()
        self.assertEqual(payment.docstatus, SupplierPayment.DocStatus.SUBMITTED)

        self.assertTrue(hasattr(payment, 'journal_entry'))
        entry = payment.journal_entry
        self.assertEqual(entry.docstatus, entry.DocStatus.SUBMITTED)
        self.assertEqual(entry.lines.get(account__name='Accounts Payable').debit, _Decimal('10000.00'))
        self.assertEqual(entry.lines.get(account__name='Cash').credit, _Decimal('10000.00'))

        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.payment_status, 'Paid')

    def test_partial_allocation_does_not_mark_invoice_paid(self):
        from billing.models import SupplierPayment, SupplierPaymentAllocation
        payment = SupplierPayment.objects.create(
            supplier=self.supplier, payment_date='2026-08-05', account=self.cash, amount=_Decimal('4000'),
        )
        SupplierPaymentAllocation.objects.create(payment=payment, purchase_invoice=self.invoice, allocated_amount=_Decimal('4000'))
        payment.submit(self.user)

        self.invoice.refresh_from_db()
        self.assertNotEqual(self.invoice.payment_status, 'Paid')

    def test_branch_field_round_trip(self):
        # Tier 9b main-nav findings: reference's Supplier Payment scopes the
        # document to a branch, same recurring gap fixed on ~20 other
        # transaction docs this pass (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md).
        from accounts.models import Branch
        from billing.models import SupplierPayment
        branch = Branch.objects.create(branch_name='SupPay9B Branch')
        payment = SupplierPayment.objects.create(
            supplier=self.supplier, branch=branch, payment_date='2026-08-05', account=self.cash, amount=_Decimal('1000'),
        )
        payment.refresh_from_db()
        self.assertEqual(payment.branch, branch)


class JournalEntryLineAccountMasterTests(_TestCase):
    """DEVIATIONS.md: JournalEntryLine.account was a free-text CharField --
    a stray typo would silently split a ledger balance across two rows
    with nothing catching it. Now a Link against masters.Account."""

    def test_account_is_a_real_master_link_not_free_text(self):
        from billing.models import JournalEntry, JournalEntryLine
        from masters.models import Account
        entry = JournalEntry.objects.create(entry_date='2026-08-01', description='Account FK test')
        cash = Account.objects.get(name='Cash')
        line = JournalEntryLine.objects.create(entry=entry, account=cash, debit=_Decimal('500'))
        line.refresh_from_db()
        self.assertEqual(line.account_id, cash.pk)
        self.assertIsInstance(line.account, Account)

    def test_account_cannot_be_deleted_while_lines_reference_it(self):
        # PROTECT on_delete -- deleting a Chart-of-Accounts row that's
        # already used in a posted ledger line must not silently orphan it.
        from django.db.models import ProtectedError
        from billing.models import JournalEntry, JournalEntryLine
        from masters.models import Account
        entry = JournalEntry.objects.create(entry_date='2026-08-01', description='Account protect test')
        temp_account = Account.objects.create(name='Temp Protect Test Account')
        JournalEntryLine.objects.create(entry=entry, account=temp_account, debit=_Decimal('500'))
        with self.assertRaises(ProtectedError):
            temp_account.delete()


class GeneralLedgerFilterTests(_TestCase):

    def setUp(self):
        self.user = _User.objects.create_superuser(username='gl_filter_admin', email='glfilter@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from billing.models import JournalEntry, JournalEntryLine
        from masters.models import Account
        cash, _ = Account.objects.get_or_create(name='Cash')
        bank, _ = Account.objects.get_or_create(name='Bank')
        self.sales, _ = Account.objects.get_or_create(name='Sales')
        # general_ledger() only counts Submitted entries (approval gate,
        # DEVIATIONS.md) -- these fixtures must be Submitted, not the
        # unapproved Draft default, or they'd never appear in the ledger.
        old = JournalEntry.objects.create(entry_date='2020-01-01', description='Old entry', reference='OLD-1', approve=True)
        JournalEntryLine.objects.create(entry=old, account=cash, debit=_Decimal('100'))
        JournalEntryLine.objects.create(entry=old, account=self.sales, credit=_Decimal('100'))
        old.submit(self.user)
        recent = JournalEntry.objects.create(entry_date='2026-08-01', description='Recent entry', reference='RECENT-1', approve=True)
        JournalEntryLine.objects.create(entry=recent, account=bank, debit=_Decimal('200'))
        JournalEntryLine.objects.create(entry=recent, account=self.sales, credit=_Decimal('200'))
        recent.submit(self.user)

    def test_date_range_filter_excludes_entries_outside_range(self):
        response = self.client.get(_reverse('billing:general_ledger'), {'from_date': '2026-01-01', 'to_date': '2026-12-31'})
        self.assertEqual(response.status_code, 200)
        account_names = {a['name'] for a in response.context['accounts']}
        self.assertIn('Bank', account_names)
        self.assertNotIn('Cash', account_names)

    def test_account_filter_shows_only_the_selected_account(self):
        response = self.client.get(_reverse('billing:general_ledger'), {'account': self.sales.pk})
        self.assertEqual(response.status_code, 200)
        account_names = {a['name'] for a in response.context['accounts']}
        self.assertEqual(account_names, {'Sales'})


class SubmitCancelPermissionDistinctFromEditTests(_TestCase):
    """DEVIATIONS.md: reference's DocPerm grants submit/cancel as
    permissions distinct from edit; every DocStatusMixin submit()/cancel()
    action in this app was previously gated only by the same 'edit' flag
    as an ordinary field edit."""

    def setUp(self):
        from accounts.models import Role, ModulePermission
        self.role = Role.objects.create(role_name='Accounts')
        # Edit is allowed, Submit is explicitly denied -- distinct flags.
        ModulePermission.objects.create(role=self.role, module='finance', can_edit=True, can_submit=False)
        self.user = _User.objects.create(username='no_submit_user', email='nosubmit@example.com', role=self.role)
        self.user.set_password('Test-Pass-123!')
        self.user.save()
        self.client.force_login(self.user)
        order = _make_order('SUBMITPERM1')
        from billing.models import Invoice
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='SUBMITPERM-INV-0001', subtotal=_Decimal('10000'),
            final_amount=_Decimal('10000'), invoice_date='2026-08-01',
        )

    def test_submit_blocked_when_can_submit_is_off_even_though_can_edit_is_on(self):
        response = self.client.post(_reverse('billing:invoice_submit', args=[self.invoice.pk]))
        self.assertEqual(response.status_code, 403)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.docstatus, self.invoice.DocStatus.DRAFT)


class IfOwnerPermissionTests(_TestCase):
    """DEVIATIONS.md: ModulePermission.if_owner was recorded on the model
    (this pass) but never wired into any permission check -- record
    ownership was handled by a separate, differently-scoped helper
    (user_owns()) not connected to require_module_action at all. Uses
    sales.VehicleSalesOrder (has a recognised owner field,
    sales_executive) rather than Invoice, which has no owner-field
    concept at all -- user_owns() correctly falls back to True for any
    model with no owner field, so if_owner has nothing to restrict there."""

    def setUp(self):
        from accounts.models import Role, ModulePermission, User
        self.role = Role.objects.create(role_name='Sales Executive')
        ModulePermission.objects.create(role=self.role, module='sales', if_owner=True)
        self.owner = User.objects.create(username='owner_user', email='owneruser@example.com', role=self.role)
        self.owner.set_password('Test-Pass-123!')
        self.owner.save()
        self.other = User.objects.create(username='other_user', email='otheruser@example.com', role=self.role)
        self.other.set_password('Test-Pass-123!')
        self.other.save()

        from customers.models import Customer
        from sales.models import VehicleSalesOrder
        customer = Customer.objects.create(full_name='If Owner Test Customer', phone='9000000700')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=_Decimal('1000'), total_amount=_Decimal('50000'),
            sales_executive=self.owner,
        )

    def test_owner_can_perform_on_their_own_order(self):
        from accounts.permissions import user_can_perform_on_object
        self.assertTrue(user_can_perform_on_object(self.owner, 'sales', 'edit', self.order))

    def test_non_owner_is_blocked_when_if_owner_is_set(self):
        from accounts.permissions import user_can_perform_on_object
        self.assertFalse(user_can_perform_on_object(self.other, 'sales', 'edit', self.order))

    def test_manager_role_bypasses_if_owner(self):
        from accounts.models import Role, User
        from accounts.permissions import user_can_perform_on_object
        manager_role = Role.objects.create(role_name='Sales Manager')
        manager = User.objects.create(username='mgr_user', email='mgruser@example.com', role=manager_role)
        self.assertTrue(
            user_can_perform_on_object(manager, 'sales', 'edit', self.order),
            'a management role must bypass if_owner, same as user_owns() already does for its other callers',
        )

    def test_if_owner_has_no_effect_on_a_model_with_no_owner_field(self):
        # Invoice has no created_by/sales_executive/service_advisor/
        # assigned_to field at all -- user_owns() falls back to True for
        # it, so if_owner correctly has nothing to restrict there.
        from accounts.models import ModulePermission
        from accounts.permissions import user_can_perform_on_object
        ModulePermission.objects.create(role=self.role, module='finance', if_owner=True)
        order2 = _make_order('IFOWNERINV1')
        from billing.models import Invoice
        invoice = Invoice.objects.create(
            sales_order=order2, invoice_number='IFOWNER-INV-0001', subtotal=_Decimal('10000'),
            final_amount=_Decimal('10000'), invoice_date='2026-08-01',
        )
        self.assertTrue(user_can_perform_on_object(self.other, 'finance', 'view', invoice))


class UserModulePermissionOverrideTests(_TestCase):
    """DEVIATIONS.md: reference's User.module_profile/block_modules are
    per-user overrides of module access independent of Role;
    ModulePermission was keyed by Role only -- every user sharing a Role
    got identical module access with no way to individually widen or
    narrow it (e.g. temporarily block one Sales Executive from billing
    without touching the whole role)."""

    def setUp(self):
        from accounts.models import Role
        # 'Accounts' role has finance access by default (no ModulePermission
        # row at all -- implicit allow).
        self.role = Role.objects.create(role_name='Accounts')
        self.user = _User.objects.create(username='override_user', email='overrideuser@example.com', role=self.role)
        self.user.set_password('Test-Pass-123!')
        self.user.save()

    def test_per_user_block_overrides_an_otherwise_allowed_role(self):
        from accounts.models import UserModulePermission
        from accounts.permissions import user_can_perform
        self.assertTrue(user_can_perform(self.user, 'finance', 'view'), 'no override yet -- role default is allow')

        UserModulePermission.objects.create(user=self.user, module='finance', can_view=False)
        self.assertFalse(
            user_can_perform(self.user, 'finance', 'view'),
            'a per-user block must override the role default, without touching the role itself',
        )

    def test_per_user_grant_overrides_a_role_level_denial(self):
        from accounts.models import ModulePermission, UserModulePermission
        from accounts.permissions import user_can_perform
        ModulePermission.objects.create(role=self.role, module='finance', can_edit=False)
        self.assertFalse(user_can_perform(self.user, 'finance', 'edit'))

        UserModulePermission.objects.create(user=self.user, module='finance', can_edit=True)
        self.assertTrue(
            user_can_perform(self.user, 'finance', 'edit'),
            'a per-user grant must take precedence over the role-level denial',
        )

    def test_override_is_scoped_to_this_user_only(self):
        from accounts.models import UserModulePermission
        from accounts.permissions import user_can_perform
        other_user = _User.objects.create(username='no_override_user', email='nooverrideuser@example.com', role=self.role)
        UserModulePermission.objects.create(user=self.user, module='finance', can_view=False)

        self.assertFalse(user_can_perform(self.user, 'finance', 'view'))
        self.assertTrue(
            user_can_perform(other_user, 'finance', 'view'),
            "another user sharing the same role must be unaffected by this user's override",
        )

    def test_blocked_at_the_actual_middleware_via_view_level_check(self):
        # user_can_perform is what @require_module_action enforces on
        # create/edit views -- confirm the block actually reaches a real
        # gated view, not just the helper function in isolation.
        from accounts.models import UserModulePermission
        UserModulePermission.objects.create(user=self.user, module='finance', can_create=False)
        self.client.force_login(self.user)
        response = self.client.get(_reverse('billing:payment_create'))
        self.assertEqual(response.status_code, 403)


class JournalEntryDisplayPermissionTests(_TestCase):
    """Uses the 'Accounts' role name (present in accounts.permissions.
    ROLE_PERMISSIONS with 'billing' namespace access) rather than an
    unrecognised role name -- an unrecognised role_name resolves to an
    empty allowed-namespaces list, so RolePermissionMiddleware would 403
    the request at the namespace level before the view-level
    @require_module_action('finance', 'view') check is ever reached,
    making the test pass for the wrong reason."""

    def setUp(self):
        from accounts.models import Role, ModulePermission
        self.role = Role.objects.create(role_name='Accounts')
        ModulePermission.objects.create(role=self.role, module='finance', can_view=False)
        self.user = _User.objects.create(username='no_finance_display', email='nofinance@example.com', role=self.role)
        self.user.set_password('Test-Pass-123!')
        self.user.save()
        self.client.force_login(self.user)
        from billing.models import JournalEntry
        self.entry = JournalEntry.objects.create(entry_date='2026-08-01', description='Blocked entry test', reference='BLOCK-1')

    def test_journal_entry_detail_blocked_when_display_permission_is_off(self):
        response = self.client.get(_reverse('billing:journal_entry_detail', args=[self.entry.pk]))
        self.assertEqual(response.status_code, 403)


class BillingDisplayPermissionAuditTests(_TestCase):
    """Covers the rest of billing's read-only views identified in the Step 5
    audit (Task 10) as exposing specific financial records with only
    @login_required -- the same gap pattern as general_ledger (fixed in
    Task 8) and journal_entry_detail (fixed above). Uses the 'Accounts'
    role (has 'billing' in ROLE_PERMISSIONS) with can_view=False on the
    'finance' ModulePermission so the namespace-level middleware lets the
    request through and only the view-level @require_module_action gate
    is under test.

    Views intentionally NOT covered here (left ungated, see task report):
      - dashboard: billing's landing page, analogous to a namespace-level
        entry point rather than a specific-record view.

    invoice_search was originally left ungated too (see prior version of
    this docstring) but a later whole-branch review flagged it as an
    inconsistent boundary with invoice_list/invoice_detail, which expose
    the same customer/amount fields -- it is now gated below.
    """

    def setUp(self):
        from accounts.models import Role, ModulePermission
        self.role = Role.objects.create(role_name='Accounts')
        ModulePermission.objects.create(role=self.role, module='finance', can_view=False)
        self.user = _User.objects.create(username='audit_no_display', email='auditnodisplay@example.com', role=self.role)
        self.user.set_password('Test-Pass-123!')
        self.user.save()
        self.client.force_login(self.user)

        order = _make_order('AUDIT1')
        self.customer = order.customer

        from billing.models import (FinanceLoan, Invoice, InsurancePolicy,
                                     JournalEntry, Payment, RefundAdvance)
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='AUDIT-INV-0001', subtotal=_Decimal('10000'),
            final_amount=_Decimal('10000'), invoice_date='2026-08-01',
            # allow_permission: this fixture is not about the outstanding-balance
            # gate. Phase 3r derived balance_payment, so an unpaid invoice is now
            # correctly refused at submit -- the manager override keeps the test
            # on its own subject.
            allow_permission=True,
        )
        Payment.objects.create(
            invoice=self.invoice, amount=_Decimal('5000'),
            payment_method=Payment.Method.CASH,
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_date='2026-08-01',
        )
        self.loan = FinanceLoan.objects.create(
            sales_order=order, bank_name='HDFC Bank', loan_amount=_Decimal('60000'),
            loan_status='active', hp_status='not_applicable',
        )
        self.policy = InsurancePolicy.objects.create(
            sales_order=order, provider_name='ICICI Lombard', policy_number='AUDIT-POL-0001',
            premium_amount=_Decimal('3500'), start_date='2026-08-01', end_date='2027-08-01',
        )
        self.refund = RefundAdvance.objects.create(
            customer=self.customer, amount=_Decimal('1000'), transaction_type='refund',
            reason='Audit test', status='pending',
        )
        self.entry = JournalEntry.objects.create(entry_date='2026-08-01', description='Audit entry', reference='AUDIT-JE-1')

    def test_invoice_list_blocked(self):
        response = self.client.get(_reverse('billing:invoice_list'))
        self.assertEqual(response.status_code, 403)

    def test_invoice_detail_blocked(self):
        response = self.client.get(_reverse('billing:invoice_detail', args=[self.invoice.pk]))
        self.assertEqual(response.status_code, 403)

    def test_payment_list_blocked(self):
        response = self.client.get(_reverse('billing:payment_list', args=[self.invoice.pk]))
        self.assertEqual(response.status_code, 403)

    def test_daily_collection_report_blocked(self):
        response = self.client.get(_reverse('billing:daily_collection_report'))
        self.assertEqual(response.status_code, 403)

    def test_loan_list_blocked(self):
        response = self.client.get(_reverse('billing:loan_list'))
        self.assertEqual(response.status_code, 403)

    def test_loan_detail_blocked(self):
        response = self.client.get(_reverse('billing:loan_detail', args=[self.loan.pk]))
        self.assertEqual(response.status_code, 403)

    def test_insurance_policy_list_blocked(self):
        response = self.client.get(_reverse('billing:insurance_policy_list'))
        self.assertEqual(response.status_code, 403)

    def test_insurance_policy_detail_blocked(self):
        response = self.client.get(_reverse('billing:insurance_policy_detail', args=[self.policy.pk]))
        self.assertEqual(response.status_code, 403)

    def test_payment_reconciliation_blocked(self):
        response = self.client.get(_reverse('billing:payment_reconciliation'))
        self.assertEqual(response.status_code, 403)

    def test_refund_advance_list_blocked(self):
        response = self.client.get(_reverse('billing:refund_advance_list'))
        self.assertEqual(response.status_code, 403)

    def test_refund_advance_detail_blocked(self):
        response = self.client.get(_reverse('billing:refund_advance_detail', args=[self.refund.pk]))
        self.assertEqual(response.status_code, 403)

    def test_journal_entry_list_blocked(self):
        response = self.client.get(_reverse('billing:journal_entry_list'))
        self.assertEqual(response.status_code, 403)

    def test_invoice_search_blocked(self):
        response = self.client.get(_reverse('billing:invoice_search'))
        self.assertEqual(response.status_code, 403)


class JournalEntryBackdatingWindowTests(_TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.gl_backdating_days = 7
        settings_.save()

    def test_rejects_an_entry_date_older_than_the_backdating_window(self):
        from datetime import date, timedelta
        from billing.forms import JournalEntryForm

        too_old = date.today() - timedelta(days=30)
        form = JournalEntryForm(data={'entry_date': too_old.isoformat(), 'description': 'Backdating test'})
        self.assertFalse(form.is_valid())
        self.assertIn('entry_date', form.errors)

    def test_accepts_an_entry_date_within_the_window(self):
        from datetime import date, timedelta
        from billing.forms import JournalEntryForm

        recent = date.today() - timedelta(days=3)
        form = JournalEntryForm(data={'entry_date': recent.isoformat(), 'description': 'Recent test'})
        form.is_valid()
        self.assertNotIn('entry_date', form.errors)


class Tier9RemainingBatch4BillingTests(TestCase):
    """Tier 9 deep-parity-walk build-out: Sales Invoice Bill/Complaint/Spares
    List child tables, attached to the existing Invoice header
    (docs/audit/TIER9_DEEP_PARITY_FINDINGS.md)."""

    def setUp(self):
        from sales.models import VehicleSalesOrder
        from customers.models import Customer
        customer = Customer.objects.create(full_name='Batch4 Billing Customer', phone='9000000040')
        order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=_Decimal('1000'), total_amount=_Decimal('50000')
        )
        self.invoice = Invoice.objects.create(
            sales_order=order, invoice_number='B4-INV-0001', subtotal=_Decimal('50000'),
            final_amount=_Decimal('50000'), invoice_date='2026-01-15',
        )

    def test_bill_detail(self):
        from billing.models import InvoiceBillDetail
        row = InvoiceBillDetail.objects.create(
            invoice=self.invoice, particulars='RTO Charges', bill_amount=_Decimal('2000'), total=_Decimal('2000')
        )
        self.assertEqual(self.invoice.bill_details.count(), 1)
        self.assertIn('RTO Charges', str(row))

    def test_complaint_detail(self):
        from billing.models import InvoiceComplaintDetail
        row = InvoiceComplaintDetail.objects.create(invoice=self.invoice, customer_complaint='Noise from engine')
        self.assertEqual(self.invoice.complaint_details.count(), 1)
        self.assertEqual(str(row), 'Noise from engine')

    def test_spares_list_item(self):
        from billing.models import InvoiceSparesListItem
        row = InvoiceSparesListItem.objects.create(invoice=self.invoice, item_name='Air Filter', qty=1, total=_Decimal('300'))
        self.assertEqual(self.invoice.spares_list_items.count(), 1)
        self.assertIn('Air Filter', str(row))
