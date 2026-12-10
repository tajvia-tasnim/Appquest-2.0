from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0011_reminderlog")]
    operations = [
        migrations.AddField("user", "applink_id", models.CharField(blank=True, default="", max_length=255)),
    ]
