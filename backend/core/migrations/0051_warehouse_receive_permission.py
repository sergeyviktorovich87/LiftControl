from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0050_private_chat')]

    operations = [
        migrations.AddField(
            model_name='membership',
            name='can_warehouse_receive',
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
