import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0051_warehouse_receive_permission')]
    operations = [
        migrations.CreateModel(
            name='MemberPresence',
            fields=[
                ('member', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                    primary_key=True, serialize=False, to='core.membership')),
                ('last_seen', models.DateTimeField()),
            ],
        ),
    ]
