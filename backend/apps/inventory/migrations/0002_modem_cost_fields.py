import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="modem",
            name="unit_cost",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, validators=[django.core.validators.MinValueValidator(0)]),
        ),
        migrations.AddField(model_name="modem", name="supplier", field=models.CharField(blank=True, max_length=150)),
        migrations.AddField(
            model_name="modem",
            name="grn_no",
            field=models.CharField(blank=True, help_text="Goods receipt note or invoice number.", max_length=60),
        ),
    ]
