import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import apps.issuing.models


class Migration(migrations.Migration):
    dependencies = [
        ("issuing", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="issue",
            name="receipt",
            field=models.FileField(blank=True, upload_to=apps.issuing.models.receipt_path),
        ),
        migrations.AddField(
            model_name="issue",
            name="receipt_uploaded_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="issue",
            name="receipt_uploaded_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL),
        ),
    ]
