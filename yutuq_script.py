"""
Yutuqlar (Achievement) ni bazaga yozadi va o'quvchilarga tarix bo'yicha beradi.

Ishlatish (loyiha ildizida, venv yoqilgan holda):
    python yutuq_script.py               # yutuqlarni yaratadi/yangilaydi + barcha o'quvchilarni tekshiradi
    python yutuq_script.py --images      # rasmlarni ham qaytadan yuklaydi (rasm almashtirilgan bo'lsa)
    python yutuq_script.py --skip-award  # faqat yutuqlarni yozadi, o'quvchilarga bermaydi

Rasmlar: yutuqlar/1.png ... yutuqlar/15.png (tartib quyidagi ACHIEVEMENTS ro'yxati bilan bir xil).
Skript qayta ishga tushirilsa takror yaratmaydi — har bir yutuq `code` bo'yicha topiladi va yangilanadi.
O'quvchiga yutuq bir marta beriladi; u keyingi kirishda "Yutuqni olish" oynasini ko'radi.
"""
import io
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
IMAGES_DIR = BASE_DIR / "yutuqlar"
IMAGE_SIZE = 512  # saytda 48–200px ko'rsatiladi, 512 yetarli va yengil

sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", f"config.settings.{os.getenv('DJANGO_ENV', 'development')}")

import django  # noqa: E402

django.setup()

from django.core.files.base import ContentFile  # noqa: E402
from django.db import transaction  # noqa: E402
from PIL import Image  # noqa: E402

from django_app.app_student.achievements import check_achievements  # noqa: E402
from django_app.app_student.models import Achievement, StudentAchievement  # noqa: E402
from django_app.app_user.models import Student  # noqa: E402

