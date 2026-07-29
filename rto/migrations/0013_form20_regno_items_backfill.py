# Step 2 of 3: wrap each existing Form20Creation/RegistrationNoCreation row
# (still holding its old per-vehicle fields at this point in history) into
# one Form20CreationItem/RegistrationNoCreationItem pointing back at the
# same header row -- 1 header : 1 item for pre-existing data.
from django.db import migrations


def forwards(apps, schema_editor):
    Form20Creation = apps.get_model('rto', 'Form20Creation')
    Form20CreationItem = apps.get_model('rto', 'Form20CreationItem')
    for row in Form20Creation.objects.all():
        Form20CreationItem.objects.create(
            form20=row, sales_order_id=row.sales_order_id,
            engine_no=row.engine_no, frame_no=row.frame_no, application_no=row.application_no,
        )

    RegistrationNoCreation = apps.get_model('rto', 'RegistrationNoCreation')
    RegistrationNoCreationItem = apps.get_model('rto', 'RegistrationNoCreationItem')
    for row in RegistrationNoCreation.objects.all():
        RegistrationNoCreationItem.objects.create(
            regno_creation=row, sales_order_id=row.sales_order_id, form20_id=row.form20_id,
            reg_no=row.reg_no, frame_no=row.frame_no, engine_no=row.engine_no,
            status=row.status, remark=row.remark,
        )


def backwards(apps, schema_editor):
    Form20CreationItem = apps.get_model('rto', 'Form20CreationItem')
    Form20CreationItem.objects.all().delete()
    RegistrationNoCreationItem = apps.get_model('rto', 'RegistrationNoCreationItem')
    RegistrationNoCreationItem.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('rto', '0012_form20_regno_items_add'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
