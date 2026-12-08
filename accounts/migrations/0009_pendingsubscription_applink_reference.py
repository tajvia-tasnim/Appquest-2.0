from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0008_remove_interestedunit_uniq_user_unit_interest_and_more'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='pendingsubscription',
            name='otp_hash',
        ),
        migrations.AddField(
            model_name='pendingsubscription',
            name='reference_no',
            field=models.CharField(blank=True, default='', max_length=100),
        ),
    ]