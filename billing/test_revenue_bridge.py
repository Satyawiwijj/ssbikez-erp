"""
Behaviour parity Phase 2c (2026-08-01): recognise revenue for the documents
that move stock/money without ever reaching the ledger.

The reference bridges its custom doctypes into ERPNext accounting by calling a
`*_sales_invoice` server method on submit. Django already does this for VAS
packages (`vas._create_vas_invoice`) and used-vehicle purchases, but not for
Counter Sale, Vehicle Fittings, Inspay Creation or Regpay Creation.

Counter Sale was the consequential one: stock left the godown via the existing
StockLedger signal, but no revenue was ever recognised, so inventory and
revenue disagreed by the value of counter trade.

Product decision (2026-08-01): `Invoice.sales_order` becomes nullable so these
documents create a real Invoice, keeping ONE revenue path rather than a second
JournalEntry-only path that would be invisible to invoice-based reports.

NOTE ON VERIFICATION: the intent was to confirm the posted values against the
live reference first. That turned out to be impossible -- the reference server
is a schema-only instance (0 Counter Sales, 0 Sales Invoices, 0 Job Cards), so
there is nothing to observe. These tests therefore encode the reference's
documented behaviour plus the in-repo `_create_vas_invoice` pattern, which is
the closest proven precedent.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import Branch, User
from billing.models import Invoice
from customers.models import Customer
from masters.models import Warehouse


def _user(s):
    return User.objects.create_user(username=f'rb_{s}', email=f'rb{s}@example.com',
                                    password='Test-Pass-123!')


class InvoiceSourceTests(TestCase):
    """Invoice may now hang off a sales order OR a direct customer, but not neither."""

    def test_invoice_without_sales_order_or_customer_is_rejected(self):
        inv = Invoice(invoice_number='RB-0', subtotal=Decimal('100'),
                      final_amount=Decimal('100'), invoice_date=date(2026, 8, 1))
        with self.assertRaises(ValidationError):
            inv.clean()

    def test_invoice_with_only_a_customer_is_allowed(self):
        c = Customer.objects.create(full_name='RB Cust', phone='9550001')
        inv = Invoice(customer=c, invoice_number='RB-1', subtotal=Decimal('100'),
                      final_amount=Decimal('100'), invoice_date=date(2026, 8, 1))
        inv.clean()          # must not raise
        inv.save()
        self.assertIsNone(inv.sales_order_id)
        self.assertEqual(inv.effective_customer, c)

    def test_effective_customer_prefers_direct_then_falls_back_to_order(self):
        from sales.models import VehicleSalesOrder
        c = Customer.objects.create(full_name='RB Order Cust', phone='9550002')
        so = VehicleSalesOrder.objects.create(customer=c, booking_amount=Decimal('1000'),
                                              total_amount=Decimal('70000'))
        inv = Invoice.objects.create(sales_order=so, invoice_number='RB-2',
                                     subtotal=Decimal('100'), final_amount=Decimal('100'),
                                     invoice_date=date(2026, 8, 1))
        self.assertEqual(inv.effective_customer, c)


class CounterSaleRevenueTests(TestCase):
    """The headline gap: counter trade moved stock but never hit the ledger."""

    def _sale(self, tag, amount='400'):
        from spares.models import CounterSale
        return CounterSale.objects.create(
            godown=Warehouse.objects.create(name=f'RB WH {tag}'),
            date=date(2026, 8, 1), total_qty=Decimal('2'),
            total_amount=Decimal(amount), customer='Walk-in Ravi',
        )

    def test_submitting_a_counter_sale_creates_an_invoice(self):
        sale = self._sale('1')
        self.assertIsNone(sale.invoice_id)
        sale.submit(_user('cs1'))
        sale.refresh_from_db()
        self.assertIsNotNone(sale.invoice_id, 'counter sale must recognise revenue on submit')
        self.assertEqual(sale.invoice.final_amount, Decimal('400'))

    def test_revenue_reaches_the_general_ledger(self):
        sale = self._sale('2', '750')
        sale.submit(_user('cs2'))
        sale.refresh_from_db()
        entry = sale.invoice.journal_entry
        self.assertEqual(entry.lines.get(account__name='Accounts Receivable').debit,
                         Decimal('750.00'))
        self.assertEqual(entry.lines.get(account__name='Sales Revenue').credit,
                         Decimal('750.00'))

    def test_resubmitting_does_not_double_post(self):
        sale = self._sale('3')
        u = _user('cs3')
        sale.submit(u)
        sale.refresh_from_db()
        first = sale.invoice_id
        # a second save must not mint a second invoice
        sale.save()
        sale.refresh_from_db()
        self.assertEqual(sale.invoice_id, first)
        self.assertEqual(Invoice.objects.filter(invoice_number__startswith='CS-INV-').count(), 1)

    def test_zero_quantity_sale_still_blocked_before_any_posting(self):
        from spares.models import CounterSale
        sale = CounterSale.objects.create(
            godown=Warehouse.objects.create(name='RB WH Z'),
            date=date(2026, 8, 1), total_qty=Decimal('0'), total_amount=Decimal('0'),
        )
        with self.assertRaises(ValueError):
            sale.submit(_user('cs4'))
        sale.refresh_from_db()
        self.assertIsNone(sale.invoice_id, 'a rejected sale must not post revenue')


class OtherRevenueBridgeTests(TestCase):
    def _order_form(self, tag):
        from masters.models import OrderFormSeries
        return OrderFormSeries.objects.create(
            order_form_no=f'RB-ORD-{tag}',
            branch=Branch.objects.create(branch_name=f'RB B {tag}'))

    def test_vehicle_fittings_posts_revenue_on_submit(self):
        from customers.models import BikeModel
        from sales.models import VehicleFittings
        f = VehicleFittings.objects.create(
            order_form=self._order_form('1'), date=date(2026, 8, 1),
            warehouse=Warehouse.objects.create(name='RB FWH'),
            vehicle_name=BikeModel.objects.create(brand='RB', model_name='F',
                                                  ex_showroom_price=Decimal('80000')),
            customer=Customer.objects.create(full_name='RB Fit', phone='9550010'),
            total_amount=Decimal('1500'),
        )
        f.submit(_user('vf'))
        f.refresh_from_db()
        self.assertIsNotNone(f.invoice_id)
        self.assertEqual(f.invoice.final_amount, Decimal('1500'))

    def test_regpay_creation_posts_revenue_on_submit(self):
        from masters.models import Supplier
        from rto.models import RegpayCreation
        r = RegpayCreation.objects.create(
            supplier=Supplier.objects.create(supplier_name='RB RTO Agent'),
            total_amount=Decimal('900'),
        )
        r.submit(_user('rp'))
        r.refresh_from_db()
        self.assertIsNotNone(r.invoice_id)
        self.assertEqual(r.invoice.final_amount, Decimal('900'))

    def test_inspay_creation_posts_revenue_on_submit(self):
        from masters.models import Supplier
        from service.models import InspayCreation
        i = InspayCreation.objects.create(
            supplier=Supplier.objects.create(supplier_name='RB Ins Agent'),
            total_amount=Decimal('1200'),
        )
        i.submit(_user('ip'))
        i.refresh_from_db()
        self.assertIsNotNone(i.invoice_id)
        self.assertEqual(i.invoice.final_amount, Decimal('1200'))


class ExchangeVehicleSettlementTests(TestCase):
    """The 5th gap. Not revenue -- a non-cash settlement.

    The reference calls `make_payment_entry_for_exchange_amount`, which in
    ERPNext credits Accounts Receivable. The debit side cannot be Cash/Bank
    here: no money moves. The dealership takes a vehicle into stock instead,
    so the honest entry is Dr Used Vehicle Inventory / Cr Accounts Receivable.
    Recorded as a Deviation-with-reason rather than a literal Payment Entry.
    """

    def _exchange(self, tag, amount='25000'):
        from sales.models import ExchangeVehicle, VehicleSalesOrder
        c = Customer.objects.create(full_name=f'RB Ex {tag}', phone=f'95511{tag}')
        so = VehicleSalesOrder.objects.create(customer=c, booking_amount=Decimal('1000'),
                                              total_amount=Decimal('90000'))
        return ExchangeVehicle.objects.create(sales_order=so, vehicle_amount=Decimal(amount),
                                              old_vehicle_model='RB Old')

    def test_submitting_posts_the_settlement_to_the_ledger(self):
        ex = self._exchange('1')
        ex.submit(_user('ex1'))
        entry = ex.settlement_entry
        self.assertIsNotNone(entry)
        self.assertEqual(entry.lines.get(account__name='Used Vehicle Inventory').debit,
                         Decimal('25000.00'))
        self.assertEqual(entry.lines.get(account__name='Accounts Receivable').credit,
                         Decimal('25000.00'))

    def test_settlement_is_idempotent(self):
        from billing.models import JournalEntry
        ex = self._exchange('2')
        ex.submit(_user('ex2'))
        ex.post_exchange_settlement()
        self.assertEqual(JournalEntry.objects.filter(
            reference_doctype='sales.ExchangeVehicle',
            reference_docname=str(ex.pk)).count(), 1)

    def test_zero_exchange_amount_posts_nothing(self):
        ex = self._exchange('3', '0')
        ex.submit(_user('ex3'))
        self.assertIsNone(ex.settlement_entry)
