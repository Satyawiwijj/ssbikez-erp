# Grandfather every JournalEntry that existed before the approval-gate
# feature (docstatus/approve added in the previous migration) as
# already-Submitted+approved. These rows were already part of the live
# General Ledger before this feature existed; leaving them at the new
# DRAFT default would silently make them vanish from general_ledger()'s
# now-Submitted-only query, changing historical reported balances --
# a worse regression than not having the approval gate at all.
from django.db import migrations


def forwards(apps, schema_editor):
    JournalEntry = apps.get_model('billing', 'JournalEntry')
    SUBMITTED = 1
    JournalEntry.objects.update(docstatus=SUBMITTED, approve=True)


def backwards(apps, schema_editor):
    JournalEntry = apps.get_model('billing', 'JournalEntry')
    DRAFT = 0
    JournalEntry.objects.update(docstatus=DRAFT, approve=False)


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0019_journalentry_docstatus_approve'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
