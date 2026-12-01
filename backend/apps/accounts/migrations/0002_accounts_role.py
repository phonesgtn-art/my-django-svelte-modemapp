from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(choices=[("admin", "Administrator"), ("store_keeper", "Store keeper"), ("engineer", "Engineer"), ("accounts", "Accounts officer"), ("auditor", "Read-only auditor")], default="auditor", max_length=20),
        ),
    ]
