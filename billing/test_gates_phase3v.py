"""Behaviour parity Phase 3v (2026-08-02): the used-vehicle finance disbursement.

Phase 2d gave `billing.SalesFinanceEntry` its disbursement propagation and its
ledger posting. The used-vehicle twin got neither, and
`UsedVehicleSalesFinanceEntryItem` did not even carry the fields to hold it --
only `amount`, where the new-vehicle child has `actual_amount`,
`disbursement_amount`, `dc_amount` and `finance_entry_status`.

So a financier could pay out against a used-vehicle sale and nothing recorded
it: the loan still read as undisbursed and the money never reached the ledger.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from billing.models import JournalEntry
from customers.models import Customer


def _user(s):
    return User.objects.create_user(username=f'g3v_{s}', email=f'g3v{s}@example.com',
                                    password='Test-Pass-123!')


def _loan(tag, loan='70000', balance='70000'):
    from used_vehicles.models import (ManufacturingCompany, UsedVehicleFinanceLoan,
                                      UsedVehicleModel, UsedVehicleRegisterNo,
                                      UsedVehicleSale, UsedVehicleSubGroup)
    model = UsedVehicleModel.objects.create(
        code=f'G3V-UV-{tag}', used_vehicle_name=f'G3V Model {tag}',
        manufacturer=ManufacturingCompany.objects.create(name=f'G3V Mfr {tag}'),
        sub_group=UsedVehicleSubGroup.objects.create(name=f'G3V SG {tag}'))
    sale = UsedVehicleSale.objects.create(
        customer=Customer.objects.create(full_name=f'G3V {tag}', phone=f'95522{tag}'),
        vehicle_number=UsedVehicleRegisterNo.objects.create(
            registration_no=f'TN-G3V-{tag}', used_vehicle=model),
        delivery_date=date(2026, 8, 1), sale_amount=Decimal('90000'),
        balance_amount=Decimal(balance))
    return UsedVehicleFinanceLoan.objects.create(
        sale=sale, bank_name='G3V Bank', loan_amount=Decimal(loan))


def _entry(obj):
    return JournalEntry.objects.filter(
        reference_doctype='used_vehicles.UsedVehicleSalesFinanceEntry',
        reference_docname=str(obj.pk)).first()


class UsedVehicleDisbursementTests(TestCase):
    def _batch(self, tag, amounts=('40000', '25000')):
        from used_vehicles.models import (UsedVehicleSalesFinanceEntry,
                                          UsedVehicleSalesFinanceEntryItem)
        entry = UsedVehicleSalesFinanceEntry.objects.create(entry_date=date(2026, 8, 1))
        for n, amt in enumerate(amounts):
            UsedVehicleSalesFinanceEntryItem.objects.create(
                entry=entry, finance_loan=_loan(f'{tag}{n}'), amount=Decimal(amt),
                disbursement_amount=Decimal(amt))
        return entry

    def test_submitting_writes_the_disbursement_onto_each_loan(self):
        entry = self._batch('a')
        entry.submit(_user('uv1'))
        for item, expected in zip(entry.items.select_related('finance_loan'),
                                  [Decimal('40000'), Decimal('25000')]):
            item.finance_loan.refresh_from_db()
            self.assertEqual(item.finance_loan.disbursement_amount, expected)

    def test_each_row_is_marked_completed(self):
        entry = self._batch('b')
        entry.submit(_user('uv2'))
        self.assertEqual({i.finance_entry_status for i in entry.items.all()}, {'completed'})

    def test_the_receipt_reaches_the_ledger(self):
        entry = self._batch('c')
        entry.submit(_user('uv3'))
        gl = _entry(entry)
        self.assertIsNotNone(gl, 'a financier disbursement is money received')
        self.assertEqual(gl.lines.get(account__name='Bank').debit, Decimal('65000.00'))
        self.assertEqual(gl.lines.get(account__name='Accounts Receivable').credit,
                         Decimal('65000.00'))

    def test_an_empty_batch_still_cannot_submit(self):
        """The Phase 3f gate must survive the new posting code."""
        from used_vehicles.models import UsedVehicleSalesFinanceEntry
        entry = UsedVehicleSalesFinanceEntry.objects.create(entry_date=date(2026, 8, 1))
        with self.assertRaises(ValueError):
            entry.submit(_user('uv4'))
        self.assertIsNone(_entry(entry))
