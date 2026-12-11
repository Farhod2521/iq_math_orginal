"""
Demo darslar: obunasi (pullik yoki tekin sinov) bo'lmagan o'quvchiga har bir sinfda
dastlabki DEMO_TOPICS_PER_CLASS ta mavzu bepul ochiladi.

Tartib: fan (order) -> bob (order) -> mavzu (order). Ya'ni sinfning birinchi fanidagi
birinchi ikki mavzu bepul bo'ladi.
"""
from django.utils.timezone import now

from django_app.app_payments.models import Subscription
from django_app.app_teacher.models import Topic

DEMO_TOPICS_PER_CLASS = 2


def student_has_full_access(student):
    """Pullik obuna yoki tekin sinov muddati hozir amalda bo'lsa — True."""
    if student is None:
        return False
    try:
        sub = student.subscription
    except Subscription.DoesNotExist:
        return False
    current = now()
    return bool(sub.start_date and sub.end_date and sub.start_date <= current <= sub.end_date)


def student_is_pro(student):
    """Joriy tarif Start Pro'mi (/payments/subscription/trial_days/ dagi `is_pro` bilan bir xil):
    oxirgi muvaffaqiyatli to'lov tarifi nomida "pro" bo'lsa — Pro; to'lov bo'lmasa (sinov) —
    admin sozlamasidagi default tarif. Obuna amalda ekanligi bu yerda tekshirilmaydi."""
    if student is None:
        return False
    from django_app.app_payments.models import Payment, SubscriptionSetting
    from django_app.app_payments.views import _payment_plan

    last_payment = (
        Payment.objects.filter(student=student, status="success")
        .order_by('-payment_date', '-created_at')
        .first()
    )
    if last_payment:
        plan = _payment_plan(last_payment)
        if plan:
            return "pro" in (plan.name_uz or plan.name or "").lower()
    setting = SubscriptionSetting.objects.first()
    default_tariff = getattr(setting, "default_tariff", None) or SubscriptionSetting.TARIFF_START_PRO
    return default_tariff == SubscriptionSetting.TARIFF_START_PRO


def start_subject_id(student, is_pro=None):
    """Oddiy Start tarifida ochiq yagona fan — o'quvchi tanlagan fan (Student.class_name).
    Start Pro bo'lsa, mentor "Boshqaruv"da "Barcha sinflar ko'rinsin"ni yoqqan bo'lsa
    yoki fan tanlanmagan bo'lsa — None (cheklov yo'q)."""
    if student is None:
        return None
    if is_pro is None:
        is_pro = student_is_pro(student)
    if is_pro:
        return None
    from django_app.app_payments.models import TariffFeatureSetting
    if TariffFeatureSetting.get_solo().start_all_classes:
        return None
    return student.class_name_id


def student_can_open_subject(student, subject_id):
    """Obuna amalda va (Start Pro yoki Start'da tanlangan fan) bo'lsa — True."""
    if not student_has_full_access(student):
        return False
    allowed = start_subject_id(student)
    return allowed is None or allowed == subject_id


def demo_topic_ids_for_class(class_id):
    """Sinfdagi bepul demo mavzular ID lari (set)."""
    if not class_id:
        return set()
    ids = (
        Topic.objects.filter(
            chapter__subject__classes_id=class_id,
            chapter__subject__active=True,
        )
        .order_by(
            'chapter__subject__order', 'chapter__subject_id',
            'chapter__order', 'chapter_id',
            'order', 'id',
        )
        .values_list('id', flat=True)[:DEMO_TOPICS_PER_CLASS]
    )
    return set(ids)


def demo_topic_ids_for_topic(topic):
    """Mavzu qaysi sinfga tegishli bo'lsa — o'sha sinfning demo mavzulari."""
    subject = getattr(getattr(topic, 'chapter', None), 'subject', None)
    return demo_topic_ids_for_class(getattr(subject, 'classes_id', None))


def is_topic_available(user, topic):
    """Talaba shu mavzuni ochishi mumkinmi (obuna yoki demo)."""
    if getattr(user, 'role', None) != 'student':
        return True
    student = getattr(user, 'student_profile', None)
    subject_id = getattr(getattr(topic, 'chapter', None), 'subject_id', None)
    if student_can_open_subject(student, subject_id):
        return True
    return topic.id in demo_topic_ids_for_topic(topic)
