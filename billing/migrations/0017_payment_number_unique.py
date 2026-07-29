from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0016_payment_number_backfill'),
    ]

    operations = [
        migrations.AlterField(
            model_name='payment',
            name='payment_number',
            field=models.CharField(blank=True, editable=False, max_length=30, unique=True),
        ),
    ]
