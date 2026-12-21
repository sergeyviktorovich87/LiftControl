import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0052_member_presence')]
    operations = [
        migrations.CreateModel(
            name='AppearanceDefault',
            fields=[
                ('organization', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                    primary_key=True, serialize=False, to='core.organization')),
                ('values', models.JSONField(blank=True, default=dict)),
                ('reset', models.JSONField(blank=True, default=dict)),
                ('generation', models.PositiveBigIntegerField(default=0)),
            ],
        ),
    ]
