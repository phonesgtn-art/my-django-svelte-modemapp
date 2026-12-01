import django.db.models.deletion
from django.db import migrations, models

import apps.customers.validators


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Office",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255, unique=True)),
                ("category", models.CharField(choices=[("government", "Government"), ("semi_government", "Semi-government")], max_length=20)),
                ("address", models.TextField(blank=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="Customer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255)),
                ("contact_person", models.CharField(blank=True, max_length=255)),
                ("address", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("office", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="customers", to="customers.office")),
            ],
            options={"ordering": ["office__name", "name"]},
        ),
        migrations.CreateModel(
            name="DslService",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("service_type", models.CharField(choices=[("internet", "Internet"), ("intranet", "Intranet")], default="internet", max_length=10)),
                ("status", models.CharField(choices=[("active", "Active"), ("disconnected", "Disconnected")], default="active", max_length=15)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("customer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="dsl_services", to="customers.customer")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.CreateModel(
            name="PhoneNumber",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.CharField(max_length=16, unique=True, validators=[apps.customers.validators.validate_phone])),
                ("dsl_service", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="phone_numbers", to="customers.dslservice")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.AddConstraint(
            model_name="customer",
            constraint=models.UniqueConstraint(fields=("office", "name"), name="uniq_customer_name_per_office"),
        ),
    ]
