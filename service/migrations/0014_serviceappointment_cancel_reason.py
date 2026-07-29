from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('service', '0013_jobcard_mandatory_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='serviceappointment',
            name='appointment_cancel_reason',
            field=models.TextField(
                blank=True, default='',
                help_text='Reason text captured when is_cancelled_postponed is set -- '
                           'reference has this as a free-text field; Django previously '
                           'had no reason field at all.',
            ),
            preserve_default=False,
        ),
    ]
