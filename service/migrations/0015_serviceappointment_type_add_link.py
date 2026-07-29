# Split into add -> backfill -> remove-old -> rename (4 migrations) instead of
# a single AlterField swapping CharField -> ForeignKey directly, because the
# real dev DB has 5 existing ServiceAppointment rows with real string values
# ('free_service' x2, 'paid_service' x3) -- a direct type-changing AlterField
# would corrupt/null that data on the SQLite table rebuild. Same safety
# discipline as billing/migrations 0015-0017 (Payment.payment_number).
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('masters', '0013_seed_service_type_master'),
        ('service', '0014_serviceappointment_cancel_reason'),
    ]

    operations = [
        migrations.AddField(
            model_name='serviceappointment',
            name='service_type_link',
            field=models.ForeignKey(
                null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='appointments', to='masters.servicetypemaster',
            ),
        ),
    ]
