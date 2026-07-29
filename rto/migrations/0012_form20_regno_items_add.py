# Step 1 of 3 (add -> backfill -> remove old fields) restructuring
# Form20Creation/RegistrationNoCreation from one-row-per-vehicle into a real
# header + child-item batch document, matching the reference's
# header-plus-'Form 20 Party'/'Registration No Party'-child-table shape
# (same restructure RTOPayment/RegpayCreation got in Phase 9a). The header
# models (Form20Creation/RegistrationNoCreation) keep their PKs throughout --
# only their per-vehicle fields move to the new Item models, so existing
# rows' identity (and anything FK'ing to them) is preserved.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('rto', '0011_rc_book_issue_creation_optional_for_exchange'),
        ('sales', '0023_vehiclesalesorder_phone_number'),
    ]

    operations = [
        migrations.CreateModel(
            name='Form20CreationItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('engine_no', models.CharField(blank=True, max_length=100)),
                ('frame_no', models.CharField(blank=True, max_length=100)),
                ('application_no', models.CharField(blank=True, max_length=100)),
                ('form20', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='rto.form20creation')),
                ('sales_order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='form20_creations', to='sales.vehiclesalesorder')),
            ],
            options={
                'verbose_name_plural': 'Form 20 Creation Items',
            },
        ),
        migrations.CreateModel(
            name='RegistrationNoCreationItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('reg_no', models.CharField(blank=True, max_length=50, verbose_name='Vehicle No')),
                ('frame_no', models.CharField(blank=True, max_length=100)),
                ('engine_no', models.CharField(blank=True, max_length=100)),
                ('status', models.CharField(choices=[('open', 'Open'), ('closed', 'Closed')], default='open', max_length=10)),
                ('remark', models.CharField(blank=True, max_length=255)),
                ('form20', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='registration_no_creation_items', to='rto.form20creation')),
                ('regno_creation', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='rto.registrationnocreation')),
                ('sales_order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='registration_no_creations', to='sales.vehiclesalesorder')),
            ],
            options={
                'verbose_name_plural': 'Registration No Creation Items',
            },
        ),
    ]
