# Seeds ServiceTypeMaster with the 4 values already in use as
# service.ServiceAppointment.ServiceType's TextChoices, so the field
# conversion in service/migrations (FK against these rows) has real targets
# to point at before that migration runs.
from django.db import migrations

NAMES = ['Free Service', 'Paid Service', 'Accidental Repair', 'General']


def forwards(apps, schema_editor):
    ServiceTypeMaster = apps.get_model('masters', 'ServiceTypeMaster')
    for name in NAMES:
        ServiceTypeMaster.objects.get_or_create(name=name)


def backwards(apps, schema_editor):
    ServiceTypeMaster = apps.get_model('masters', 'ServiceTypeMaster')
    ServiceTypeMaster.objects.filter(name__in=NAMES).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('masters', '0012_servicetypemaster'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
