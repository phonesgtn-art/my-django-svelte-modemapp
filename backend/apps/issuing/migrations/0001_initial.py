import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("customers", "0001_initial"),
        ("inventory", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Issue",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("issue_type", models.CharField(choices=[("new_installation", "New installation"), ("replacement", "Replacement")], max_length=20)),
                ("issued_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("notes", models.TextField(blank=True)),
                ("returned_at", models.DateTimeField(blank=True, db_index=True, null=True)),
                ("return_condition", models.CharField(blank=True, choices=[("good", "Good"), ("faulty", "Faulty")], max_length=10)),
                ("return_notes", models.TextField(blank=True)),
                ("customer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="issues", to="customers.customer")),
                ("dsl_service", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="issues", to="customers.dslservice")),
                ("issued_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("modem", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="issues", to="inventory.modem")),
                ("received_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("replaces", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="replaced_by", to="issuing.issue")),
            ],
            options={"ordering": ["-issued_at", "-id"]},
        ),
    ]
