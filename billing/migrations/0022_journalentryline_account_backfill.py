# Backfill account_link from the old free-text account string, matching
# each existing JournalEntryLine row to its Account master row by name
# (all seeded in masters/migrations/0016_seed_accounts.py).
from django.db import migrations


def forwards(apps, schema_editor):
    JournalEntryLine = apps.get_model('billing', 'JournalEntryLine')
    Account = apps.get_model('masters', 'Account')
    for line in JournalEntryLine.objects.all():
        account, _ = Account.objects.get_or_create(name=line.account)
        line.account_link_id = account.pk
        line.save(update_fields=['account_link'])


def backwards(apps, schema_editor):
    JournalEntryLine = apps.get_model('billing', 'JournalEntryLine')
    JournalEntryLine.objects.update(account_link=None)


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0021_journalentryline_account_add_link'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
