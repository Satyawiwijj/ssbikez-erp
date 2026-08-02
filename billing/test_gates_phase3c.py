"""Behaviour parity Phase 3c (2026-08-02): the submit-time gates.

Three families, all of them rules that only make sense at submit -- they read
child rows or cross-document state that does not exist yet at save time.

| Family | Reference message |
|---|---|
| zero-value rows | `Please Remove Fitting Amount Zero Items` / `Please Remove Zero Quantity Items` |
| completion | `All complaints could be completed` / `Please un check the Rework Check Box..` |
| empty batch | `Please Give Atleast One Data in Sales Finance Entry Child Table` |

They are `ValueError` from `submit()` rather than `ValidationError` from
`clean()` because that is what `DocStatusMixin.submit()` already raises for a
refused transition -- callers catch one exception type, not two.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from accounts.models import Branch, User
from customers.models import BikeModel, Customer
from masters.models import Warehouse


def _user(s):
    return User.objects.create_user(username=f'g3c_{s}', email=f'g3c{s}@example.com',
                                    password='Test-Pass-123!')


def _bike(tag):
    return BikeModel.objects.create(brand=f'G3C{tag}', model_name='M',
                                    ex_showroom_price=Decimal('90000'))


class VehicleFittingsZeroRowTests(TestCase):
    """`Please Remove Fitting Amount Zero Items` / `..Quantity Zero Items`.

    A zero-value fitting row is not a free fitting -- it is an unfinished one.
    Submitting it produces an invoice line worth nothing and a stock movement
    of nothing.
    """

    def _fitting(self, tag):
        from masters.models import OrderFormSeries
        from sales.models import VehicleFittings
        return VehicleFittings.objects.create(
            order_form=OrderFormSeries.objects.create(
                order_form_no=f'G3C-{tag}',
                branch=Branch.objects.create(branch_name=f'G3C B {tag}')),
            date=date(2026, 8, 1),
            warehouse=Warehouse.objects.create(name=f'G3C WH {tag}'),
            vehicle_name=_bike(tag),
            customer=Customer.objects.create(full_name=f'G3C {tag}', phone=f'95588{tag}'),
            total_amount=Decimal('1500'),
        )

    def _item(self, fitting, tag, quantity=1, rate='500'):
        from sales.models import VehicleFittingsItem
        return VehicleFittingsItem.objects.create(
            fitting=fitting, item_code=_bike(f'i{tag}'), item_name='Guard',
            quantity=quantity, rate=Decimal(rate),
        )

    def test_a_zero_quantity_row_blocks_submit(self):
        f = self._fitting('1')
        self._item(f, '1', quantity=0)
        with self.assertRaises(ValueError) as ctx:
            f.submit(_user('vf1'))
        self.assertIn('zero', str(ctx.exception).lower())

    def test_a_zero_amount_row_blocks_submit(self):
        f = self._fitting('2')
        self._item(f, '2', quantity=2, rate='0')
        with self.assertRaises(ValueError):
            f.submit(_user('vf2'))

    def test_a_normal_row_submits(self):
        f = self._fitting('3')
        self._item(f, '3')
        f.submit(_user('vf3'))
        f.refresh_from_db()
        self.assertEqual(f.docstatus, f.DocStatus.SUBMITTED)

    def test_a_rejected_submit_recognises_no_revenue(self):
        """The Phase 2c bridge posts after super().submit(); this proves the
        ordering holds for a gate added later."""
        f = self._fitting('4')
        self._item(f, '4', quantity=0)
        with self.assertRaises(ValueError):
            f.submit(_user('vf4'))
        f.refresh_from_db()
        self.assertIsNone(f.invoice_id)


class FinalInspectionReworkTests(TestCase):
    """`Please un check the Rework Check Box.. If All Rework Completed..` and
    `All complaints could be completed`."""

    def _inspection(self, tag, rework=False):
        from customer_vehicles.models import CustomerVehicle
        from customers.models import VehicleStock
        from service.models import FinalInspection, JobCard
        cv = CustomerVehicle.objects.create(
            customer=Customer.objects.create(full_name=f'G3C FI {tag}', phone=f'95589{tag}'),
            vehicle=VehicleStock.objects.create(bike_model=_bike(f'f{tag}'),
                                                chassis_no=f'G3CFI{tag}'))
        jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'fi{tag}'))
        self.job_card = jc
        return FinalInspection.objects.create(job_card=jc, rework=rework)

    def _complaint(self, job_card, status):
        from masters.models import JobcardComplaintMaster
        from service.models import ComplaintDetail
        return ComplaintDetail.objects.create(
            job_card=job_card,
            customer_complaint=JobcardComplaintMaster.objects.create(
                name_text=f'G3C C {job_card.pk}{status}'),
            status=status,
        )

    def test_rework_still_flagged_blocks_submit(self):
        fi = self._inspection('1', rework=True)
        with self.assertRaises(ValueError) as ctx:
            fi.submit(_user('fi_a'))
        self.assertIn('rework', str(ctx.exception).lower())

    def test_an_incomplete_complaint_blocks_submit(self):
        fi = self._inspection('2')
        self._complaint(self.job_card, 'pending')
        with self.assertRaises(ValueError) as ctx:
            fi.submit(_user('fi_b'))
        self.assertIn('complaint', str(ctx.exception).lower())

    def test_all_complete_and_no_rework_submits(self):
        fi = self._inspection('3')
        self._complaint(self.job_card, 'completed')
        fi.submit(_user('fi_c'))
        fi.refresh_from_db()
        self.assertEqual(fi.docstatus, fi.DocStatus.SUBMITTED)


class EmptyBatchTests(TestCase):
    """`Please Give Atleast One Data in Sales Finance Entry Child Table`.

    An empty disbursement batch posts a zero journal entry and marks nothing --
    it is always a mistake, never an intent.
    """

    def test_an_empty_sales_finance_entry_cannot_submit(self):
        from billing.models import SalesFinanceEntry
        entry = SalesFinanceEntry.objects.create(entry_date=date(2026, 8, 1),
                                                 payment_type='bank')
        with self.assertRaises(ValueError) as ctx:
            entry.submit(_user('sfe'))
        self.assertIn('at least one', str(ctx.exception).lower())

    def test_an_entry_with_a_row_submits(self):
        from billing.models import FinanceLoan, SalesFinanceEntry, SalesFinanceEntryItem
        from sales.models import VehicleSalesOrder
        cust = Customer.objects.create(full_name='G3C SFE', phone='9558901')
        so = VehicleSalesOrder.objects.create(customer=cust, booking_amount=Decimal('1000'),
                                              total_amount=Decimal('90000'))
        loan = FinanceLoan.objects.create(sales_order=so, customer_name=cust,
                                          vehicle_name=_bike('sfe'), bank_name='G3C Bank',
                                          loan_amount=Decimal('70000'))
        entry = SalesFinanceEntry.objects.create(entry_date=date(2026, 8, 1),
                                                 payment_type='bank')
        SalesFinanceEntryItem.objects.create(entry=entry, finance_loan=loan,
                                             amount=Decimal('40000'),
                                             disbursement_amount=Decimal('40000'))
        entry.submit(_user('sfe2'))
        entry.refresh_from_db()
        self.assertEqual(entry.docstatus, entry.DocStatus.SUBMITTED)
