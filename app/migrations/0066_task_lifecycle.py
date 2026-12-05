from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0065_task_node_request_states'),
    ]

    operations = [
        migrations.AddField(
            model_name='task',
            name='tapis_job_id',
            field=models.CharField(blank=True, db_index=True, help_text="The Tapis job ID of this task's run on the processing node, once known", max_length=64, null=True, verbose_name='Tapis job ID'),
        ),
        migrations.AddField(
            model_name='task',
            name='create_attempts',
            field=models.IntegerField(blank=True, help_text='Number of times creating the task on the processing node was attempted', null=True, verbose_name='Create attempts'),
        ),
        migrations.AddField(
            model_name='task',
            name='create_unconfirmed_at',
            field=models.DateTimeField(blank=True, help_text='When a create request got no usable answer, so a job may exist on the processing node. While this is set the task is held and not submitted again.', null=True, verbose_name='Create unconfirmed at'),
        ),
        migrations.AddField(
            model_name='splatrun',
            name='make_active',
            field=models.BooleanField(default=True, help_text="Whether this version becomes the task's active version when it is ready"),
        ),
        # Django drops the column default after AddField. Keep it in the database, so rows
        # written by the previous release (which does not know the column) still insert.
        migrations.RunSQL(
            "ALTER TABLE app_splatrun ALTER COLUMN make_active SET DEFAULT true",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