# (rasm raqami, code, shart, qiymat, nom uz, nom ru, o'quvchi izohi uz, ru, mentor izohi uz, ru)
ACHIEVEMENTS = [
    (1, "topics_1", "topics_completed", 1,
     "Birinchi qadam", "Первый шаг",
     "Birinchi mavzuni o'zlashtirdingiz!", "Вы освоили первую тему!",
     "O'quvchi birinchi mavzuni 80% va undan yuqori ball bilan yakunlaganda beriladi. "
     "Platformada o'qishni boshlaganini bildiradi.",
     "Выдаётся, когда ученик впервые завершает тему с результатом 80% и выше. "
     "Означает, что ученик начал обучение на платформе."),
    (2, "topics_10", "topics_completed", 10,
     "Bilimdon", "Знаток",
     "10 ta mavzuni o'zlashtirdingiz.", "Вы освоили 10 тем.",
     "10 ta mavzu 80% va undan yuqori ball bilan o'zlashtirilganda beriladi. "
     "O'quvchi muntazam shug'ullanayotganini ko'rsatadi.",
     "Выдаётся за 10 тем, освоенных на 80% и выше. Показывает регулярные занятия."),
    (3, "topics_50", "topics_completed", 50,
     "Mavzular ustasi", "Мастер тем",
     "50 ta mavzuni o'zlashtirdingiz — zo'r natija!", "Вы освоили 50 тем — отличный результат!",
     "50 ta mavzu 80% va undan yuqori ball bilan o'zlashtirilganda beriladi. "
     "Eng yuqori bosqich: o'quvchi dasturning katta qismini puxta o'zlashtirgan.",
     "Выдаётся за 50 тем, освоенных на 80% и выше. Высший уровень: "
     "ученик глубоко освоил большую часть программы."),
    (4, "correct_100", "correct_answers", 100,
     "100 ta misol", "100 задач",
     "100 ta misolni to'g'ri yechdingiz.", "Вы правильно решили 100 задач.",
     "Mavzu misollaridan jami 100 tasi to'g'ri yechilganda beriladi "
     "(har bir savol faqat bir marta hisoblanadi).",
     "Выдаётся за 100 правильно решённых задач в темах (каждый вопрос считается один раз)."),
    (5, "correct_500", "correct_answers", 500,
     "Misol yechuvchi", "Решатель задач",
     "500 ta misolni to'g'ri yechdingiz.", "Вы правильно решили 500 задач.",
     "Mavzu misollaridan jami 500 tasi to'g'ri yechilganda beriladi. "
     "O'quvchi ko'p mashq qilayotganini bildiradi.",
     "Выдаётся за 500 правильно решённых задач. Показывает большой объём практики."),
    (6, "correct_2000", "correct_answers", 2000,
     "Matematik", "Математик",
     "2000 ta misolni to'g'ri yechdingiz — haqiqiy matematik!", "Вы решили 2000 задач — настоящий математик!",
     "Mavzu misollaridan jami 2000 tasi to'g'ri yechilganda beriladi. Eng yuqori bosqich.",
     "Выдаётся за 2000 правильно решённых задач. Высший уровень."),
    (7, "streak_3", "streak_days", 3,
     "3 kun ketma-ket", "3 дня подряд",
     "3 kun ketma-ket o'qidingiz.", "Вы занимались 3 дня подряд.",
     "O'quvchi 3 kun ketma-ket platformada faol bo'lganda beriladi (kirish, misol yechish, test yoki diagnostika). "
     "Tarix bo'yicha hisoblanadi: ilgari erishgan bo'lsa ham beriladi.",
     "Выдаётся, если ученик был активен 3 дня подряд (вход, задачи, тесты или диагностика). "
     "Считается по всей истории."),
    (8, "streak_7", "streak_days", 7,
     "Bir hafta", "Неделя",
     "7 kun ketma-ket o'qidingiz.", "Вы занимались 7 дней подряд.",
     "O'quvchi 7 kun ketma-ket platformada faol bo'lganda beriladi. Intizom va odat shakllanganini ko'rsatadi.",
     "Выдаётся за 7 дней активности подряд. Показывает сформированную привычку."),
    (9, "streak_30", "streak_days", 30,
     "Temir intizom", "Железная дисциплина",
     "30 kun ketma-ket o'qidingiz — ajoyib intizom!", "Вы занимались 30 дней подряд — отличная дисциплина!",
     "O'quvchi 30 kun ketma-ket, bir kun ham qoldirmay faol bo'lganda beriladi. Eng yuqori bosqich.",
     "Выдаётся за 30 дней активности подряд без пропусков. Высший уровень."),
    (10, "active30_15", "active_days_30", 15,
     "Faol o'quvchi", "Активный ученик",
     "30 kun ichida 15 kun o'qidingiz.", "Вы занимались 15 дней за 30 дней.",
     "Istalgan 30 kunlik davrda kamida 15 kun faol bo'lganda beriladi (ketma-ket bo'lishi shart emas).",
     "Выдаётся, если в любом 30-дневном периоде было не меньше 15 активных дней (не обязательно подряд)."),
    (11, "active30_25", "active_days_30", 25,
     "Har kuni shu yerda", "Каждый день здесь",
     "30 kun ichida 25 kun o'qidingiz.", "Вы занимались 25 дней за 30 дней.",
     "Istalgan 30 kunlik davrda kamida 25 kun faol bo'lganda beriladi. Deyarli har kuni shug'ullanadi.",
     "Выдаётся, если в любом 30-дневном периоде было не меньше 25 активных дней."),
    (12, "mastery_50", "subject_mastery", 50,
     "Fan yarmi", "Половина предмета",
     "Fanning yarmini o'zlashtirdingiz.", "Вы освоили половину предмета.",
     "O'quvchi biror fandagi barcha mavzularning 50% ini 80% va undan yuqori ball bilan o'zlashtirganda beriladi "
     "(o'quvchining eng yaxshi fani olinadi).",
     "Выдаётся, когда ученик освоил 50% тем какого-либо предмета на 80% и выше (берётся лучший предмет)."),
    (13, "mastery_100", "subject_mastery", 100,
     "Fan chempioni", "Чемпион предмета",
     "Fanni to'liq o'zlashtirdingiz!", "Вы полностью освоили предмет!",
     "O'quvchi biror fandagi barcha mavzularni 80% va undan yuqori ball bilan o'zlashtirganda beriladi. "
     "Eng yuqori bosqich.",
     "Выдаётся, когда ученик освоил все темы предмета на 80% и выше. Высший уровень."),
    (14, "diagnostic_1", "diagnostics_taken", 1,
     "O'zini sinadi", "Проверил себя",
     "Birinchi diagnostikani topshirdingiz.", "Вы прошли первую диагностику.",
     "O'quvchi birinchi diagnostika testini topshirganda beriladi. Bilim darajasi aniqlangan.",
     "Выдаётся за первую пройденную диагностику. Уровень знаний определён."),
    (15, "diagnostic_5", "diagnostics_taken", 5,
     "Tahlilchi", "Аналитик",
     "5 ta diagnostika topshirdingiz.", "Вы прошли 5 диагностик.",
     "O'quvchi 5 ta diagnostika testini topshirganda beriladi. O'z bilimini muntazam tekshirib boradi.",
     "Выдаётся за 5 пройденных диагностик. Ученик регулярно проверяет свои знания."),
]


