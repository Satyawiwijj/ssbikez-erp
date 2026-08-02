"""
Regression tests for the highest-value sales-module bug classes found this
session: the ownership-check gaps on submit/cancel (audit rounds 1-2), the
auto-numbering race/uniqueness guarantee on order_number, and the
negative-discount business-logic gap (round 4).
"""
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from customers.models import BikeModel, Customer, VehicleStock
from sales.forms import VehicleSalesOrderForm
from sales.models import VehicleSalesOrder


def _make_customer(suffix=''):
    return Customer.objects.create(full_name=f'Test Customer{suffix}', phone=f'900000000{suffix or "0"}')


class OrderOwnershipTests(TestCase):
    """
    sales.views.order_submit/order_cancel must only allow the order's own
    sales_executive (or a manager) to act on it -- this was a real,
    fully-open gap on several sibling documents (e.g. fitting_create) found
    during the ownership-consistency audit rounds.
    """

    @classmethod
    def setUpTestData(cls):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        mgr_role, _ = Role.objects.get_or_create(role_name='Sales Manager')

        cls.owner = User.objects.create_user(
            username='owner_exec', email='owner@example.com', password='Test-Pass-123!', role=exec_role,
        )
        cls.other_exec = User.objects.create_user(
            username='other_exec', email='other@example.com', password='Test-Pass-123!', role=exec_role,
        )
        cls.manager = User.objects.create_user(
            username='sales_mgr', email='mgr@example.com', password='Test-Pass-123!', role=mgr_role,
        )
        customer = _make_customer()
        cls.order = VehicleSalesOrder.objects.create(
            customer=customer, sales_executive=cls.owner,
            booking_amount=Decimal('1000'), total_amount=Decimal('100000'),
        )

    def test_non_owner_non_manager_cannot_submit(self):
        self.client.force_login(self.other_exec)
        response = self.client.post(reverse('sales:order_submit', args=[self.order.pk]))
        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.assertEqual(self.order.docstatus, 0)

    def test_owner_can_submit(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:order_submit', args=[self.order.pk]))
        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.assertEqual(self.order.docstatus, 1)

    def test_non_manager_cannot_cancel_even_the_owner(self):
        self.client.force_login(self.owner)
        self.client.post(reverse('sales:order_submit', args=[self.order.pk]))
        response = self.client.post(reverse('sales:order_cancel', args=[self.order.pk]))
        self.assertEqual(response.status_code, 403)

    def test_manager_can_cancel_someone_elses_order(self):
        self.client.force_login(self.owner)
        self.client.post(reverse('sales:order_submit', args=[self.order.pk]))
        self.client.force_login(self.manager)
        response = self.client.post(reverse('sales:order_cancel', args=[self.order.pk]))
        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.assertEqual(self.order.docstatus, 2)


class OrderNumberUniquenessTests(TestCase):
    """
    VehicleSalesOrder.save()'s select_for_update()-guarded auto-numbering
    (the systemic 30-model race-condition fix from this session) must
    produce unique, sequential order_number values, never a collision.
    """

    def test_sequential_creates_get_unique_numbers(self):
        customer = _make_customer()
        orders = [
            VehicleSalesOrder.objects.create(
                customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('100000'),
            )
            for _ in range(5)
        ]
        numbers = [o.order_number for o in orders]
        self.assertEqual(len(numbers), len(set(numbers)), f"duplicate order_number values: {numbers}")
        for n in numbers:
            self.assertTrue(n.startswith('ORD-'))


class NegativeDiscountFormTests(TestCase):
    """VehicleSalesOrderForm.clean() must reject a negative discount_amount
    (round 4 finding: nothing enforced a floor, and the value feeds directly
    into the Profit Report's subtraction, inflating reported profit)."""

    def _base_payload(self, customer, **overrides):
        payload = {
            'customer': customer.pk,
            'booking_amount': '1000',
            # delivery_date is mandatory since Phase 3b (reference:
            # New Vehicle Sales Order.validate, "Please Select Delivery Date").
            'delivery_date': '2026-09-01',
            'total_amount': '100000',
            'discount_amount': '0',
            'sales_status': VehicleSalesOrder.SalesStatus.BOOKED,
            'payment_status': VehicleSalesOrder.PaymentStatus.UNPAID,
            # No vehicle in this fixture -- mark explicitly spares-only so
            # these tests stay focused on discount validation, not tripping
            # the unrelated vehicle-link-ambiguity check.
            'is_spares_only': True,
        }
        payload.update(overrides)
        return payload

    def test_negative_discount_is_rejected(self):
        customer = _make_customer()
        form = VehicleSalesOrderForm(data=self._base_payload(customer, discount_amount='-500'))
        self.assertFalse(form.is_valid())
        self.assertIn('discount_amount', form.errors)

    def test_zero_discount_is_accepted(self):
        customer = _make_customer('2')
        form = VehicleSalesOrderForm(data=self._base_payload(customer, discount_amount='0'))
        self.assertTrue(form.is_valid(), form.errors)

    def test_positive_discount_within_bound_is_accepted(self):
        customer = _make_customer('3')
        form = VehicleSalesOrderForm(data=self._base_payload(customer, discount_amount='5000'))
        self.assertTrue(form.is_valid(), form.errors)


def _formset_management_form(prefix, total=0):
    return {
        f'{prefix}-TOTAL_FORMS': str(total),
        f'{prefix}-INITIAL_FORMS': '0',
        f'{prefix}-MIN_NUM_FORMS': '0',
        f'{prefix}-MAX_NUM_FORMS': '1000',
    }


class SalesEnquiryCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='enq_admin', email='enqadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def _payload(self, customer, **overrides):
        payload = {'customer': customer.pk, 'status': 'open'}
        payload.update(_formset_management_form('calllogs'))
        payload.update(_formset_management_form('histories'))
        payload.update(overrides)
        return payload

    def test_create_then_detail_then_update_round_trip(self):
        customer = _make_customer('ENQ1')
        response = self.client.post(reverse('sales:enquiry_create'), self._payload(customer))
        self.assertEqual(response.status_code, 302, )
        from sales.models import SalesEnquiry
        enquiry = SalesEnquiry.objects.get(customer=customer)
        self.assertEqual(enquiry.sales_executive_id, self.user.pk)  # auto-assigned when unset

        response = self.client.get(reverse('sales:enquiry_detail', args=[enquiry.pk]))
        self.assertEqual(response.status_code, 200)

        response = self.client.get(reverse('sales:enquiry_list'))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse('sales:enquiry_update', args=[enquiry.pk]),
            self._payload(customer, status='follow_up'),
        )
        self.assertEqual(response.status_code, 302)
        enquiry.refresh_from_db()
        self.assertEqual(enquiry.status, 'follow_up')

    def test_create_without_customer_or_prospect_is_rejected(self):
        payload = {**_formset_management_form('calllogs'), **_formset_management_form('histories')}
        response = self.client.post(reverse('sales:enquiry_create'), payload)
        self.assertEqual(response.status_code, 200)
        from sales.models import SalesEnquiry
        self.assertEqual(SalesEnquiry.objects.count(), 0)


