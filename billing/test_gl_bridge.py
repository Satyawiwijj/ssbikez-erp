"""Behaviour parity Phase 2d (2026-08-01): the gaps the Phase 2b correction exposed.

Phase 2c closed the *sales* side of the ledger. Re-reading the truncated hook
bodies showed the *purchase* side was never posted at all, and that service
revenue -- the highest-volume module -- never reached the ledger either.

| Document | Reference | Posting |
|---|---|---|
| Spares Purchase Invoice | `spares_purchase_to_purchase_invoice` | Dr Purchases / Cr Accounts Payable |
| Warranty / AMC / RSA Invoice | `*_purchase_to_purchase_invoice` | Dr Purchases / Cr Accounts Payable |
| Service Invoice | `create_service_invoice` | Dr Accounts Receivable / Cr Sales Revenue |
| Number Plate Issue | `create_payment_entry_for_number_plate_issue` | Dr Cash / Cr Sales Revenue |

Service Invoice posts directly rather than minting a `billing.Invoice` the way
Counter Sale does. The distinction is whether the document *is* an invoice:
Counter Sale is a sale document with no invoice of its own, so it needed one.
`service.ServiceInvoice` already has an invoice number, GST split, and its own
PDF, so raising a second invoice for it would double-count in every report.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from billing.models import JournalEntry
from masters.models import Supplier


def _user(s):
    return User.objects.create_user(username=f'gl_{s}', email=f'gl{s}@example.com',
                                    password='Test-Pass-123!')


def _entry(doctype, obj):
    return JournalEntry.objects.filter(reference_doctype=doctype,
                                       reference_docname=str(obj.pk)).first()


class SparesPurchaseInvoicePayableTests(TestCase):
    def _invoice(self, tag, total='5000'):
        from spares.models import PurchaseInvoice
        return PurchaseInvoice.objects.create(
            supplier=Supplier.objects.create(supplier_name=f'GL Sup {tag}'),
            date=date(2026, 8, 1), grand_total=Decimal(total), total_amount=Decimal(total),
        )

    def test_submitting_recognises_the_payable(self):
        inv = self._invoice('1')
        inv.submit(_user('sp1'))
        entry = _entry('spares.PurchaseInvoice', inv)
        self.assertIsNotNone(entry, 'a submitted purchase invoice must recognise the payable')
        self.assertEqual(entry.lines.get(account__name='Purchases').debit, Decimal('5000.00'))
        self.assertEqual(entry.lines.get(account__name='Accounts Payable').credit,
                         Decimal('5000.00'))

    def test_posting_is_idempotent(self):
        inv = self._invoice('2')
        inv.submit(_user('sp2'))
        inv.post_journal_entry()
        self.assertEqual(JournalEntry.objects.filter(
            reference_doctype='spares.PurchaseInvoice',
            reference_docname=str(inv.pk)).count(), 1)

    def test_zero_total_posts_nothing(self):
        inv = self._invoice('3', '0')
        inv.submit(_user('sp3'))
        self.assertIsNone(_entry('spares.PurchaseInvoice', inv))


class VASSupplierInvoicePayableTests(TestCase):
    def _invoice(self, tag, total='2400'):
        from vas.models import VASSupplierInvoice
        return VASSupplierInvoice.objects.create(
            supplier=Supplier.objects.create(supplier_name=f'GL VAS Sup {tag}'),
            invoice_date=date(2026, 8, 1), total_amount=Decimal(total),
        )

    def test_submitting_recognises_the_payable(self):
        inv = self._invoice('1')
        inv.submit(_user('vs1'))
        entry = _entry('vas.VASSupplierInvoice', inv)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.lines.get(account__name='Purchases').debit, Decimal('2400.00'))
        self.assertEqual(entry.lines.get(account__name='Accounts Payable').credit,
                         Decimal('2400.00'))

    def test_cancelling_reverses_the_payable(self):
        inv = self._invoice('2', '1000')
        u = _user('vs2')
        inv.submit(u)
        inv.cancel(u)
        entries = JournalEntry.objects.filter(reference_doctype='vas.VASSupplierInvoice',
                                              reference_docname=str(inv.pk))
        self.assertEqual(entries.count(), 2, 'cancel must post a reversal, not delete the original')
        net_payable = sum(
            line.credit - line.debit
            for e in entries for line in e.lines.filter(account__name='Accounts Payable')
        )
        self.assertEqual(net_payable, Decimal('0.00'))


class ServiceInvoiceRevenueTests(TestCase):
    """Service revenue never reached the ledger -- the same defect as Counter Sale,
    in the module with the most documents."""

    def _job_card(self, tag):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, Customer, VehicleStock
        from service.models import JobCard
        bm = BikeModel.objects.create(brand=f'GL{tag}', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        veh = VehicleStock.objects.create(bike_model=bm, chassis_no=f'GLCH{tag}')
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name=f'GL Svc {tag}', phone=f'95522{tag}'),
            vehicle=veh)
        return JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'adv{tag}'))

    def _invoice(self, tag, final='3200'):
        from service.models import ServiceInvoice
        return ServiceInvoice.objects.create(
            job_card=self._job_card(tag),
            invoice_number=f'GL-SI-{tag}',
            subtotal=Decimal(final), final_amount=Decimal(final),
        )

    def test_submitting_posts_service_revenue(self):
        inv = self._invoice('1')
        inv.submit(_user('si1'))
        entry = _entry('service.ServiceInvoice', inv)
        self.assertIsNotNone(entry, 'service revenue must reach the ledger')
        self.assertEqual(entry.lines.get(account__name='Accounts Receivable').debit,
                         Decimal('3200.00'))
        self.assertEqual(entry.lines.get(account__name='Sales Revenue').credit,
                         Decimal('3200.00'))

    def test_no_second_billing_invoice_is_minted(self):
        from billing.models import Invoice
        inv = self._invoice('2')
        inv.submit(_user('si2'))
        self.assertFalse(Invoice.objects.filter(invoice_number__startswith='GL-SI-').exists(),
                         'ServiceInvoice is already an invoice -- a second one would double-count')

    def test_posting_is_idempotent(self):
        inv = self._invoice('3')
        inv.submit(_user('si3'))
        inv.post_journal_entry()
        self.assertEqual(JournalEntry.objects.filter(
            reference_doctype='service.ServiceInvoice',
            reference_docname=str(inv.pk)).count(), 1)


class NumberPlateIssueReceiptTests(TestCase):
    def _issue(self, tag, charges='250', frame='400'):
        from customers.models import Customer
        from rto.models import (NumberOrderEntryCreation, NumberPlateIssue,
                                NumberReceiptEntryCreation)
        from sales.models import VehicleSalesOrder
        agent = Supplier.objects.create(supplier_name=f'GL Plate Agent {tag}')
        order = VehicleSalesOrder.objects.create(
            customer=Customer.objects.create(full_name=f'GL Plate {tag}', phone=f'95533{tag}'),
            booking_amount=Decimal('1000'), total_amount=Decimal('100000'))
        receipt = NumberReceiptEntryCreation.objects.create(
            order_entry=NumberOrderEntryCreation.objects.create(sales_order=order, agent=agent),
            agent=agent, rate=Decimal('1000'),
        )
        return NumberPlateIssue.objects.create(
            receipt_entry=receipt, issue_date=date(2026, 8, 1),
            number_plate_fitting_charges=Decimal(charges), frame_amount=Decimal(frame),
        )

    def test_submitting_posts_the_collected_amount(self):
        issue = self._issue('1')
        issue.submit(_user('np1'))
        entry = _entry('rto.NumberPlateIssue', issue)
        self.assertIsNotNone(entry)
        self.assertEqual(entry.lines.get(account__name='Cash').debit, Decimal('650.00'))
        self.assertEqual(entry.lines.get(account__name='Sales Revenue').credit,
                         Decimal('650.00'))

    def test_free_issue_posts_nothing(self):
        issue = self._issue('2', '0', '0')
        issue.submit(_user('np2'))
        self.assertIsNone(_entry('rto.NumberPlateIssue', issue))


class SalesFinanceEntryDisbursementTests(TestCase):
    """`d_amount_update` / `disbursment_amount_bank_type_update` / `dc_amount_split`.

    The reference writes each batch row's disbursement back onto the loan it
    belongs to. Django stored the batch and propagated nothing, so a financier
    could pay and the loan would still read as undisbursed.
    """

    def _entry(self, tag, amounts=('40000', '25000'), payment_type='bank'):
        from customers.models import BikeModel, Customer
        from billing.models import (FinanceLoan, SalesFinanceEntry,
                                    SalesFinanceEntryItem)
        from sales.models import VehicleSalesOrder
        entry = SalesFinanceEntry.objects.create(
            entry_date=date(2026, 8, 1), payment_type=payment_type,
            total_amount=Decimal(sum(Decimal(a) for a in amounts)),
        )
        bm = BikeModel.objects.create(brand=f'SF{tag}', model_name='M',
                                      ex_showroom_price=Decimal('90000'))
        for n, amt in enumerate(amounts):
            cust = Customer.objects.create(full_name=f'SF {tag}{n}', phone=f'95544{tag}{n}')
            so = VehicleSalesOrder.objects.create(customer=cust, booking_amount=Decimal('1000'),
                                                  total_amount=Decimal('90000'))
            loan = FinanceLoan.objects.create(
                sales_order=so, customer_name=cust, vehicle_name=bm,
                bank_name='SF Bank', loan_amount=Decimal('70000'),
            )
            SalesFinanceEntryItem.objects.create(
                entry=entry, finance_loan=loan, customer=cust, amount=Decimal(amt),
                actual_amount=Decimal(amt), disbursement_amount=Decimal(amt),
                dc_amount=Decimal('500'),
            )
        return entry

    def test_submitting_writes_the_disbursement_onto_each_loan(self):
        entry = self._entry('1')
        entry.submit(_user('sf1'))
        loans = [i.finance_loan for i in entry.items.select_related('finance_loan')]
        for loan, expected in zip(loans, [Decimal('40000'), Decimal('25000')]):
            loan.refresh_from_db()
            self.assertEqual(loan.disbursement_amount, expected)

    def test_each_row_is_marked_completed(self):
        entry = self._entry('2')
        entry.submit(_user('sf2'))
        self.assertEqual(
            {i.finance_entry_status for i in entry.items.all()}, {'completed'})

    def test_bank_disbursement_posts_the_receipt(self):
        entry = self._entry('3')
        entry.submit(_user('sf3'))
        gl = _entry('billing.SalesFinanceEntry', entry)
        self.assertIsNotNone(gl, 'a financier disbursement is money received')
        self.assertEqual(gl.lines.get(account__name='Bank').debit, Decimal('65000.00'))
        self.assertEqual(gl.lines.get(account__name='Accounts Receivable').credit,
                         Decimal('65000.00'))

    def test_cash_disbursement_debits_cash_not_bank(self):
        entry = self._entry('4', ('10000',), payment_type='cash')
        entry.submit(_user('sf4'))
        gl = _entry('billing.SalesFinanceEntry', entry)
        self.assertEqual(gl.lines.get(account__name='Cash').debit, Decimal('10000.00'))


class CustomerAdvanceApplicationTests(TestCase):
    """`add_customer_refunds` on New Vehicle Sales Invoice submit.

    A customer's pending advance should settle against the invoice raised for
    them. Django recorded advances but never applied any, so a customer could
    hold a paid advance and still show the full amount outstanding.
    """

    def _invoice(self, tag, total='90000'):
        from billing.models import Invoice
        from customers.models import Customer
        from sales.models import VehicleSalesOrder
        cust = Customer.objects.create(full_name=f'Adv {tag}', phone=f'95566{tag}')
        so = VehicleSalesOrder.objects.create(customer=cust, booking_amount=Decimal('1000'),
                                              total_amount=Decimal(total))
        return Invoice.objects.create(
            sales_order=so, invoice_number=f'ADV-{tag}', subtotal=Decimal(total),
            final_amount=Decimal(total), invoice_date=date(2026, 8, 1),
            # allow_permission: this test is not about the outstanding-balance
            # gate. Since Phase 3r derived balance_payment, an unpaid invoice
            # is correctly refused at submit, so the manager override -- the
            # reference's own escape hatch -- keeps the fixture on subject.
            allow_permission=True,
        ), cust

    def _advance(self, cust, amount, kind='advance', status='pending'):
        from billing.models import RefundAdvance
        return RefundAdvance.objects.create(
            customer=cust, transaction_type=kind, amount=Decimal(amount),
            reason='test', status=status,
        )

    def test_pending_advance_is_applied_to_the_invoice(self):
        inv, cust = self._invoice('1')
        adv = self._advance(cust, '15000')
        inv.submit(_user('adv1'))
        adv.refresh_from_db()
        self.assertEqual(adv.status, 'processed')
        self.assertEqual(adv.reference_invoice_id, inv.pk)

    def test_refund_rows_are_left_alone(self):
        inv, cust = self._invoice('2')
        ref = self._advance(cust, '5000', kind='refund')
        inv.submit(_user('adv2'))
        ref.refresh_from_db()
        self.assertEqual(ref.status, 'pending', 'a refund owed to the customer is not an advance')

    def test_an_advance_already_tied_to_another_invoice_is_not_stolen(self):
        inv_a, cust = self._invoice('3')
        inv_b, _ = self._invoice('4')
        adv = self._advance(cust, '2000')
        adv.reference_invoice = inv_b
        adv.save()
        inv_a.submit(_user('adv3'))
        adv.refresh_from_db()
        self.assertEqual(adv.reference_invoice_id, inv_b.pk)
