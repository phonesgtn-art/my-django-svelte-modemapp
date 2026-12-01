import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="StockStatement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("period_type", models.CharField(choices=[("month", "Monthly"), ("year", "Yearly")], max_length=10)),
                ("period_start", models.DateField()),
                ("period_end", models.DateField()),
                ("label", models.CharField(max_length=40)),
                ("state", models.CharField(choices=[("draft", "Draft"), ("approved", "Approved")], default="draft", max_length=10)),
                ("data", models.JSONField(default=dict)),
                ("prepared_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("approved_at", models.DateTimeField(blank=True, null=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("prepared_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-period_start", "period_type"]},
        ),
        migrations.AddConstraint(
            model_name="stockstatement",
            constraint=models.UniqueConstraint(fields=("period_type", "period_start"), name="uniq_statement_period"),
        ),
    ]
