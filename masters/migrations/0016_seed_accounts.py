# Seeds Account with every account name currently in use across the
# codebase -- 5 hardcoded in billing/models.py's auto-post call sites
# (Accounts Receivable, Bank, Cash, Sales, Sales Revenue) plus 3 more found
# live in the real dev DB's existing JournalEntryLine rows (Cash In Hand -
# SB, Sales - SB, Vehicle Sales Revenue), so the field-type conversion in
# the next migration has a real Account row to map every existing
# JournalEntryLine.account string value to.
from django.db import migrations

NAMES = [
    'Accounts Receivable', 'Bank', 'Cash', 'Sales', 'Sales Revenue',
    'Cash In Hand - SB', 'Sales - SB', 'Vehicle Sales Revenue',
]


def forwards(apps, schema_editor):
    Account = apps.get_model('masters', 'Account')
    for name in NAMES:
        Account.objects.get_or_create(name=name)


def backwards(apps, schema_editor):
    Account = apps.get_model('masters', 'Account')
    Account.objects.filter(name__in=NAMES).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('masters', '0015_account_modeofpayment'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
