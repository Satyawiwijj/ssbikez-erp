"""The Collect Payment screen, end to end.

The model tests prove a payment can attach to a document. They do not prove an
operator can actually do it -- which is the distinction that produced most of
the defects found in this codebase: a capability present in the models and
reachable from nowhere.

These drive the real view: the reference's two gates, the happy path, and the
arithmetic the operator sees afterwards.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from billing.models import JournalEntry, Payment
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Account, ModeOfPayment, Supplier
from rto.models import (NumberOrderEntryCreation, NumberReceiptEntryCreation,
                        RegistrationArea)
from sales.models import VehicleSalesOrder

DOCTYPE = 'rto.NumberReceiptEntryCreation'


class CollectPaymentViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='collector', email='collector@example.com',
            password='Test-Pass-123!', role=Role.objects.create(role_name='Managing Director'))
        self.client.force_login(self.user)
        self.mode = ModeOfPayment.objects.create(name='CP Cash')
        customer = Customer.objects.create(full_name='CP Cust', phone='9876599999')
        bike = BikeModel.objects.create(
            brand='CP', model_name='CP Model', ex_showroom_price=Decimal('60000'))
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='CPCH0001')
        order = VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('60000'),
            delivery_date=date(2026, 9, 1))
        agent = Supplier.objects.create(supplier_name='CP Agent')
        oe = NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent)
        self.doc = NumberReceiptEntryCreation.objects.create(
            order_entry=oe, agent=agent, entry_date=date(2026, 8, 1),
            pay_from_account=Account.objects.get(name='Cash'), pay_mode=self.mode,
            registration_area=RegistrationArea.objects.create(name='CP Area'),
            invoice_no='CP-01', rate=Decimal('1000'))
        self.doc.refresh_from_db()
        self.total = self.doc.total

    def _url(self):
        return reverse('billing:collect_payment',
                       kwargs={'doctype': DOCTYPE, 'pk': self.doc.pk})

    def _submit(self):
        self.doc.docstatus = self.doc.DocStatus.SUBMITTED
        self.doc.save()

    def _payload(self, amount):
        return {'amount': str(amount), 'payment_method': Payment.Method.CASH,
                'pay_mode': self.mode.pk, 'payment_date': '2026-08-12T10:00'}

    # --- the reference's two gates -------------------------------------
    def test_a_draft_document_cannot_be_collected_against(self):
        response = self.client.get(self._url(), follow=True)
        self.assertContains(response, 'Submit this document')
        self.assertEqual(Payment.objects.count(), 0)

    def test_a_pending_payment_blocks_a_second_collection(self):
        self._submit()
        Payment.objects.create(
            reference_doctype=DOCTYPE, reference_docname=str(self.doc.pk),
            pay_mode=self.mode, amount=Decimal('100'),
            payment_status=Payment.PaymentStatus.PENDING,
            payment_method=Payment.Method.CASH)
        response = self.client.get(self._url(), follow=True)
        self.assertContains(response, 'still pending')

    # --- the happy path ------------------------------------------------
    def test_the_page_shows_what_is_outstanding(self):
        self._submit()
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['outstanding'], self.total)
        self.assertEqual(response.context['received'], Decimal('0'))

    def test_collecting_a_payment_records_it_and_reduces_the_balance(self):
        self._submit()
        response = self.client.post(self._url(), self._payload(400), follow=True)
        self.assertEqual(response.status_code, 200)

        payment = Payment.objects.get()
        self.assertIsNone(payment.invoice_id)
        self.assertEqual(payment.reference_doctype, DOCTYPE)
        self.assertEqual(payment.amount, Decimal('400'))
        self.assertEqual(payment.payment_status, Payment.PaymentStatus.COMPLETED)

        self.doc.refresh_from_db()
        self.assertEqual(self.doc.pending_amount, self.total - Decimal('400'))
        self.assertEqual(JournalEntry.objects.filter(source_payment=payment).count(), 1)

    def test_collecting_more_than_is_owed_is_refused(self):
        self._submit()
        response = self.client.post(self._url(), self._payload(self.total + 1))
        self.assertEqual(response.status_code, 200)   # re-rendered with the error
        self.assertContains(response, 'more than the')
        self.assertEqual(Payment.objects.count(), 0)

    def test_a_zero_payment_is_refused(self):
        self._submit()
        self.client.post(self._url(), self._payload(0))
        self.assertEqual(Payment.objects.count(), 0)

    def test_an_unsupported_doctype_is_refused(self):
        """The doctype arrives in the URL. Resolving an arbitrary string to a
        model would let a caller point this view at any table."""
        url = reverse('billing:collect_payment',
                      kwargs={'doctype': 'accounts.User', 'pk': self.user.pk})
        response = self.client.get(url, follow=True)
        self.assertContains(response, 'cannot be collected against')
        self.assertEqual(Payment.objects.count(), 0)
