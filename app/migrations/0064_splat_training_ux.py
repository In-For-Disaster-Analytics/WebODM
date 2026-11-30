from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0063_splat_versions'),
    ]

    operations = [
        migrations.AddField(
            model_name='splatrun',
            name='model_bytes',
            field=models.BigIntegerField(default=0, help_text='Size of the converted model in bytes'),
        ),
        migrations.AddField(
            model_name='splatrun',
            name='pinned',
            field=models.BooleanField(default=False, help_text='A pinned version is never evicted by retention'),
        ),
        migrations.AddField(
            model_name='splatrun',
            name='preset',
            field=models.CharField(blank=True, default='', help_text='fast, balanced, best or custom; the resolved settings are what trained', max_length=16),
        ),
    ]
