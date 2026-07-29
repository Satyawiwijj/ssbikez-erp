# Backfill service_type_link from the old service_type string slug, mapping
# the 4 known TextChoices values to their matching seeded ServiceTypeMaster
# row (masters/migrations/0013_seed_service_type_master.py).
from django.db import migrations

SLUG_TO_NAME = {
    'free_service': 'Free Service',
    'paid_service': 'Paid Service',
    'accidental':   'Accidental Repair',
    'general':      'General',
}


def forwards(apps, schema_editor):
    ServiceAppointment = apps.get_model('service', 'ServiceAppointment')
    ServiceTypeMaster = apps.get_model('masters', 'ServiceTypeMaster')
    for appt in ServiceAppointment.objects.exclude(service_type__isnull=True).exclude(service_type=''):
        name = SLUG_TO_NAME.get(appt.service_type)
        if not name:
            continue
        master = ServiceTypeMaster.objects.filter(name=name).first()
        if master:
            appt.service_type_link_id = master.pk
            appt.save(update_fields=['service_type_link'])


def backwards(apps, schema_editor):
    ServiceAppointment = apps.get_model('service', 'ServiceAppointment')
    ServiceAppointment.objects.update(service_type_link=None)


class Migration(migrations.Migration):

    dependencies = [
        ('service', '0015_serviceappointment_type_add_link'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
