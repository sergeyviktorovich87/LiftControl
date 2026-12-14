from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0044_warehouse_archive_and_qr')]

    operations = [
        migrations.AddField(
            model_name='chatmessage',
            name='warehouse_snapshot',
            field=models.JSONField(blank=True, null=True),
        ),
    ]
