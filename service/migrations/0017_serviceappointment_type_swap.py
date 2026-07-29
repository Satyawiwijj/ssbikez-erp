from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('service', '0016_serviceappointment_type_backfill'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='serviceappointment',
            name='service_type',
        ),
        migrations.RenameField(
            model_name='serviceappointment',
            old_name='service_type_link',
            new_name='service_type',
        ),
    ]
