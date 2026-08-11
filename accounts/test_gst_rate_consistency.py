"""GST had two sources of truth that nothing kept in agreement.

CompanySettings stores `gst_rate` AND `cgst_rate`/`sgst_rate`, and different
parts of the application read different ones:

    gst_rate                  billing/forms.py:48, billing/models.py:334,
                              service/models.py:589, used_vehicles/forms.py:295,
                              used_vehicles/models.py:1425
    cgst_rate + sgst_rate     spares/models.py:480, 623, 943, 1426, 1649

Out of the box they agree -- 18 against 9 + 9 -- so nothing looks wrong. Nothing
enforced it though. An administrator moving the business from 18% to 28% would
naturally edit the field called `gst_rate`, and the result would be:

    vehicle, service and used-vehicle invoices    28%
    spares invoices, counter sales, warranty      18%

Half the transactions taxed at the wrong rate, silently, with GST returns wrong
for that half and no error anywhere. There is also no bound on the fields at
all: a typo of 180 for 18 is accepted, as is a negative rate.

The invariant is now enforced where it is edited, so the two readers cannot
disagree.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from accounts.models import CompanySettings


class GSTRateConsistencyTests(TestCase):
    def _settings(self, **kw):
        s = CompanySettings.get_instance()
        for k, v in kw.items():
            setattr(s, k, v)
        return s

    def test_the_default_configuration_is_consistent(self):
        s = self._settings()
        self.assertEqual(s.gst_rate, s.cgst_rate + s.sgst_rate)
        s.full_clean()

    def test_changing_only_the_combined_rate_is_rejected(self):
        """The exact mistake: an admin raises GST to 28% by editing the field
        named gst_rate, leaving cgst/sgst at 9 + 9. Spares would keep charging
        18% while everything else charged 28%."""
        s = self._settings(gst_rate=Decimal('28'))
        with self.assertRaises(ValidationError) as ctx:
            s.full_clean()
        self.assertIn('gst_rate', ctx.exception.message_dict)

    def test_changing_only_the_halves_is_rejected(self):
        s = self._settings(cgst_rate=Decimal('14'), sgst_rate=Decimal('14'))
        with self.assertRaises(ValidationError):
            s.full_clean()

    def test_changing_all_three_together_is_accepted(self):
        s = self._settings(gst_rate=Decimal('28'), cgst_rate=Decimal('14'),
                           sgst_rate=Decimal('14'))
        s.full_clean()

    def test_a_rate_above_one_hundred_percent_is_rejected(self):
        """180 for 18 is one keystroke away and would inflate the tax on every
        invoice in the system."""
        s = self._settings(gst_rate=Decimal('180'), cgst_rate=Decimal('90'),
                           sgst_rate=Decimal('90'))
        with self.assertRaises(ValidationError):
            s.full_clean()

    def test_a_negative_rate_is_rejected(self):
        s = self._settings(gst_rate=Decimal('-18'), cgst_rate=Decimal('-9'),
                           sgst_rate=Decimal('-9'))
        with self.assertRaises(ValidationError):
            s.full_clean()

    def test_igst_still_equals_the_two_halves(self):
        s = self._settings(gst_rate=Decimal('28'), cgst_rate=Decimal('14'),
                           sgst_rate=Decimal('14'))
        self.assertEqual(s.igst_rate, Decimal('28'))
