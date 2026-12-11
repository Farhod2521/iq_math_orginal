from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app_payments', '0020_tarifffeaturesetting'),
    ]

    operations = [
        migrations.AddField(
            model_name='tarifffeaturesetting',
            name='snow_effect',
            field=models.BooleanField(default=False, verbose_name='Mobil: qor effekti'),
        ),
    ]
