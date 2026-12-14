from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('core', '0045_chat_warehouse_snapshot')]

    operations = [
        migrations.AddField(
            model_name='ticket',
            name='duty_shift',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='+', to='core.dutyshift',
            ),
        ),
    ]
