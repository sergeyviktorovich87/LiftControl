from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0051_product_feedback')]

    operations = [
        migrations.AddField(
            model_name='productfeedback', name='idempotency_key',
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='productfeedback', name='request_fingerprint',
            field=models.CharField(blank=True, default='', editable=False, max_length=64),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name='productfeedback',
            constraint=models.UniqueConstraint(fields=('organization', 'author', 'idempotency_key'),
                                               name='core_feedback_org_author_key'),
        ),
    ]
