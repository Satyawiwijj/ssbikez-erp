import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('service', '0017_serviceappointment_type_swap'),
    ]

    operations = [
        migrations.AlterField(
            model_name='serviceappointment',
            name='service_type',
            field=models.ForeignKey(
                help_text='Reference: a Link to the Service Types master. Was a fixed '
                           'TextChoices enum -- null=True kept for additive-migration safety '
                           'on pre-existing rows, blank=False makes it required at the form '
                           'layer going forward.',
                null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='appointments', to='masters.servicetypemaster',
            ),
        ),
    ]
