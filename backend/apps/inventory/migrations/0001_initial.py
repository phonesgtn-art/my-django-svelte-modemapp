import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

import apps.inventory.validators


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("customers", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Modem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("serial_number", models.CharField(max_length=64, unique=True, validators=[apps.inventory.validators.validate_serial])),
                ("model_name", models.CharField(max_length=100)),
                ("status", models.CharField(choices=[("in_stock", "In stock"), ("issued", "Issued"), ("faulty", "Faulty"), ("under_repair", "Under repair"), ("retired", "Retired")], default="in_stock", max_length=20)),
                ("received_at", models.DateField(default=django.utils.timezone.localdate)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["serial_number"]},
        ),
        migrations.CreateModel(
            name="StockMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("movement_type", models.CharField(choices=[("receipt", "Receipt"), ("issue", "Issue"), ("return", "Return"), ("status_change", "Status change")], max_length=20)),
                ("from_status", models.CharField(blank=True, max_length=20)),
                ("to_status", models.CharField(choices=[("in_stock", "In stock"), ("issued", "Issued"), ("faulty", "Faulty"), ("under_repair", "Under repair"), ("retired", "Retired")], max_length=20)),
                ("reference", models.CharField(blank=True, max_length=60)),
                ("note", models.TextField(blank=True)),
                ("timestamp", models.DateTimeField(db_index=True, default=django.utils.timezone.now, editable=False)),
                ("customer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="customers.customer")),
                ("dsl_service", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="customers.dslservice")),
                ("modem", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="inventory.modem")),
                ("performed_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-timestamp", "-id"]},
        ),
    ]
