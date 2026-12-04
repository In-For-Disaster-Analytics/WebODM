from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0064_splat_training_ux'),
    ]

    operations = [
        migrations.AddField(
            model_name='task',
            name='cancel_requested_at',
            field=models.DateTimeField(blank=True, help_text='When a cancel was requested. While this is set and the status is not canceled, the cancel is not yet confirmed by the processing node.', null=True, verbose_name='Cancel requested at'),
        ),
        migrations.AddField(
            model_name='task',
            name='needs_tapis_login',
            field=models.BooleanField(default=False, help_text="True when a start, restart or resume could not be sent because the user's Tapis session is missing or expired.", verbose_name='Needs Tapis login'),
        ),
        # Django drops the column default after AddField. Keep it in the database, so rows
        # written by the previous release (which does not know the column) still insert.
        migrations.RunSQL(
            "ALTER TABLE app_task ALTER COLUMN needs_tapis_login SET DEFAULT false",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
