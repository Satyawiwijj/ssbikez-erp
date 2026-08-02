"""Behaviour parity Phase 3k (2026-08-02): Job Card Creation's before_save rules.

`Job Card Creation.before_save` holds six rules, four of them hard gates. None
of them could exist in Django, because **all eleven fields they read were
`Missing`** -- the rules were unimplementable, not merely unimplemented. This is
the fourth time in this audit that a behaviour gap and a field gap turned out to
be the same gap, and the largest.

| Reference rule | Gate |
|---|---|
| `Fine Amount could be greater than zero` | adjustment service needs a positive fine |
| `Get From Estimation Type Need Customer Approved or ...` | estimation-based work needs a basis |
| `Doesn't Have Stock Against Given AMC` | an AMC bundled on the card must be in stock |
| `New and Old Phone Number Same So Un Check ...` | a phone change must actually change it |

The other two are not gates and are deliberately not implemented as such: the
odometer check warns and resets `km` without ever clearing `frappe.validated`,
and the `1st Free Service` line is an autofill.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import User
from customers.models import BikeModel, Customer

# JobCard carries required fields unrelated to any of these gates. Excluding
# them keeps each test about the rule under test rather than about the fixture.
UNRELATED = ['floor_supervisor', 'odometer_reading', 'service_type',
             'opening_time', 'closing_time', 'service_appointment', 'branch']


def _user(s):
    return User.objects.create_user(username=f'g3k_{s}', email=f'g3k{s}@example.com',
                                    password='Test-Pass-123!')


def _job_card(tag, phone='9876543210', **kw):
    from customer_vehicles.models import CustomerVehicle
    from customers.models import VehicleStock
    from service.models import JobCard
    bm = BikeModel.objects.create(brand=f'G3K{tag}', model_name='M',
                                  ex_showroom_price=Decimal('90000'))
    cv = CustomerVehicle.objects.create(
        customer=Customer.objects.create(full_name=f'G3K {tag}', phone=phone),
        vehicle=VehicleStock.objects.create(bike_model=bm, chassis_no=f'G3K{tag}'))
    return JobCard(customer_vehicle=cv, service_advisor=_user(f'jc{tag}'), **kw)


class _JobCardGateMixin:
    def assertGated(self, job_card, field):
        with self.assertRaises(ValidationError) as ctx:
            job_card.full_clean(exclude=UNRELATED)
        self.assertIn(field, ctx.exception.message_dict)

    def assertAccepted(self, job_card):
        job_card.full_clean(exclude=UNRELATED)      # must not raise


class AdjustmentFineTests(_JobCardGateMixin, TestCase):
    """`Fine Amount could be greater than zero` -- an adjustment service exists
    to charge a fine, so a zero fine means the card is unfinished, not free."""

    def test_an_adjustment_with_no_fine_is_rejected(self):
        self.assertGated(
            _job_card('1', service_type_adjustment=True, fine_amount=Decimal('0')),
            'fine_amount')

    def test_an_adjustment_with_a_fine_is_accepted(self):
        self.assertAccepted(
            _job_card('2', service_type_adjustment=True, fine_amount=Decimal('250')))

    def test_an_ordinary_service_needs_no_fine(self):
        self.assertAccepted(_job_card('3'))


class EstimationBasisTests(_JobCardGateMixin, TestCase):
    """`Get From Estimation Type Need Customer Approved or Insurance Approved or
    Insurance Claim But Customer Approved`.

    The reference uses three independent checkboxes and then insists exactly one
    is set. Django collapses them to one choice field, which makes the invalid
    combinations unrepresentable rather than merely rejected.
    """

    def test_estimation_based_work_needs_a_basis(self):
        self.assertGated(_job_card('1', get_from_estimation=True), 'estimation_basis')

    def test_each_of_the_three_bases_is_accepted(self):
        from service.models import JobCard
        for n, basis in enumerate(JobCard.EstimationBasis.values):
            self.assertAccepted(_job_card(f'b{n}', phone=f'987654321{n}',
                                          get_from_estimation=True,
                                          estimation_basis=basis))

    def test_work_not_from_an_estimation_needs_no_basis(self):
        self.assertAccepted(_job_card('2'))


class JobCardAMCStockTests(_JobCardGateMixin, TestCase):
    """`Doesn't Have Stock Against Given AMC` -- bundling an AMC onto a job card
    commits the same inventory an AMC package does."""

    def _card(self, tag, stock, **kw):
        from vas.models import AMCType, VASStockLedger
        amc = AMCType.objects.create(code=f'G3K-AMC-{tag}', name=f'G3K {tag}',
                                     amc_amount=Decimal('2000'))
        ledger = VASStockLedger.get_or_create_for(amc_type=amc)
        ledger.current_stock = stock
        ledger.save()
        return _job_card(tag, phone=f'98765432{tag}', need_amc=True, amc_type=amc, **kw)

    def test_bundling_an_out_of_stock_amc_is_rejected(self):
        self.assertGated(self._card('20', stock=0), 'amc_type')

    def test_bundling_an_in_stock_amc_is_accepted(self):
        self.assertAccepted(self._card('21', stock=3))

    def test_a_customer_supplied_amc_skips_the_stock_check(self):
        """`service_customer` means the customer brought their own plan --
        nothing leaves our stock, so there is nothing to check."""
        self.assertAccepted(self._card('22', stock=0, service_customer=True))

    def test_no_amc_needed_means_no_check(self):
        self.assertAccepted(_job_card('23', phone='9876543299'))


class PhoneChangeTests(_JobCardGateMixin, TestCase):
    """`New and Old Phone Number Same So Un Check Phone Number Change Check Box`."""

    def test_an_unchanged_number_is_rejected(self):
        self.assertGated(
            _job_card('30', phone='9811111111', phone_number_change=True,
                      new_phone_number='9811111111'),
            'new_phone_number')

    def test_a_genuinely_different_number_is_accepted(self):
        self.assertAccepted(
            _job_card('31', phone='9811111112', phone_number_change=True,
                      new_phone_number='9822222222'))

    def test_no_change_requested_means_no_check(self):
        self.assertAccepted(_job_card('32', phone='9811111113'))

    def test_the_new_number_is_format_checked_too(self):
        """It goes through the same validator as every other phone field."""
        self.assertGated(
            _job_card('33', phone='9811111114', phone_number_change=True,
                      new_phone_number='123'),
            'new_phone_number')
