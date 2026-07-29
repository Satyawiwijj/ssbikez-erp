import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0023_journalentryline_account_swap'),
    ]

    operations = [
        migrations.AlterField(
            model_name='journalentryline',
            name='account',
            field=models.ForeignKey(
                help_text='Reference: a Link to the Chart of Accounts. Was a free-text '
                           'CharField -- a stray typo would silently split a ledger balance '
                           'across two rows with nothing catching it.',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='journal_lines', to='masters.account',
            ),
        ),
    ]
