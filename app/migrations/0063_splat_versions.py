from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0062_task_submitted_by'),
    ]

    operations = [
        migrations.AddField(
            model_name='splatrun',
            name='model_path',
            field=models.CharField(blank=True, default='', help_text='The converted model for this version, relative to the task assets directory', max_length=1024),
        ),
        migrations.AlterField(
            model_name='splatrun',
            name='state',
            field=models.CharField(choices=[('preparing', 'preparing'), ('awaiting_signin', 'awaiting_signin'), ('submitting', 'submitting'), ('submission_unknown', 'submission_unknown'), ('queued', 'queued'), ('running', 'running'), ('result_ready', 'result_ready'), ('cancel_pending', 'cancel_pending'), ('importing', 'importing'), ('ready', 'ready'), ('failed', 'failed'), ('canceled', 'canceled'), ('removed', 'removed')], db_index=True, default='preparing', max_length=24),
        ),
        migrations.AddField(
            model_name='task',
            name='active_splat_run',
            field=models.ForeignKey(blank=True, help_text='The splat version shown for this task; its model is materialized at splats/model.rad', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='app.SplatRun'),
        ),
    ]