class DealerCRUDTests(TestCase):
    """The Dealer master (Phase 13 wholesale-resale sub-module) -- a plain,
    non-submittable CRUD screen with no formset."""

    def setUp(self):
        self.user = User.objects.create_superuser(username='dealer_admin', email='dealeradmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from accounts.models import Branch
        from masters.models import Warehouse
        self.branch = Branch.objects.create(branch_name='Dealer Branch')
        self.warehouse = Warehouse.objects.create(name='Dealer Warehouse')

    def test_create_list_detail_round_trip(self):
        response = self.client.post(reverse('sales:dealer_create'), {
            'dealer_name': 'Wholesale Partner A', 'mobile_number': '9800000001',
            'warehouse': self.warehouse.pk, 'branch': self.branch.pk,
            'gstin': '33AAAAA0000A1Z5',   # mandatory in the reference
        })
        self.assertEqual(response.status_code, 302)
        from sales.models import Dealer
        dealer = Dealer.objects.get(dealer_name='Wholesale Partner A')

        response = self.client.get(reverse('sales:dealer_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(dealer, response.context['dealers'])

        response = self.client.get(reverse('sales:dealer_detail', args=[dealer.pk]))
        self.assertEqual(response.status_code, 200)


class SalesTargetCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='target_admin', email='targetadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_create_then_list(self):
        response = self.client.post(reverse('sales:target_create'), {
            'sales_executive': self.user.pk, 'month': '8', 'year': '2026',
            'target_enquiries': '20', 'target_test_rides': '10', 'target_conversions': '5', 'target_revenue': '500000',
        })
        self.assertEqual(response.status_code, 302)
        from sales.models import SalesTarget
        self.assertTrue(SalesTarget.objects.filter(sales_executive=self.user, month=8, year=2026).exists())
        response = self.client.get(reverse('sales:target_list'))
        self.assertEqual(response.status_code, 200)


class ExchangeVehicleDealerCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='evd_admin', email='evdadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        from masters.models import Warehouse
        from sales.models import Dealer
        from accounts.models import Branch
        self.from_wh = Warehouse.objects.create(name='EVD From WH')
        self.to_wh = Warehouse.objects.create(name='EVD To WH')
        self.branch = Branch.objects.create(branch_name='EVD Branch')
        self.dealer = Dealer.objects.create(
            dealer_name='EVD Dealer', mobile_number='9500000001', warehouse=self.to_wh, branch=self.branch,
        )

    def test_create_with_no_item_rows_then_detail(self):
        response = self.client.post(reverse('sales:exchange_vehicle_dealer_create'), {
            'date': '2026-08-01', 'from_warehouse': self.from_wh.pk, 'to_warehouse': self.to_wh.pk,
            'dealer': self.dealer.pk, 'branch': self.branch.pk,
            'items-TOTAL_FORMS': '0', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
        })
        self.assertEqual(response.status_code, 302)
        from sales.models import ExchangeVehicleDealer
        transfer = ExchangeVehicleDealer.objects.get(dealer=self.dealer)
        response = self.client.get(reverse('sales:exchange_vehicle_dealer_detail', args=[transfer.pk]))
        self.assertEqual(response.status_code, 200)


class DeliveryCreateTests(TestCase):

    def setUp(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        self.owner = User.objects.create_user(username='del_owner', email='delowner@example.com', password='Test-Pass-123!', role=exec_role)
        self.other = User.objects.create_user(username='del_other', email='delother@example.com', password='Test-Pass-123!', role=exec_role)
        customer = _make_customer('DEL1')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, sales_executive=self.owner, booking_amount=Decimal('1000'), total_amount=Decimal('100000'),
        )
        # Delivery can only be created against a Submitted order (fixed to reject
        # Draft orders in the same session this test predates).
        self.order.submit(self.owner)
        from accounts.models import Branch
        from masters.models import OrderFormSeries
        self.order_form = OrderFormSeries.objects.create(
            order_form_no='DEL1-OF', branch=Branch.objects.create(branch_name='DEL1 Branch'))

    def _payload(self, **overrides):
        payload = {
            'sales_order': self.order.pk, 'delivery_date': '2020-01-01', 'total_amount': '50000', 'payment_status': 'unpaid',
            # Mandatory since Phase 3j (New Vehicle Delivery Note.before_save).
            'order_form': self.order_form.pk,
        }
        payload.update(_formset_management_form('delivery_items'))
        payload.update(_formset_management_form('delivery_advance'))
        payload.update(_formset_management_form('delivery_payments'))
        payload.update(overrides)
        return payload

    def test_owner_can_create_delivery(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:delivery_create'), self._payload())
        self.assertEqual(response.status_code, 302)
        from sales.models import VehicleDelivery
        self.assertTrue(VehicleDelivery.objects.filter(sales_order=self.order).exists())

    def test_non_owner_cannot_create_delivery_for_someone_elses_order(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('sales:delivery_create'), self._payload())
        self.assertEqual(response.status_code, 403)


class AppointmentCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='apt_admin', email='aptadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        customer = _make_customer('APT1')
        from sales.models import SalesEnquiry
        self.enquiry = SalesEnquiry.objects.create(customer=customer)

    def test_create(self):
        from django.utils import timezone
        import datetime
        future = (timezone.now() + datetime.timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        response = self.client.post(reverse('sales:appointment_create'), {
            'enquiry': self.enquiry.pk, 'appointment_date': future, 'status': 'scheduled',
        })
        self.assertEqual(response.status_code, 302)
        from sales.models import SalesAppointment
        self.assertTrue(SalesAppointment.objects.filter(enquiry=self.enquiry).exists())


class ExchangeVehicleCreateTests(TestCase):

    def setUp(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        self.owner = User.objects.create_user(username='exch_owner', email='exchowner@example.com', password='Test-Pass-123!', role=exec_role)
        customer = _make_customer('EXCH1')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, sales_executive=self.owner, booking_amount=Decimal('1000'), total_amount=Decimal('100000'),
        )

    def test_owner_can_create_exchange(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:exchange_create'), {
            'sales_order': self.order.pk, 'old_vehicle_model': 'Honda Activa', 'registration_no': 'KA01EX0001',
            'valuation_amount': '30000', 'payment_status': 'pending',
        })
        self.assertEqual(response.status_code, 302)
        from sales.models import ExchangeVehicle
        self.assertTrue(ExchangeVehicle.objects.filter(sales_order=self.order).exists())


class ExchangeVehicleFinanceDetailsTests(TestCase):

    def test_finance_fields_exist_and_are_saveable(self):
        from sales.models import ExchangeVehicle
        customer = _make_customer('FINEX1')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        exchange = ExchangeVehicle.objects.create(
            sales_order=order,
            finance_name='Sample Finance Co',
            finance_closing_amount=Decimal('25000'),
            balance_amount=Decimal('5000'),
        )
        exchange.refresh_from_db()
        self.assertEqual(exchange.finance_name, 'Sample Finance Co')
        self.assertEqual(exchange.finance_closing_amount, Decimal('25000'))
        self.assertEqual(exchange.balance_amount, Decimal('5000'))


class OrderAmendTests(TestCase):

    def setUp(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        mgr_role, _ = Role.objects.get_or_create(role_name='Sales Manager')
        self.owner = User.objects.create_user(username='amend_owner', email='amendowner@example.com', password='Test-Pass-123!', role=exec_role)
        self.manager = User.objects.create_user(username='amend_mgr', email='amendmgr@example.com', password='Test-Pass-123!', role=mgr_role)
        customer = _make_customer('AMEND1')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, sales_executive=self.owner, booking_amount=Decimal('1000'), total_amount=Decimal('100000'),
        )
        self.order.submit(self.owner)
        self.order.cancel(self.manager)

    def test_amend_creates_new_linked_draft(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:order_amend', args=[self.order.pk]))
        self.assertEqual(response.status_code, 302)
        from sales.models import VehicleSalesOrder as VSO
        amended = VSO.objects.filter(amended_from=self.order).first()
        self.assertIsNotNone(amended)
        self.assertEqual(amended.docstatus, 0)
        self.assertNotEqual(amended.order_number, self.order.order_number)


class EnquiryChildAddTests(TestCase):
    """calllog_add/history_add -- standalone side doors onto SalesEnquiry,
    both ownership-gated the same way enquiry_update itself is."""

    def setUp(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        self.owner = User.objects.create_user(username='cl_owner', email='clowner@example.com', password='Test-Pass-123!', role=exec_role)
        self.other = User.objects.create_user(username='cl_other', email='clother@example.com', password='Test-Pass-123!', role=exec_role)
        customer = _make_customer('CLOG1')
        from sales.models import SalesEnquiry
        self.enquiry = SalesEnquiry.objects.create(customer=customer, sales_executive=self.owner)

    def test_owner_can_add_calllog(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:calllog_add', args=[self.enquiry.pk]), {'bill_sec': '30'})
        self.assertEqual(response.status_code, 302)

    def test_other_cannot_add_calllog(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('sales:calllog_add', args=[self.enquiry.pk]), {'bill_sec': '30'})
        self.assertEqual(response.status_code, 403)

    def test_owner_can_add_history(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('sales:history_add', args=[self.enquiry.pk]), {
            'update_date': '2020-01-01', 'remarks': 'Followed up', 'status': 'Open',
        })
        self.assertEqual(response.status_code, 302)


class FeedbackCreateTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='fb_admin', email='fbadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        customer = _make_customer('FB1')
        from sales.models import SalesEnquiry
        self.enquiry = SalesEnquiry.objects.create(customer=customer)

    def test_create_with_no_item_rows(self):
        payload = {'enquiry': self.enquiry.pk}
        payload.update(_formset_management_form('feedback_items'))
        response = self.client.post(reverse('sales:feedback_create'), payload)
        self.assertEqual(response.status_code, 302)
        from sales.models import SalesFeedback
        self.assertTrue(SalesFeedback.objects.filter(enquiry=self.enquiry).exists())


class SalesOrderTotalRecomputeTests(TestCase):

    def setUp(self):
        from customers.models import Customer
        self.customer = Customer.objects.create(full_name='Order Total Customer', phone='9000000020')

    def test_total_amount_reflects_summed_line_items_after_create(self):
        from django.test import Client
        from django.urls import reverse
        from accounts.models import User

        user = User.objects.create_superuser(username='order_total_admin', email='ordertotal@example.com', password='Test-Pass-123!')
        client = Client()
        client.force_login(user)

        response = client.post(reverse('sales:order_create'), {
            'customer': self.customer.pk, 'booking_amount': '1000', 'discount_amount': '0',
            'sales_status': VehicleSalesOrder.SalesStatus.BOOKED,
            'payment_status': VehicleSalesOrder.PaymentStatus.UNPAID,
            # Mandatory since Phase 3b (New Vehicle Sales Order.validate).
            'delivery_date': '2026-09-01',
            # No vehicle in this order (helmet/accessories line items only) --
            # mark explicitly spares-only.
            'is_spares_only': True,
            'items-TOTAL_FORMS': '2', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
            'items-0-item_name': 'Helmet', 'items-0-rate': '500', 'items-0-quantity': '1', 'items-0-amount': '500',
            'items-1-item_name': 'Accessories', 'items-1-rate': '300', 'items-1-quantity': '2', 'items-1-amount': '600',
            'additional_fittings-TOTAL_FORMS': '0', 'additional_fittings-INITIAL_FORMS': '0',
            'additional_fittings-MIN_NUM_FORMS': '0', 'additional_fittings-MAX_NUM_FORMS': '1000',
            'advance_payments-TOTAL_FORMS': '0', 'advance_payments-INITIAL_FORMS': '0',
            'advance_payments-MIN_NUM_FORMS': '0', 'advance_payments-MAX_NUM_FORMS': '1000',
        })
        self.assertEqual(response.status_code, 302)

        order = VehicleSalesOrder.objects.get(customer=self.customer)
        self.assertEqual(order.total_amount, Decimal('1100'))


class VehicleDeliveryTotalRecomputeTests(TestCase):

    def test_total_amount_reflects_summed_delivery_items(self):
        from customers.models import Customer
        from sales.models import VehicleDelivery, DeliveryNoteItem

        customer = Customer.objects.create(full_name='Delivery Total Customer', phone='9000000030')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        delivery = VehicleDelivery.objects.create(sales_order=order, delivery_date='2026-08-01', total_amount=Decimal('0'))
        DeliveryNoteItem.objects.create(delivery=delivery, item_code='HELMET', rate=Decimal('500'), actual_amount=Decimal('500'))
        DeliveryNoteItem.objects.create(delivery=delivery, item_code='ACCESSORY-KIT', rate=Decimal('750'), actual_amount=Decimal('750'))

        delivery.recompute_totals()

        delivery.refresh_from_db()
        self.assertEqual(delivery.total_amount, Decimal('1250'))

    def test_total_amount_reflects_summed_delivery_items_after_create_view(self):
        from django.test import Client
        from accounts.models import User
        from customers.models import Customer
        from sales.models import VehicleDelivery

        customer = Customer.objects.create(full_name='Delivery Total View Customer', phone='9000000031')
        order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'),
            docstatus=VehicleSalesOrder.DocStatus.SUBMITTED,
        )

        user = User.objects.create_superuser(username='delivery_total_admin', email='deliverytotal@example.com', password='Test-Pass-123!')
        client = Client()
        client.force_login(user)

        from accounts.models import Branch
        from masters.models import OrderFormSeries
        order_form = OrderFormSeries.objects.create(
            order_form_no='DELTOT-OF',
            branch=Branch.objects.create(branch_name='DELTOT Branch'))
        payload = {
            'sales_order': order.pk, 'delivery_date': '2026-08-01',
            'payment_status': VehicleDelivery.PaymentStatus.UNPAID,
            # Mandatory since Phase 3j (New Vehicle Delivery Note.before_save).
            'order_form': order_form.pk,
        }
        payload.update(_formset_management_form('delivery_items', total=2))
        payload.update({
            'delivery_items-0-item_code': 'HELMET', 'delivery_items-0-warranty_rsa_amc': 'none',
            'delivery_items-0-rate': '500', 'delivery_items-0-actual_amount': '500',
            'delivery_items-1-item_code': 'ACCESSORY-KIT', 'delivery_items-1-warranty_rsa_amc': 'none',
            'delivery_items-1-rate': '750', 'delivery_items-1-actual_amount': '750',
        })
        payload.update(_formset_management_form('delivery_advance'))
        payload.update(_formset_management_form('delivery_payments'))

        response = client.post(reverse('sales:delivery_create'), payload)
        self.assertEqual(response.status_code, 302)

        delivery = VehicleDelivery.objects.get(sales_order=order)
        self.assertEqual(delivery.total_amount, Decimal('1250'))


class OrderTotalInvoicedAcrossInvoicesTests(TestCase):

    def test_sums_final_amount_across_all_non_cancelled_invoices(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder
        from billing.models import Invoice

        customer = Customer.objects.create(full_name='Multi Invoice Customer', phone='9000000040')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('80000'))
        Invoice.objects.create(sales_order=order, invoice_number='MULTI-INV-0001', subtotal=Decimal('50000'), final_amount=Decimal('50000'), invoice_date='2026-08-01')
        Invoice.objects.create(sales_order=order, invoice_number='MULTI-INV-0002', subtotal=Decimal('5000'), final_amount=Decimal('5000'), invoice_date='2026-08-05')

        self.assertEqual(order.total_invoiced_amount, Decimal('55000'))

    def test_excludes_cancelled_invoices(self):
        from customers.models import Customer
        from accounts.models import User
        from sales.models import VehicleSalesOrder
        from billing.models import Invoice

        customer = Customer.objects.create(full_name='Cancelled Invoice Customer', phone='9000000041')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        user = User.objects.create_superuser(username='cancel_invoiced_admin', email='cancelinvoiced@example.com', password='Test-Pass-123!')
        # allow_permission: Phase 3r derived balance_payment, so an unpaid invoice
        # is refused at submit. This test is about excluding cancelled invoices from
        # the order total, not about the balance gate.
        inv = Invoice.objects.create(sales_order=order, invoice_number='CANCELLED-INV-0001', subtotal=Decimal('50000'), final_amount=Decimal('50000'), invoice_date='2026-08-01', allow_permission=True)
        inv.submit(user)
        inv.cancel(user)

        self.assertEqual(order.total_invoiced_amount, Decimal('0'))

    def test_order_detail_page_lists_every_active_invoice(self):
        """order_detail's invoice table must render one row per non-cancelled
        invoice, not just order.current_invoice (the single latest one) --
        otherwise the per-invoice table under-reports what the aggregate
        total_invoiced_amount/active_invoice_count summary above it shows."""
        from django.test import Client
        from django.urls import reverse
        from accounts.models import User
        from customers.models import Customer
        from sales.models import VehicleSalesOrder
        from billing.models import Invoice

        customer = Customer.objects.create(full_name='Detail Page Multi Invoice Customer', phone='9000000042')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('80000'))
        Invoice.objects.create(sales_order=order, invoice_number='DETAIL-INV-0001', subtotal=Decimal('50000'), final_amount=Decimal('50000'), invoice_date='2026-08-01')
        Invoice.objects.create(sales_order=order, invoice_number='DETAIL-INV-0002', subtotal=Decimal('5000'), final_amount=Decimal('5000'), invoice_date='2026-08-05')

        user = User.objects.create_superuser(username='detail_multi_invoice_admin', email='detailmultiinvoice@example.com', password='Test-Pass-123!')
        client = Client()
        client.force_login(user)
        response = client.get(reverse('sales:order_detail', args=[order.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'DETAIL-INV-0001')
        self.assertContains(response, 'DETAIL-INV-0002')


class SubmittedDocumentLockedPageTests(TestCase):

    def test_editing_a_submitted_order_shows_a_working_cancel_amend_link(self):
        from django.test import Client
        from django.urls import reverse
        from accounts.models import User
        from customers.models import Customer
        from sales.models import VehicleSalesOrder

        user = User.objects.create_superuser(username='locked_doc_admin', email='lockeddoc@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='Locked Doc Customer', phone='9000000050')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        order.submit(user)

        client = Client()
        client.force_login(user)
        response = client.get(reverse('sales:order_update', args=[order.pk]))

        self.assertEqual(response.status_code, 403)
        # The old bug: a bare <h1> with no link. The fix: an actual link
        # back to the order detail page, where Cancel & Amend lives.
        self.assertContains(response, reverse('sales:order_detail', args=[order.pk]), status_code=403)
        self.assertContains(response, 'Cancel', status_code=403)


class SalesOrderGSTCategoryResyncTests(TestCase):

    def test_gst_category_resyncs_when_customer_changes(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder

        customer_a = Customer.objects.create(full_name='GST Resync Customer A', phone='9000000200', gst_category='Registered')
        customer_b = Customer.objects.create(full_name='GST Resync Customer B', phone='9000000201', gst_category='Unregistered')

        order = VehicleSalesOrder.objects.create(customer=customer_a, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        self.assertEqual(order.gst_category, 'Registered')

        order.customer = customer_b
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.gst_category, 'Unregistered')


class SalesOrderPhoneNumberSnapshotTests(TestCase):
    """DEVIATIONS.md: VehicleSalesOrder had no phone_number field at all --
    only ever available live via customer.phone, so the order kept no
    point-in-time snapshot if the customer's phone was later edited."""

    def test_phone_number_is_captured_from_customer_on_create(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder

        customer = Customer.objects.create(full_name='Phone Snapshot Customer', phone='9000000210')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        self.assertEqual(order.phone_number, '9000000210')

    def test_phone_number_snapshot_does_not_change_when_customer_phone_is_later_edited(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder

        customer = Customer.objects.create(full_name='Phone Snapshot Customer Two', phone='9000000211')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))

        customer.phone = '9000000999'
        customer.save()
        order.save()
        order.refresh_from_db()

        # A snapshot, unlike gst_category (which must always be tax-accurate),
        # deliberately does NOT resync -- it records the number at order time.
        self.assertEqual(order.phone_number, '9000000211')


class SalesOrderPerBranchEnquiryRequirednessTests(TestCase):

    def test_enquiry_required_when_branch_does_not_allow_skipping_it(self):
        from accounts.models import Branch
        from customers.models import Customer
        from sales.forms import VehicleSalesOrderForm

        branch = Branch.objects.create(branch_name='Strict Branch', allow_without_enquiry_form=False)
        customer = Customer.objects.create(full_name='Branch Enquiry Customer', phone='9000000300')

        form = VehicleSalesOrderForm(data={
            'customer': customer.pk, 'branch': branch.pk, 'booking_amount': '1000', 'discount_amount': '0',
            'total_amount': '50000',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('enquiry', form.errors)

    def test_enquiry_optional_when_branch_allows_skipping_it(self):
        from accounts.models import Branch
        from customers.models import Customer
        from sales.forms import VehicleSalesOrderForm

        branch = Branch.objects.create(branch_name='Lenient Branch', allow_without_enquiry_form=True)
        customer = Customer.objects.create(full_name='Branch Enquiry Customer 2', phone='9000000301')

        form = VehicleSalesOrderForm(data={
            'customer': customer.pk, 'branch': branch.pk, 'booking_amount': '1000', 'discount_amount': '0',
            'total_amount': '50000',
        })
        # Not asserting is_valid() True here since other required fields may
        # be missing in this minimal payload -- only assert 'enquiry' is NOT
        # in the error set specifically.
        form.is_valid()
        self.assertNotIn('enquiry', form.errors)


class SalesOrderVehicleLinkAmbiguityTests(TestCase):
    """A blank vehicle link used to be ambiguous: "intentionally a
    spares-only order" and "vehicle order missing its stock link by
    mistake" looked identical in the data, distinguished only by a help-text
    hint nobody had to actually confirm."""

    def _payload(self, customer, **overrides):
        payload = {
            'customer': customer.pk, 'booking_amount': '1000', 'total_amount': '100000',
            'discount_amount': '0', 'sales_status': VehicleSalesOrder.SalesStatus.BOOKED,
            'payment_status': VehicleSalesOrder.PaymentStatus.UNPAID,
            # Mandatory since Phase 3b (New Vehicle Sales Order.validate).
            'delivery_date': '2026-09-01',
        }
        payload.update(overrides)
        return payload

    def test_blank_vehicle_without_spares_only_flag_is_rejected(self):
        customer = _make_customer('vla1')
        form = VehicleSalesOrderForm(data=self._payload(customer))
        self.assertFalse(form.is_valid())
        self.assertIn('is_spares_only', form.errors)

    def test_blank_vehicle_with_spares_only_flag_is_accepted(self):
        customer = _make_customer('vla2')
        form = VehicleSalesOrderForm(data=self._payload(customer, is_spares_only=True))
        self.assertTrue(form.is_valid(), form.errors)

    def test_a_real_vehicle_link_does_not_require_the_flag(self):
        from customers.models import BikeModel, VehicleStock
        bike_model = BikeModel.objects.create(brand='VLA Brand', model_name='VLA Model', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='VLACH001')
        customer = _make_customer('vla3')
        form = VehicleSalesOrderForm(data=self._payload(customer, vehicle=vehicle.pk))
        self.assertTrue(form.is_valid(), form.errors)


class SalesOrderCustomerPriceCrossCheckTests(TestCase):
    """VehicleSalesOrderForm.total_amount used to be a free-typed decimal
    with zero validation against masters.CustomerPrice, even when an
    approved price list entry existed for the vehicle's model -- a control
    gap on every single New Vehicle Sales Order."""

    def _payload(self, customer, vehicle, **overrides):
        payload = {
            'customer': customer.pk, 'vehicle': vehicle.pk, 'booking_amount': '1000',
            'discount_amount': '0', 'sales_status': VehicleSalesOrder.SalesStatus.BOOKED,
            'payment_status': VehicleSalesOrder.PaymentStatus.UNPAID,
            # Mandatory since Phase 3b (New Vehicle Sales Order.validate).
            'delivery_date': '2026-09-01',
        }
        payload.update(overrides)
        return payload

    def test_price_matching_the_approved_list_is_accepted(self):
        from masters.models import CustomerPrice
        bike_model = BikeModel.objects.create(brand='CPX Brand', model_name='CPX Model 1', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='CPXCH001')
        CustomerPrice.objects.create(model_code=bike_model, total=Decimal('95000'))
        customer = _make_customer('cpx1')
        form = VehicleSalesOrderForm(data=self._payload(customer, vehicle, total_amount='95000'))
        self.assertTrue(form.is_valid(), form.errors)

    def test_price_not_matching_any_approved_list_entry_is_rejected(self):
        from masters.models import CustomerPrice
        bike_model = BikeModel.objects.create(brand='CPX Brand', model_name='CPX Model 2', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='CPXCH002')
        CustomerPrice.objects.create(model_code=bike_model, total=Decimal('95000'))
        customer = _make_customer('cpx2')
        form = VehicleSalesOrderForm(data=self._payload(customer, vehicle, total_amount='87000'))
        self.assertFalse(form.is_valid())
        self.assertIn('total_amount', form.errors)

    def test_disabled_price_entries_are_ignored(self):
        from masters.models import CustomerPrice
        bike_model = BikeModel.objects.create(brand='CPX Brand', model_name='CPX Model 3', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='CPXCH003')
        CustomerPrice.objects.create(model_code=bike_model, total=Decimal('95000'), disable=True)
        customer = _make_customer('cpx3')
        # No active price list entry -> free-typed price is still allowed.
        form = VehicleSalesOrderForm(data=self._payload(customer, vehicle, total_amount='87000'))
        self.assertTrue(form.is_valid(), form.errors)

    def test_model_with_no_price_list_entry_allows_any_price(self):
        bike_model = BikeModel.objects.create(brand='CPX Brand', model_name='CPX Model 4', ex_showroom_price=Decimal('90000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='CPXCH004')
        customer = _make_customer('cpx4')
        form = VehicleSalesOrderForm(data=self._payload(customer, vehicle, total_amount='123456'))
        self.assertTrue(form.is_valid(), form.errors)


class FittingOutWorkTests(TestCase):
    """Tier 9 deep-parity-walk build-out: 'Fitting Out Work' -- new-vehicle
    pre-delivery fitting work sent to an external supplier, distinct from
    service.OutworkEntry (job-card repair outwork). docs/audit/
    TIER9_DEEP_PARITY_FINDINGS.md."""

    def setUp(self):
        from masters.models import Supplier
        from sales.models import VehicleAllotment
        self.user = User.objects.create_superuser(username='fow_admin', email='fowadmin@example.com', password='Test-Pass-123!')
        self.bike_model = BikeModel.objects.create(brand='FOW Brand', model_name='FOW Model', ex_showroom_price=Decimal('80000'))
        self.vehicle = VehicleStock.objects.create(bike_model=self.bike_model, chassis_no='FOWCH0001')
        customer = _make_customer('fow')
        self.order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('80000'), vehicle=self.vehicle,
        )
        self.allotment = VehicleAllotment.objects.create(sales_order=self.order, vehicle=self.vehicle)
        self.supplier = Supplier.objects.create(supplier_name='FOW Fitting Vendor')

    def test_create_with_items_and_submit(self):
        from sales.models import FittingOutWork, FittingOutWorkItem
        work = FittingOutWork.objects.create(
            posting_date='2026-01-10', sales_order=self.order, outwork_to=self.supplier,
            vehicle=self.bike_model, vehicle_allotment=self.allotment, expected_in='2026-01-15',
        )
        item = FittingOutWorkItem.objects.create(
            fitting_out_work=work, item_code=self.bike_model, item_name='Alloy Wheel', qty=Decimal('2')
        )
        self.assertEqual(work.items.count(), 1)
        self.assertEqual(item.qty, Decimal('2'))
        work.submit(self.user)
        self.assertEqual(work.docstatus, FittingOutWork.DocStatus.SUBMITTED)


class OutworkEntryIssueMasterTests(TestCase):

    def test_create(self):
        from masters.models import OutworkEntryIssueMaster
        obj = OutworkEntryIssueMaster.objects.create(
            work_name='Chrome Plating', actual_amount=Decimal('500'), gst_percentage=Decimal('18')
        )
        self.assertEqual(str(obj), 'Chrome Plating')
        self.assertFalse(obj.disabled)


class ExchangeSalesTests(TestCase):

    def test_create(self):
        from sales.models import ExchangeSales
        customer = _make_customer('exsales')
        obj = ExchangeSales.objects.create(
            date='2026-01-10', party_name=customer, exchange_no='EX-001',
            engine_no='EXEN0001', frame_no='EXFR0001',
        )
        self.assertEqual(obj.party_name, customer)
        self.assertEqual(obj.exchange_no, 'EX-001')


class VehicleFittingsTests(TestCase):
    """Tier 9b main-nav findings: 'Vehicle Fittings' -- a per-sale fitting-
    installation record, distinct from masters.VehicleFittingSpares (the
    per-model catalog). docs/audit/TIER9B_MAIN_NAV_FINDINGS.md."""

    def test_create_with_items(self):
        from accounts.models import Branch
        from masters.models import OrderFormSeries, Warehouse, Rack, Bin
        from sales.models import VehicleFittings, VehicleFittingsItem
        branch = Branch.objects.create(branch_name='Fittings Branch')
        order_form = OrderFormSeries.objects.create(order_form_no='VF-ORD-0001', branch=branch)
        warehouse = Warehouse.objects.create(name='Fittings Warehouse')
        rack = Rack.objects.create(name='F1', warehouse=warehouse)
        bin_ = Bin.objects.create(name='B1', rack=rack)
        bike_model = BikeModel.objects.create(brand='VF Brand', model_name='VF Model', ex_showroom_price=Decimal('70000'))
        customer = _make_customer('vf')
        fitting = VehicleFittings.objects.create(
            order_form=order_form, date='2026-01-10', warehouse=warehouse,
            vehicle_name=bike_model, customer=customer, battery_series_number='BAT-001',
        )
        item = VehicleFittingsItem.objects.create(
            fitting=fitting, item_code=bike_model, item_name='Alloy Wheel', quantity=2,
            rack=rack, bin=bin_, rate=Decimal('500'),
        )
        self.assertEqual(item.amount, Decimal('1000'))
        self.assertEqual(fitting.items.count(), 1)


class VehicleDeliveryTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: New Vehicle Delivery Note's real field
    gaps against sales.VehicleDelivery (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from accounts.models import Branch
        from masters.models import OrderFormSeries, Warehouse, Account
        from sales.models import VehicleDelivery
        customer = _make_customer('vdt9b')
        bike_model = BikeModel.objects.create(brand='VDT9B', model_name='VDT9B Model', ex_showroom_price=Decimal('60000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='VDT9BCH0001')
        order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('60000'), vehicle=vehicle,
        )
        branch = Branch.objects.create(branch_name='VDT9B Branch')
        order_form = OrderFormSeries.objects.create(order_form_no='VDT9B-ORD-0001', branch=branch)
        warehouse = Warehouse.objects.create(name='VDT9B Warehouse')
        account = Account.objects.create(name='VDT9B Account')
        delivery = VehicleDelivery.objects.create(
            sales_order=order, delivery_date='2026-01-15', order_form=order_form,
            vehicle_color='Red', warehouse=warehouse, gst_category='Registered Regular',
            payment_type='bank', to_account=account, ref_no='REF-001', ref_date='2026-01-14',
            has_vehicle_exchange=True, finance_closing='yes', exchange_amount=Decimal('5000'),
            special_helmet=True, helmet_price=Decimal('500'),
            is_fitting=True, number_plate_amount=Decimal('200'),
        )
        delivery.refresh_from_db()
        self.assertEqual(delivery.vehicle_color, 'Red')
        self.assertEqual(delivery.warehouse, warehouse)
        self.assertEqual(delivery.to_account, account)
        self.assertTrue(delivery.has_vehicle_exchange)
        self.assertEqual(delivery.exchange_amount, Decimal('5000'))
        self.assertTrue(delivery.special_helmet)
        self.assertTrue(delivery.is_fitting)


class ExchangeVehicleTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: Exchange Vehicle Master's real field gaps
    against sales.ExchangeVehicle (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from accounts.models import Branch
        from masters.models import OrderFormSeries
        from sales.models import ExchangeVehicle
        customer = _make_customer('exvt9b')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        branch = Branch.objects.create(branch_name='ExVeh9B Branch')
        order_form = OrderFormSeries.objects.create(order_form_no='EXVT9B-ORD-0001', branch=branch)
        exchange = ExchangeVehicle.objects.create(
            sales_order=order, order_form=order_form, branch=branch,
            transfer_to='dealer', dealer_name=customer, has_insurance=True,
            rc_book_number='RC-9B-001', noc='yes', to_received='yes', insurance_received='no',
            remarks='Test remark',
        )
        exchange.refresh_from_db()
        self.assertEqual(exchange.order_form, order_form)
        self.assertEqual(exchange.branch, branch)
        self.assertEqual(exchange.transfer_to, 'dealer')
        self.assertTrue(exchange.has_insurance)
        self.assertEqual(exchange.noc, 'yes')
        self.assertEqual(exchange.remarks, 'Test remark')


class SalesEnquiryStatusHistoryTests(TestCase):
    """Tier 9b main-nav findings: Sales Enquiry Form's 'sales_enquiry_status'
    Link + 'historys' child table gap against sales.SalesEnquiry, mirroring
    the same pattern already built for ServiceEnquiry
    (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_status_master_auto_synced_on_save(self):
        from masters.models import EnquiryStatusMaster
        from sales.models import SalesEnquiry
        customer = _make_customer('senqst1')
        enquiry = SalesEnquiry.objects.create(customer=customer)
        enquiry.refresh_from_db()
        self.assertIsNotNone(enquiry.status_master)
        self.assertEqual(enquiry.status_master.status_name, enquiry.get_status_display())
        self.assertEqual(EnquiryStatusMaster.objects.filter(status_name='Open').count(), 1)

    def test_status_change_logs_history(self):
        from sales.models import SalesEnquiry, SalesEnquiryStatusHistory
        customer = _make_customer('senqst2')
        enquiry = SalesEnquiry.objects.create(customer=customer)
        self.assertEqual(enquiry.status_history.count(), 0)

        enquiry.status = SalesEnquiry.Status.CONVERTED
        enquiry.save()

        self.assertEqual(enquiry.status_history.count(), 1)
        history = enquiry.status_history.first()
        self.assertEqual(history.old_status, SalesEnquiry.Status.OPEN)
        self.assertEqual(history.new_status, SalesEnquiry.Status.CONVERTED)

    def test_no_history_logged_when_status_unchanged(self):
        from sales.models import SalesEnquiry
        customer = _make_customer('senqst3')
        enquiry = SalesEnquiry.objects.create(customer=customer)
        enquiry.remarks = 'unrelated update'
        enquiry.save()
        self.assertEqual(enquiry.status_history.count(), 0)


class VehicleAllotmentTier9bFieldsTests(TestCase):
    """Tier 9b main-nav findings: Vehicle Allotment's real field gaps
    against sales.VehicleAllotment -- DocStatusMixin conversion +
    order_form/customer/service_book_no
    (reference_erp_spec/18_Sales_Form.md:3194-3214,
    docs/audit/TIER9B_MAIN_NAV_FINDINGS.md)."""

    def test_new_fields_round_trip(self):
        from accounts.models import Branch
        from masters.models import OrderFormSeries
        from sales.models import VehicleAllotment

        customer = _make_customer('valt9b')
        bike_model = BikeModel.objects.create(brand='VALT9B Brand', model_name='VALT9B Model', ex_showroom_price=Decimal('75000'))
        vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='VALT9BCH001')
        order = VehicleSalesOrder.objects.create(
            customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('75000'), vehicle=vehicle,
        )
        branch = Branch.objects.create(branch_name='VALT9B Branch')
        order_form = OrderFormSeries.objects.create(order_form_no='VALT9B-ORD-0001', branch=branch)

        allotment = VehicleAllotment.objects.create(
            sales_order=order, vehicle=vehicle, order_form=order_form, customer=customer,
            service_book_no='SVCBOOK-9B-001',
        )
        allotment.refresh_from_db()
        self.assertEqual(allotment.order_form, order_form)
        self.assertEqual(allotment.customer, customer)
        self.assertEqual(allotment.service_book_no, 'SVCBOOK-9B-001')
        self.assertEqual(allotment.docstatus, allotment.DocStatus.DRAFT)
