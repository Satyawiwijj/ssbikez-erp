# Backfill payment_number for every pre-existing row, oldest first (by pk),
# so each gets a distinct CUS-PAY-##### before the next migration enforces
# uniqueness. Same forwards/backwards RunPython shape as
# billing/migrations/0007_journal_entry_lines_data.py.
from django.db import migrations


def forwards(apps, schema_editor):
    Payment = apps.get_model('billing', 'Payment')
    for seq, payment in enumerate(Payment.objects.order_by('id'), start=1):
        payment.payment_number = f'CUS-PAY-{seq:05d}'
        payment.save(update_fields=['payment_number'])


def backwards(apps, schema_editor):
    Payment = apps.get_model('billing', 'Payment')
    Payment.objects.update(payment_number='')


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0015_payment_number_add'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
