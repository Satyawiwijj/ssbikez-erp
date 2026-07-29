from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0022_journalentryline_account_backfill'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='journalentryline',
            name='account',
        ),
        migrations.RenameField(
            model_name='journalentryline',
            old_name='account_link',
            new_name='account',
        ),
    ]
