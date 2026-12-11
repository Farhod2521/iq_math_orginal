from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('app_payments', '0019_payment_liga_season_payment_purpose'),
    ]

    operations = [
        migrations.CreateModel(
            name='TariffFeatureSetting',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('start_all_classes', models.BooleanField(default=False, help_text="O'chirilgan bo'lsa — faqat o'quvchi tanlagan sinf ochiq", verbose_name="Start: barcha sinflar ko'rinsin")),
                ('start_chat', models.BooleanField(default=True, verbose_name="Start: chat ko'rinsin")),
                ('start_send_to_mentor', models.BooleanField(default=False, verbose_name="Start: mentorga savol yuborish")),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name="Oxirgi o'zgarish")),
            ],
            options={
                'verbose_name': 'Tarif imkoniyatlari (Boshqaruv)',
                'verbose_name_plural': 'Tarif imkoniyatlari (Boshqaruv)',
            },
        ),
    ]
