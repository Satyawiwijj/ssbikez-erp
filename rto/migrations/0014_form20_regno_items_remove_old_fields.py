# Step 3 of 3: now that every row's data is preserved in the new Item
# models, remove the old per-vehicle fields from the header models.
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('rto', '0013_form20_regno_items_backfill'),
    ]

    operations = [
        migrations.RemoveField(model_name='form20creation', name='application_no'),
        migrations.RemoveField(model_name='form20creation', name='engine_no'),
        migrations.RemoveField(model_name='form20creation', name='frame_no'),
        migrations.RemoveField(model_name='form20creation', name='sales_order'),
        migrations.RemoveField(model_name='registrationnocreation', name='engine_no'),
        migrations.RemoveField(model_name='registrationnocreation', name='form20'),
        migrations.RemoveField(model_name='registrationnocreation', name='frame_no'),
        migrations.RemoveField(model_name='registrationnocreation', name='reg_no'),
        migrations.RemoveField(model_name='registrationnocreation', name='remark'),
        migrations.RemoveField(model_name='registrationnocreation', name='sales_order'),
        migrations.RemoveField(model_name='registrationnocreation', name='status'),
    ]
