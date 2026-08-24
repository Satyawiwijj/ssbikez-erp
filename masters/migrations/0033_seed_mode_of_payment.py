from django.db import migrations


# billing.Payment.clean() makes pay_mode mandatory, and pay_mode is a Link to
# this master. The master shipped empty and has no management screen, so on a
# real database the payment form could never be satisfied -- every attempt came
# back "Please select pay mode." with an empty dropdown and no way to populate
# it. That blocked the whole chain: no payment meant no invoice submit, which
# meant no GL posting.
#
# It went unnoticed because every test that touches a Payment creates its own
# ModeOfPayment row in setUp, so the suite never exercised the empty-master
# case that a real user always hits.
MODES = [
    'Cash',
    'Cheque',
    'Bank Draft',
    'NEFT / RTGS',
    'UPI',
    'Credit / Debit Card',
    'Finance Disbursement',
]


def seed(apps, schema_editor):
    ModeOfPayment = apps.get_model('masters', 'ModeOfPayment')
    for name in MODES:
        ModeOfPayment.objects.get_or_create(name=name, defaults={'is_active': True})


def unseed(apps, schema_editor):
    # Only remove rows still untouched by a user; anything renamed or
    # deactivated since is theirs, not ours.
    ModeOfPayment = apps.get_model('masters', 'ModeOfPayment')
    ModeOfPayment.objects.filter(name__in=MODES, is_active=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('masters', '0032_account_finance_company'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
