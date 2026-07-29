# Split into 3 migrations (add -> backfill -> enforce unique) instead of one
# AddField(unique=True) because this app's billing_payment table already has
# real rows on deploy -- a bare unique AddField with no default would collide
# every existing row on '' the moment the constraint applied. Add first as a
# plain non-unique field so the schema change itself can never fail on
# existing data.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0014_journalentry_source_invoice_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='payment',
            name='payment_number',
            field=models.CharField(blank=True, default='', editable=False, max_length=30),
            preserve_default=False,
        ),
    ]
