"""Inspay Creation had a complete model and no way to reach it.

`service.InspayCreation` carried a `DocStatusMixin` lifecycle, a
`PaymentCollectionMixin` derived balance, a both-payment-fields gate in
`clean()` and a Sales Invoice raised on submit -- and no URL, no view and no
template anywhere in the application. `billing/payment_collection_views.py`
even names it in a comment as the one mixin-carrying document deliberately left
out of the Collect Payment whitelist "because it has no detail page to collect
against". Model-level parity was complete; the operator could not open it.

These tests assert reachability first and behaviour second, for the same reason
`accounts/test_fuel_screens.py` does: the behaviour was already written and
already passing while the doctype scored zero on the only measure the client
used.

They also cover the reference's post-paid supplier credit gate
(`Inspay Creation.before_submit` -> `inspay_supplier_credit_balance`, which
refuses the submit with "... is a Post Paid Insurance Supplier. Amount limit is
X, but Now the Total Amount is Y"). The unconfigured case is tested as
explicitly as the exceeded one: a missing limit row is not a zero limit, and
reading it as one would refuse every Inspay Creation on a fresh install.
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from customers.models import Customer
from masters.models import (Account, ModeOfPayment,
                            PostPaidInsuranceSupplierLimit, Supplier)
from sales.models import VehicleSalesOrder
from service.models import InspayCreation, InspayCreationItem


def _order(tag):
    customer = Customer.objects.create(full_name=f'Inspay Cust {tag}',
                                       phone=f'90000{tag:05d}')
    return VehicleSalesOrder.objects.create(
        customer=customer, booking_amount=Decimal('1000'),
        total_amount=Decimal('60000'))


class InspayScreensReachableTests(TestCase):
    """A model with no route is the defect this file exists to prevent, and it
    is invisible to a model-level suite -- service/tests.py's
    InspayCreationTests passed throughout the period the doctype was
    unreachable."""

    NO_ARGS = [
        'service:inspay_creation_list',
        'service:inspay_creation_create',
        'masters:postpaid_insurance_limit_list',
        'masters:postpaid_insurance_limit_create',
    ]
    WITH_PK = [
        'service:inspay_creation_detail',
        'service:inspay_creation_update',
        'service:inspay_creation_submit',
        'service:inspay_creation_cancel',
        'masters:postpaid_insurance_limit_update',
    ]

    def test_every_inspay_screen_has_a_url(self):
        missing = []
        for name in self.NO_ARGS:
            try:
                reverse(name)
            except NoReverseMatch:
                missing.append(name)
        for name in self.WITH_PK:
            try:
                reverse(name, args=[1])
            except NoReverseMatch:
                missing.append(name)
        self.assertEqual(missing, [], f'unreachable Inspay screens: {missing}')


class InspayCreationScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inspay1', email='ip1@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.supplier = Supplier.objects.create(supplier_name='Inspay Screen Insurer')
        self.mode = ModeOfPayment.objects.create(name='Inspay Credit')
        self.from_account = Account.objects.get(name='Cash')
        self.to_account = Account.objects.create(name='Inspay Screen Payable')
        self.order_a = _order(1)
        self.order_b = _order(2)

    def _post_data(self, **overrides):
        data = {
            'entry_date': '2026-08-01',
            'pay_type': InspayCreation.PayType.ADJUSTMENT,
            'pay_from_account': self.from_account.pk,
            'supplier': self.supplier.pk,
            'pay_mode': self.mode.pk,
            'invoice_no': 'INS-INV-900',
            'pay_to_account': self.to_account.pk,
            'transaction_charges': '0',
            'payment_status': 'unpaid',
            'items-TOTAL_FORMS': '2',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '1000',
            'items-0-sales_order': self.order_a.pk,
            'items-0-party_name': 'Inspay Cust 1',
            'items-0-vehicle_name': 'Activa',
            'items-0-vehicle_code': 'AC-1',
            'items-0-amount': '3000',
            'items-1-sales_order': self.order_b.pk,
            'items-1-party_name': 'Inspay Cust 2',
            'items-1-vehicle_name': 'Shine',
            'items-1-vehicle_code': 'SH-1',
            'items-1-amount': '2000',
        }
        data.update(overrides)
        return data

    def test_list_renders(self):
        r = self.client.get(reverse('service:inspay_creation_list'))
        self.assertEqual(r.status_code, 200)

    def test_create_renders(self):
        r = self.client.get(reverse('service:inspay_creation_create'))
        self.assertEqual(r.status_code, 200)

    def test_create_round_trip_saves_header_and_child_rows(self):
        r = self.client.post(reverse('service:inspay_creation_create'), self._post_data())
        self.assertEqual(InspayCreation.objects.count(), 1,
                         r.context['form'].errors if r.status_code == 200 else r.status_code)
        obj = InspayCreation.objects.get()
        self.assertEqual(obj.items.count(), 2)
        self.assertEqual(obj.total_amount, Decimal('5000'))
        self.assertEqual(obj.total_party, 2)
        # The reference's before_save sets pending_amount from the batch total;
        # here it is DERIVED by PaymentCollectionMixin, which is the same figure
        # while nothing has been collected yet.
        self.assertEqual(obj.pending_amount, Decimal('5000'))
        self.assertEqual(obj.docstatus, InspayCreation.DocStatus.DRAFT)
        self.assertEqual(r.status_code, 302)

    def test_detail_renders_and_shows_the_child_rows(self):
        self.client.post(reverse('service:inspay_creation_create'), self._post_data())
        obj = InspayCreation.objects.get()
        r = self.client.get(reverse('service:inspay_creation_detail', args=[obj.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Activa')
        self.assertContains(r, 'Shine')

    def test_update_renders_and_edits_a_draft(self):
        self.client.post(reverse('service:inspay_creation_create'), self._post_data())
        obj = InspayCreation.objects.get()
        r = self.client.get(reverse('service:inspay_creation_update', args=[obj.pk]))
        self.assertEqual(r.status_code, 200)

        data = self._post_data(invoice_no='INS-INV-901')
        data['items-INITIAL_FORMS'] = '2'
        rows = list(obj.items.order_by('pk'))
        for i, row in enumerate(rows):
            data[f'items-{i}-id'] = row.pk
            data[f'items-{i}-inspay'] = obj.pk
        r = self.client.post(reverse('service:inspay_creation_update', args=[obj.pk]), data)
        obj.refresh_from_db()
        self.assertEqual(obj.invoice_no, 'INS-INV-901',
                         r.context['form'].errors if r.status_code == 200 else r.status_code)

    def test_missing_pay_mode_is_a_form_error_not_a_500(self):
        """The trap this codebase has hit repeatedly: `clean()` raises keyed to
        a field the form does not declare and Django's add_error turns it into
        a ValueError -- a 500 instead of a validation message."""
        r = self.client.post(reverse('service:inspay_creation_create'),
                             self._post_data(pay_mode=''))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(InspayCreation.objects.count(), 0)
        self.assertIn('pay_mode', r.context['form'].errors)

    def test_missing_pay_type_is_a_form_error_not_a_500(self):
        r = self.client.post(reverse('service:inspay_creation_create'),
                             self._post_data(pay_type=''))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(InspayCreation.objects.count(), 0)
        self.assertIn('pay_type', r.context['form'].errors)

    def test_submit_raises_the_revenue_invoice(self):
        self.client.post(reverse('service:inspay_creation_create'), self._post_data())
        obj = InspayCreation.objects.get()
        r = self.client.post(reverse('service:inspay_creation_submit', args=[obj.pk]))
        self.assertEqual(r.status_code, 302)
        obj.refresh_from_db()
        self.assertEqual(obj.docstatus, InspayCreation.DocStatus.SUBMITTED)
        self.assertIsNotNone(obj.invoice_id)
        self.assertEqual(obj.invoice.final_amount, Decimal('5000'))

    def test_cancel_moves_a_submitted_document_to_cancelled(self):
        self.client.post(reverse('service:inspay_creation_create'), self._post_data())
        obj = InspayCreation.objects.get()
        self.client.post(reverse('service:inspay_creation_submit', args=[obj.pk]))
        self.client.post(reverse('service:inspay_creation_cancel', args=[obj.pk]))
        obj.refresh_from_db()
        self.assertEqual(obj.docstatus, InspayCreation.DocStatus.CANCELLED)


class PostPaidSupplierLimitGateTests(TestCase):
    """`Inspay Creation.before_submit` refuses a submit that would push a
    post-paid insurance supplier past its configured limit."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inspay2', email='ip2@example.com', password='Test-Pass-123!')
        self.supplier = Supplier.objects.create(supplier_name='Postpaid Insurer')
        self.mode = ModeOfPayment.objects.create(name='Inspay Limit Mode')

    def _doc(self, amount, supplier=None):
        obj = InspayCreation.objects.create(
            supplier=supplier or self.supplier, pay_mode=self.mode,
            total_amount=Decimal(amount))
        InspayCreationItem.objects.create(
            inspay=obj, sales_order=_order(int(obj.pk) + 100),
            amount=Decimal(amount))
        return obj

    def test_no_limit_row_configured_does_not_block(self):
        """An unconfigured limit is not a zero limit. Reading it as one would
        stop every Inspay Creation on day one."""
        self.assertFalse(PostPaidInsuranceSupplierLimit.objects.exists())
        doc = self._doc('500000')
        doc.submit(self.user)
        self.assertEqual(doc.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_within_the_limit_submits(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        doc = self._doc('40000')
        doc.submit(self.user)
        self.assertEqual(doc.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_over_the_limit_is_refused(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        doc = self._doc('150000')
        with self.assertRaises(ValueError) as ctx:
            doc.submit(self.user)
        self.assertIn('Post Paid Insurance Supplier', str(ctx.exception))
        self.assertIn('100000', str(ctx.exception))
        doc.refresh_from_db()
        self.assertEqual(doc.docstatus, InspayCreation.DocStatus.DRAFT)
        self.assertIsNone(doc.invoice_id)

    def test_the_limit_counts_what_the_supplier_already_owes(self):
        """One document under the limit still fails when the supplier's other
        submitted documents have already used the headroom up."""
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        first = self._doc('80000')
        first.submit(self.user)
        second = self._doc('30000')
        with self.assertRaises(ValueError):
            second.submit(self.user)

    def test_another_suppliers_exposure_does_not_count(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        other = Supplier.objects.create(supplier_name='Unrelated Insurer')
        already = self._doc('90000', supplier=other)
        already.submit(self.user)
        mine = self._doc('90000')
        mine.submit(self.user)
        self.assertEqual(mine.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_money_actually_collected_frees_up_headroom(self):
        """The exposure is derived from what has been received, not from the
        stored pending_amount -- a credit gate reading a stale figure is worse
        than no gate."""
        from django.utils import timezone

        from billing.models import Payment

        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        first = self._doc('80000')
        first.submit(self.user)
        doctype, docname = first.payment_reference
        Payment.objects.create(
            reference_doctype=doctype, reference_docname=docname,
            pay_mode=self.mode, amount=Decimal('80000'),
            payment_status=Payment.PaymentStatus.COMPLETED,
            payment_method=Payment.Method.CASH, payment_date=timezone.now())

        second = self._doc('90000')
        second.submit(self.user)
        self.assertEqual(second.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_a_cancelled_document_stops_counting_against_the_supplier(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        first = self._doc('80000')
        first.submit(self.user)
        first.cancel(self.user)
        self.assertEqual(first.postpaid_exposure(), Decimal('0'))
        second = self._doc('90000')
        second.submit(self.user)
        self.assertEqual(second.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_a_prepaid_supplier_is_not_gated_by_the_postpaid_limit(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('1000'))
        prepaid = Supplier.objects.create(supplier_name='Prepaid Insurer',
                                          is_prepaid_supplier=True)
        doc = self._doc('500000', supplier=prepaid)
        doc.submit(self.user)
        self.assertEqual(doc.docstatus, InspayCreation.DocStatus.SUBMITTED)

    def test_the_view_surfaces_the_refusal_as_a_message_not_a_crash(self):
        PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100000'))
        doc = self._doc('150000')
        self.client.force_login(self.user)
        r = self.client.post(reverse('service:inspay_creation_submit', args=[doc.pk]),
                             follow=True)
        self.assertEqual(r.status_code, 200)
        doc.refresh_from_db()
        self.assertEqual(doc.docstatus, InspayCreation.DocStatus.DRAFT)
        self.assertTrue(any('Post Paid Insurance Supplier' in str(m)
                            for m in r.context['messages']))


class PostPaidInsuranceSupplierLimitScreenTests(TestCase):
    """The limit master had no screen either, so the gate above would have been
    unconfigurable outside Django admin."""

    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inspay3', email='ip3@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_list_renders(self):
        r = self.client.get(reverse('masters:postpaid_insurance_limit_list'))
        self.assertEqual(r.status_code, 200)

    def test_create_round_trip(self):
        r = self.client.get(reverse('masters:postpaid_insurance_limit_create'))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse('masters:postpaid_insurance_limit_create'),
                             {'supplier_type': 'Post Paid', 'limit_amount': '250000'})
        self.assertEqual(PostPaidInsuranceSupplierLimit.objects.count(), 1,
                         r.context['form'].errors if r.status_code == 200 else r.status_code)
        self.assertEqual(PostPaidInsuranceSupplierLimit.objects.get().limit_amount,
                         Decimal('250000'))

    def test_update_round_trip(self):
        obj = PostPaidInsuranceSupplierLimit.objects.create(limit_amount=Decimal('100'))
        r = self.client.get(reverse('masters:postpaid_insurance_limit_update', args=[obj.pk]))
        self.assertEqual(r.status_code, 200)
        self.client.post(reverse('masters:postpaid_insurance_limit_update', args=[obj.pk]),
                         {'supplier_type': 'Post Paid', 'limit_amount': '999'})
        obj.refresh_from_db()
        self.assertEqual(obj.limit_amount, Decimal('999'))
