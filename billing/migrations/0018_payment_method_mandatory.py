# Hand-written rather than makemigrations-generated, to avoid the
# interactive not-null-alteration prompt Django raises for AlterField on a
# populated table -- verified against the real dev DB first (0 of 14 existing
# rows have a null/blank payment_method, so no backfill is needed here, unlike
# payment_number above).
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0017_payment_number_unique'),
    ]

    operations = [
        migrations.AlterField(
            model_name='payment',
            name='payment_method',
            field=models.CharField(
                choices=[('cash', 'Cash'), ('card', 'Card'), ('upi', 'UPI'), ('neft', 'NEFT'), ('cheque', 'Cheque')],
                max_length=50,
            ),
        ),
    ]
