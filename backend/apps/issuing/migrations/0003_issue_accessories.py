from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("issuing", "0002_issue_receipt")]

    operations = [
        migrations.AddField(model_name="issue", name="accessories", field=models.JSONField(blank=True, default=list)),
    ]
