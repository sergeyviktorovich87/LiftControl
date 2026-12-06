from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('core', '0039_ticket_second_elevator')]
    operations = [
        migrations.AddField(
            model_name='ticket',
            name='extra_elevators',
            field=models.ManyToManyField(blank=True, related_name='additional_tickets', to='core.elevator'),
        ),
    ]
