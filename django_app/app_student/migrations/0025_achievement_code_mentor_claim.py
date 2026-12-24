import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Yutuqlar: skript uchun kod, mentor izohi, o'quvchi "olgan" vaqti; fan bo'yicha shartda fan ixtiyoriy."""

    dependencies = [
        ("app_student", "0024_pointlog_lesson_source"),
        ("app_user", "0021_alter_parentstudentrelation_options_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="achievement",
            name="code",
            field=models.SlugField(
                blank=True, null=True, unique=True, max_length=50, verbose_name="Kod",
                help_text="Skript orqali yaratilgan yutuqlarni aniqlash uchun (masalan: topics_1). Admin uchun shart emas.",
            ),
        ),
        migrations.AddField(
            model_name="achievement",
            name="mentor_description_uz",
            field=models.TextField(blank=True, default="", verbose_name="Mentor uchun izoh (uz)"),
        ),
        migrations.AddField(
            model_name="achievement",
            name="mentor_description_ru",
            field=models.TextField(blank=True, default="", verbose_name="Mentor uchun izoh (ru)"),
        ),
        migrations.AlterField(
            model_name="achievement",
            name="condition_type",
            field=models.CharField(
                choices=[
                    ("topics_completed", "O'zlashtirilgan mavzular soni (ball ≥ 80)"),
                    ("correct_answers", "To'g'ri yechilgan savollar soni"),
                    ("streak_days", "Ketma-ket faol kunlar (seriya)"),
                    ("active_days_30", "So'nggi 30 kundagi faol kunlar soni"),
                    ("subject_mastery", "Fan bo'yicha o'zlashtirish foizi (fan tanlanmasa — eng yaxshi fan)"),
                    ("diagnostics_taken", "Topshirilgan diagnostikalar soni"),
                    ("diagnostic_score", "Diagnostikadagi eng yuqori natija (%)"),
                    ("total_score", "To'plangan ballar"),
                    ("total_coins", "To'plangan tangalar"),
                ],
                max_length=30,
                verbose_name="Shart turi",
            ),
        ),
        migrations.AlterField(
            model_name="achievement",
            name="subject",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="app_user.subject",
                verbose_name="Fan",
                help_text="Faqat \"fan bo'yicha o'zlashtirish\" sharti uchun. Bo'sh qolsa — o'quvchining eng yaxshi fani olinadi.",
            ),
        ),
        migrations.AddField(
            model_name="studentachievement",
            name="claimed_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="O'quvchi ko'rib olgan vaqti"),
        ),
    ]
