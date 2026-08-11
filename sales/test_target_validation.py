"""A Sales Target with a nonsense month or year saved, then broke its own page.

`SalesTarget.month` and `.year` were plain IntegerFields with no validators, so
the form accepted month=13 or year=1. The record saved without complaint. Its
detail page then read:

    SalesEnquiry.objects.filter(created_at__year=self.year, ...)

and Django, asked to build a date range starting in year 1, raised
OverflowError: date value out of range. The result was a saved record whose
detail page returned 500 permanently, with no way to view or correct it from
the UI.

Found by the form-submission harness, which filled the form the way a user
could and then hit the resulting page.
"""
from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from sales.models import SalesTarget


class SalesTargetValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='targetval', email='targetval@example.com',
            password='Test-Pass-123!')
        self.client.force_login(self.user)

    def _target(self, month, year):
        return SalesTarget(
            sales_executive=self.user, month=month, year=year, created_by=self.user)

    def test_month_outside_the_calendar_is_rejected(self):
        for bad in (0, 13, -1):
            with self.assertRaises(ValidationError, msg=f'month={bad} was accepted'):
                self._target(bad, 2026).full_clean()

    def test_year_outside_a_sane_range_is_rejected(self):
        for bad in (1, 999, 99999):
            with self.assertRaises(ValidationError, msg=f'year={bad} was accepted'):
                self._target(6, bad).full_clean()

    def test_a_real_month_and_year_is_accepted(self):
        self._target(6, 2026).full_clean()

    def test_detail_page_of_a_valid_target_renders(self):
        target = self._target(date.today().month, date.today().year)
        target.save()
        response = self.client.get(
            reverse('sales:target_detail', kwargs={'pk': target.pk}))
        self.assertEqual(response.status_code, 200)

    def test_the_page_that_used_to_overflow_now_cannot_be_created(self):
        """year=1 was what produced OverflowError from the date-range lookup.
        The guard is at the model, so no form or import path can store it."""
        with self.assertRaises(ValidationError):
            self._target(1, 1).full_clean()
