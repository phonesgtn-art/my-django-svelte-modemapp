from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("customers", "0001_initial")]

    operations = [
        migrations.AddField(model_name="office", name="code", field=models.CharField(blank=True, help_text="Department code printed on advice notes.", max_length=20)),
        migrations.AddField(model_name="customer", name="designation", field=models.CharField(blank=True, max_length=100)),
        migrations.AddField(model_name="customer", name="bps", field=models.CharField(blank=True, help_text="Basic pay scale of the subscriber.", max_length=10)),
        migrations.AddField(model_name="dslservice", name="bandwidth_mbps", field=models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField(model_name="dslservice", name="package", field=models.CharField(blank=True, max_length=50)),
        migrations.AddField(model_name="dslservice", name="msag_location", field=models.CharField(blank=True, max_length=100)),
        migrations.AddField(model_name="dslservice", name="slot_port", field=models.CharField(blank=True, max_length=50)),
        migrations.AddField(model_name="dslservice", name="file_no", field=models.CharField(blank=True, max_length=50)),
        migrations.AddField(model_name="dslservice", name="activation_date", field=models.DateField(blank=True, null=True)),
        migrations.AlterField(
            model_name="dslservice",
            name="service_type",
            field=models.CharField(choices=[("internet", "DSL internet"), ("intranet", "Intranet"), ("gpon", "GPON"), ("cir", "CIR")], default="internet", max_length=10),
        ),
    ]