def badge_bytes(path: Path) -> bytes:
    """PNG ni kvadrat 512px WebP ga aylantiradi (shaffof fon saqlanadi)."""
    with Image.open(path) as img:
        img = img.convert("RGBA")
        img.thumbnail((IMAGE_SIZE, IMAGE_SIZE), Image.LANCZOS)
        canvas = Image.new("RGBA", (IMAGE_SIZE, IMAGE_SIZE), (0, 0, 0, 0))
        canvas.paste(img, ((IMAGE_SIZE - img.width) // 2, (IMAGE_SIZE - img.height) // 2), img)
        out = io.BytesIO()
        canvas.save(out, format="WEBP", quality=90, method=6)
        return out.getvalue()


def upsert_achievements(reload_images: bool) -> list:
    missing = [n for n, *_ in ACHIEVEMENTS if not (IMAGES_DIR / f"{n}.png").exists()]
    if missing:
        sys.exit(f"Rasm topilmadi: {', '.join(f'yutuqlar/{n}.png' for n in missing)}")

    saved = []
    for (number, code, condition, threshold, title_uz, title_ru,
         desc_uz, desc_ru, mentor_uz, mentor_ru) in ACHIEVEMENTS:
        achievement = Achievement.objects.filter(code=code).first()
        created = achievement is None
        if created:
            achievement = Achievement(code=code)

        achievement.condition_type = condition
        achievement.threshold = threshold
        achievement.subject = None
        achievement.title_uz = title_uz
        achievement.title_ru = title_ru
        achievement.description_uz = desc_uz
        achievement.description_ru = desc_ru
        achievement.mentor_description_uz = mentor_uz
        achievement.mentor_description_ru = mentor_ru
        achievement.order = number
        achievement.is_active = True

        if created or reload_images or not achievement.image:
            if achievement.image:
                achievement.image.delete(save=False)
            achievement.image.save(f"{code}.webp", ContentFile(badge_bytes(IMAGES_DIR / f"{number}.png")), save=False)

        achievement.save()
        saved.append(achievement)
        print(f"  {'+ yaratildi ' if created else '~ yangilandi'}  #{number:<2} {title_uz:<20} "
              f"({condition} ≥ {threshold})")
    return saved


def award_all_students() -> None:
    students = Student.objects.all().only("id", "full_name")
    total = students.count()
    print(f"\n{total} ta o'quvchi tekshirilmoqda (tarix bo'yicha)...")
    started = time.monotonic()
    awarded_total = students_with_new = errors = 0

    for index, student in enumerate(students.iterator(chunk_size=200), start=1):
        try:
            with transaction.atomic():
                awarded = check_achievements(student)
        except Exception as exc:  # noqa: BLE001 — bitta o'quvchi xatosi butun jarayonni to'xtatmasin
            errors += 1
            print(f"  ! {student.id} ({student.full_name}): {exc}")
            continue
        if awarded:
            students_with_new += 1
            awarded_total += len(awarded)
        if index % 200 == 0 or index == total:
            print(f"  {index}/{total} tekshirildi — {awarded_total} ta medal berildi")

    print(f"\nTayyor: {students_with_new} ta o'quvchiga jami {awarded_total} ta yangi medal berildi "
          f"({time.monotonic() - started:.0f} soniya, xatolar: {errors}).")


def print_summary() -> None:
    print("\nYutuqlar bo'yicha:")
    for achievement in Achievement.objects.filter(code__isnull=False).order_by("order"):
        count = StudentAchievement.objects.filter(achievement=achievement).count()
        print(f"  #{achievement.order:<2} {achievement.title_uz:<20} — {count} ta o'quvchi")
    others = Achievement.objects.filter(code__isnull=True, is_active=True)
    if others.exists():
        print("\nDiqqat: admin panelda qo'lda yaratilgan boshqa faol yutuqlar ham bor:")
        for achievement in others:
            print(f"  - id={achievement.id} {achievement.title_uz}")


def main() -> None:
    args = set(sys.argv[1:])
    print("Yutuqlar yozilmoqda...")
    upsert_achievements(reload_images="--images" in args)
    if "--skip-award" not in args:
        award_all_students()
    print_summary()


if __name__ == "__main__":
    main()
