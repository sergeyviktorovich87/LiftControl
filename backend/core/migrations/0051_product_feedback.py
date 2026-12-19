from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0050_private_chat'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ProductFeedback',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('kind', models.CharField(choices=[('BUG', 'Ошибка'), ('IDEA', 'Предложение')], max_length=8)),
                ('description', models.CharField(max_length=2000)),
                ('screen', models.CharField(blank=True, max_length=32)),
                ('client_version', models.CharField(blank=True, max_length=32)),
                ('state', models.CharField(choices=[('NEW', 'Новое'), ('WORKING', 'В работе'), ('REVIEW', 'На проверке')], default='NEW', max_length=8)),
                ('photo', models.BinaryField(editable=False, null=True)),
                ('photo_size', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('organization', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='core.organization')),
            ],
            options={'indexes': [models.Index(fields=['organization', '-created_at'], name='core_feedback_org_date')]},
        ),
    ]
