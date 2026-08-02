"""Shared field validators.

The reference enforces the same phone-number rule on several documents --
`Phone number is Invalid` / `Whatsapp number is Invalid` on Sales Enquiry Form,
Sales Appoinment Booking and Service Appoinment Booking, and the same rule spelt
out as `Phone number should have 10 character` on New Vehicle Sales Order. One
validator rather than four copies.
"""
import re

from django.core.exceptions import ValidationError

# Indian mobile numbers are 10 digits. Accept the common decorations users type
# (spaces, dashes, a +91 or 0 prefix) and judge what is left, so a valid number
# is not rejected over formatting -- the reference's own check is looser still.
_STRIP = re.compile(r'[\s\-()]')
_PREFIX = re.compile(r'^(?:\+?91|0)')


def validate_phone_number(value):
    """Reject anything that is not a 10-digit phone number.

    A blank value passes: presence is a separate concern, decided per field by
    `blank=`, and folding the two together would make every optional phone
    field mandatory.
    """
    if not value:
        return
    digits = _PREFIX.sub('', _STRIP.sub('', str(value)))
    if not digits.isdigit() or len(digits) != 10:
        raise ValidationError('Phone number is invalid -- it should have 10 digits.')
