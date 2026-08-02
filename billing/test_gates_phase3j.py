"""Behaviour parity Phase 3j (2026-08-02): the insurance-credit gate, zero rows,
and the delivery order form.

`Service Invoice.before_submit` carries the sharpest of the remaining rules:
a job card being serviced under an insurance claim cannot be invoiced until the
insurer's credited amount has actually been recorded. Invoice it first and the
customer is billed for work the insurer was going to pay for -- and the claim,
once settled, has nothing left to settle against.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer
from masters.models import Warehouse


def _user(s):
    return User.objects.create_user(username=f'g3j_{s}', email=f'g3j{s}@example.com',
                                    password='Test-Pass-123!')


def _posted(invoice):
    from billing.models import JournalEntry
    return JournalEntry.objects.filter(reference_doctype='service.ServiceInvoice',
                                       reference_docname=str(invoice.pk)).exists()


def _job_card(tag, **kw):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3J{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3J {tag}', phone=f'95533{tag}'),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3J{tag}'))
    return JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'), **kw)


class ServiceInvoiceInsuranceCreditTests(TestCase):
    """`<job card> Based On Insurance Claim Type.. So First Enter Insurance
    Amount on Insurance Claim...`"""

    def _invoice(self, job_card, tag):
        from service.models import ServiceInvoice
        return ServiceInvoice.objects.create(
            job_card=job_card, invoice_number=f'G3J-SI-{tag}',
            subtotal=Decimal('4000'), final_amount=Decimal('4000'))

    def _claim(self, job_card, credited):
        from masters.models import Account
        from service.models import InsuranceClaim
        return InsuranceClaim.objects.create(
            job_card=job_card, claim_amount=Decimal('4000'),
            insurance_credit_amount=Decimal(credited),
            insurance_amount_credited_account=(
                Account.objects.create(name=f'G3J Ins {job_card.pk}') if credited != '0' else None),
        )

    def test_an_uncredited_insurance_claim_blocks_the_invoice(self):
        jc = _job_card('1')
        self._claim(jc, '0')
        inv = self._invoice(jc, '1')
        with self.assertRaises(ValueError) as ctx:
            inv.submit(_user('si1'))
        self.assertIn('insurance', str(ctx.exception).lower())

    def test_a_credited_claim_lets_the_invoice_through(self):
        jc = _job_card('2')
        self._claim(jc, '3500')
        inv = self._invoice(jc, '2')
        inv.submit(_user('si2'))
        self.assertTrue(_posted(inv))

    def test_a_job_card_with_no_claim_is_not_gated(self):
        """Ordinary customer-paid work has no insurer to wait for."""
        jc = _job_card('3')
        inv = self._invoice(jc, '3')
        inv.submit(_user('si3'))
        self.assertTrue(_posted(inv))

    def test_a_blocked_invoice_recognises_no_revenue(self):
        """The gate must run before the Phase 2d posting, not after it."""
        from billing.models import JournalEntry
        jc = _job_card('4')
        self._claim(jc, '0')
        inv = self._invoice(jc, '4')
        with self.assertRaises(ValueError):
            inv.submit(_user('si4'))
        self.assertFalse(JournalEntry.objects.filter(
            reference_doctype='service.ServiceInvoice',
            reference_docname=str(inv.pk)).exists())


class ZeroQuantityRowTests(TestCase):
    """`Please Remove Zero Quantity Datas` -- a zero-quantity issue row moves no
    stock and prices nothing; it is an unfinished row, not an empty one."""

    def _alteration(self, tag, quantity):
        from spares.models import (SparesIssueAlteration, SparesIssueAlterationItem,
                                   SparesItem, StockLedger)
        wh = Warehouse.objects.create(name=f'G3J WH {tag}')
        alt = SparesIssueAlteration.objects.create(godown=wh, date=date(2026, 8, 1))
        item = SparesItem.objects.create(item_name=f'G3J Spare {tag}')
        StockLedger.objects.create(item=item, warehouse=wh, quantity=Decimal('10'))
        SparesIssueAlterationItem.objects.create(alteration=alt, item=item,
                                                 quantity=Decimal(quantity))
        return alt

    def test_a_zero_quantity_row_blocks_submit(self):
        alt = self._alteration('a', '0')
        with self.assertRaises(ValueError) as ctx:
            alt.submit(_user('zq1'))
        self.assertIn('zero quantity', str(ctx.exception).lower())

    def test_a_normal_row_submits(self):
        alt = self._alteration('b', '2')
        alt.submit(_user('zq2'))
        alt.refresh_from_db()
        self.assertEqual(alt.status, 'submitted')


class DeliveryOrderFormTests(TestCase):
    """`Please Select Order Form ID` -- a delivery note with no order form
    cannot be traced back to what was sold."""

    def test_a_delivery_without_an_order_form_is_rejected(self):
        from sales.models import VehicleDelivery, VehicleSalesOrder
        so = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name='G3J Del', phone='9553301'),
            booking_amount=Decimal('1000'), total_amount=Decimal('90000'),
            delivery_date=date(2026, 9, 1))
        obj = VehicleDelivery(sales_order=so, delivery_date=date(2026, 9, 1),
                              total_amount=Decimal('90000'))
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean(exclude=['delivery_number'])
        self.assertIn('order_form', ctx.exception.message_dict)
