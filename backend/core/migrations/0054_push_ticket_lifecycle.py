from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0053_appearance_default')]
    operations = [migrations.AddField(
        model_name='pushsubscription', name='ticket_lifecycle',
        field=models.BooleanField(default=False, db_default=False),
    )]
