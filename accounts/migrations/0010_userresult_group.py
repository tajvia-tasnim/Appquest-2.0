from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0009_pendingsubscription_applink_reference'),
    ]

    operations = [
        migrations.AddField(
            model_name='userresult',
            name='group',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
    ]