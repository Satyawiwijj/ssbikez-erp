# Split into add -> backfill -> remove old -> rename (4 migrations) instead
# of a single AlterField swapping CharField -> ForeignKey, since the real
# dev DB has 14 existing JournalEntryLine rows with real string account
# names -- a direct type-changing AlterField would corrupt that data on the
# SQLite table rebuild. Same safety discipline as billing/migrations
# 0015-0017 (Payment.payment_number) and service/migrations 0015-0018
# (ServiceAppointment.service_type).
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0020_journalentry_grandfather_existing'),
        ('masters', '0016_seed_accounts'),
    ]

    operations = [
        migrations.AddField(
            model_name='journalentryline',
            name='account_link',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name='journal_lines', to='masters.account',
            ),
        ),
    ]
