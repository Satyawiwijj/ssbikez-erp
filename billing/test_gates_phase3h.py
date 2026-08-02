"""Behaviour parity Phase 3h (2026-08-02): the price-floor family, the discount
pairing, and the normal-helmet rule.

Three of the remaining gates share a shape the earlier phases had not hit: a
transaction row may not be priced below the master it was picked from. The
reference fetches the master over the wire and compares; Django can read the FK
directly, which is both cheaper and not subject to the row being edited while
the round-trip is in flight.

| Reference rule | Floor comes from |
|---|---|
| `The Labor Work Amount cannot be less than the specified amount in Labor Details.` | `masters.LabourWork.standard_rate` |
| `Outwork Amount Couldn't be less than Actual Amount` | `masters.OutworkEntryIssueMaster.actual_amount` |
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer
from masters.models import Supplier


def _user(s):
    return User.objects.create_user(username=f'g3h_{s}', email=f'g3h{s}@example.com',
                                    password='Test-Pass-123!')


def _job_card(tag):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3H{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3H {tag}', phone=f'95566{tag}'),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3H{tag}'))
    return JobCard.objects.create(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'))


class LaborRateFloorTests(TestCase):
    """`The Labor Work Amount cannot be less than the specified amount in Labor
    Details.` -- a labour line may be discounted through the discount field, not
    by quietly under-pricing the work."""

    def _line(self, tag, amount, standard='500'):
        from masters.models import LabourWork
        from service.models import LaborChargesAlteration, LaborDetailLine
        alt = LaborChargesAlteration.objects.create(job_card=_job_card(tag),
                                                   entry_date=date(2026, 8, 1))
        work = LabourWork.objects.create(code=f'G3H-LW-{tag}', name=f'G3H Work {tag}',
                                         standard_rate=Decimal(standard))
        return LaborDetailLine(alteration=alt, labor_name=work, amount=Decimal(amount))

    def test_a_line_below_the_standard_rate_is_rejected(self):
        line = self._line('a', amount='400')
        with self.assertRaises(ValidationError) as ctx:
            line.full_clean()
        self.assertIn('amount', ctx.exception.message_dict)

    def test_a_line_at_the_standard_rate_is_accepted(self):
        self._line('b', amount='500').full_clean()

    def test_a_line_above_the_standard_rate_is_accepted(self):
        self._line('c', amount='800').full_clean()


class OutworkAmountFloorTests(TestCase):
    """`Outwork Amount Couldn't be less than Actual Amount`.

    The reference links the row to `Outwork Entry Issue Master`; Django stores
    the work name as text, so the floor is looked up by name -- which is unique
    on the master, so the lookup is exact rather than a guess.
    """

    def _row(self, tag, amount, actual='1000'):
        from masters.models import OutworkEntryIssueMaster
        from service.models import OutworkEntryIssue, OutworkWorkDetail
        OutworkEntryIssueMaster.objects.create(
            work_name=f'G3H Denting {tag}', actual_amount=Decimal(actual),
            gst_percentage=Decimal('18'))
        issue = OutworkEntryIssue.objects.create(
            job_card=_job_card(f'o{tag}'), entry_date=date(2026, 8, 1),
            vendor_name=Supplier.objects.create(supplier_name=f'G3H V {tag}'))
        return OutworkWorkDetail(outwork_issue=issue, work_name=f'G3H Denting {tag}',
                                 amount=Decimal(amount))

    def test_a_row_below_the_master_amount_is_rejected(self):
        row = self._row('a', amount='800')
        with self.assertRaises(ValidationError) as ctx:
            row.full_clean()
        self.assertIn('amount', ctx.exception.message_dict)

    def test_a_row_at_the_master_amount_is_accepted(self):
        self._row('b', amount='1000').full_clean()

    def test_a_work_name_with_no_master_row_is_not_gated(self):
        """Free-text work that has no catalog entry has no floor to check
        against -- the reference's lookup simply returns nothing."""
        from service.models import OutworkEntryIssue, OutworkWorkDetail
        issue = OutworkEntryIssue.objects.create(
            job_card=_job_card('oc'), entry_date=date(2026, 8, 1),
            vendor_name=Supplier.objects.create(supplier_name='G3H V c'))
        OutworkWorkDetail(outwork_issue=issue, work_name='Ad-hoc polishing',
                          amount=Decimal('50')).full_clean()


class InvoiceDiscountPairingTests(TestCase):
    """`Apply Invoice Discount the same way as Delivery Discount.`

    A delivery discount promised to the customer that never reaches the invoice
    is a discount the customer was told about and then billed for anyway.
    """

    def _invoice(self, tag, delivery='0', invoice='0'):
        from billing.models import Invoice
        return Invoice(
            customer=Customer.objects.create(full_name=f'G3H Inv {tag}', phone=f'95565{tag}'),
            invoice_number=f'G3H-{tag}', subtotal=Decimal('90000'),
            final_amount=Decimal('90000'), invoice_date=date(2026, 8, 1),
            delivery_discount=Decimal(delivery), discount_amount=Decimal(invoice))

    def test_a_delivery_discount_without_an_invoice_discount_is_rejected(self):
        inv = self._invoice('1', delivery='2000', invoice='0')
        with self.assertRaises(ValidationError) as ctx:
            inv.full_clean()
        self.assertIn('discount_amount', ctx.exception.message_dict)

    def test_both_discounts_present_is_accepted(self):
        self._invoice('2', delivery='2000', invoice='2000').full_clean()

    def test_neither_discount_is_accepted(self):
        self._invoice('3').full_clean()


class NormalHelmetTests(TestCase):
    """`Please Give One Normal Helmet Name Against Given Vehicle` and
    `Please Give Only One...` -- exactly one, once the model has helmets at all."""

    def _model(self, tag):
        return BikeModel.objects.create(brand=f'G3HH{tag}', model_name='M',
                                        ex_showroom_price=Decimal('90000'))

    def _helmet(self, bike_model, name, helmet_type):
        from customers.models import BikeModelSpecialHelmet
        return BikeModelSpecialHelmet.objects.create(
            bike_model=bike_model, helmet_name=name, helmet_type=helmet_type)

    def test_helmets_with_no_normal_one_are_rejected(self):
        bm = self._model('1')
        self._helmet(bm, 'Racing', 'special')
        with self.assertRaises(ValidationError) as ctx:
            BikeModel.objects.get(pk=bm.pk).clean()
        self.assertIn('normal helmet', str(ctx.exception).lower())

    def test_two_normal_helmets_are_rejected(self):
        bm = self._model('2')
        self._helmet(bm, 'Vega', 'normal')
        self._helmet(bm, 'Studds', 'normal')
        with self.assertRaises(ValidationError) as ctx:
            BikeModel.objects.get(pk=bm.pk).clean()
        self.assertIn('only one', str(ctx.exception).lower())

    def test_exactly_one_normal_helmet_is_accepted(self):
        bm = self._model('3')
        self._helmet(bm, 'Vega', 'normal')
        self._helmet(bm, 'Racing', 'special')
        BikeModel.objects.get(pk=bm.pk).clean()

    def test_a_model_with_no_helmets_is_not_gated(self):
        """Helmets are bundled per model, and not every model bundles one."""
        BikeModel.objects.get(pk=self._model('4').pk).clean()
