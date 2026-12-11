from django.db import models
from django_app.app_user.models import Student
from django_app.app_management.models import Coupon_Tutor_Student

class SubscriptionSetting(models.Model):
    TARIFF_START = "start"
    TARIFF_START_PRO = "start_pro"
    TARIFF_CHOICES = (
        (TARIFF_START, "Start"),
        (TARIFF_START_PRO, "Start Pro"),
    )

    free_trial_days = models.PositiveIntegerField(default=7, verbose_name="Tekin muddat (kun)")
    # Sinov muddatidagi (hali to'lov qilmagan) o'quvchiga qaysi tarif imkoniyatlari ochiladi
    default_tariff = models.CharField(
        max_length=20,
        choices=TARIFF_CHOICES,
        default=TARIFF_START_PRO,
        verbose_name="Sinov muddatidagi tarif (default)",
    )

    def __str__(self):
        return f"Tekin muddat: {self.free_trial_days} kun ({self.get_default_tariff_display()})"
    
    class Meta:
        verbose_name = "Obuna sozlamasi"
        verbose_name_plural = "Obuna sozlamalari"


class TariffFeatureSetting(models.Model):
    """Mentor "Boshqaruv" sahifasidagi tugmalar — oddiy Start tarifida qaysi imkoniyatlar ochiq.
    Start Pro'da hammasi doim ochiq. Yagona yozuv (get_solo). Default qiymatlar avvalgi holat bilan bir xil."""

    start_all_classes = models.BooleanField(
        default=False,
        verbose_name="Start: barcha sinflar ko'rinsin",
        help_text="O'chirilgan bo'lsa — faqat o'quvchi tanlagan sinf ochiq",
    )
    start_chat = models.BooleanField(default=True, verbose_name="Start: chat ko'rinsin")
    start_send_to_mentor = models.BooleanField(default=False, verbose_name="Start: mentorga savol yuborish")
    # "Effekt" bo'limi: mobil ilovada qor yog'ishi (barcha foydalanuvchilar uchun)
    snow_effect = models.BooleanField(default=False, verbose_name="Mobil: qor effekti")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Oxirgi o'zgarish")

    @classmethod
    def get_solo(cls):
        """Yozuv bo'lmasa — saqlanmagan default obyekt (o'qish uchun)."""
        return cls.objects.order_by("id").first() or cls()

    def __str__(self):
        return "Tarif imkoniyatlari"

    class Meta:
        verbose_name = "Tarif imkoniyatlari (Boshqaruv)"
        verbose_name_plural = "Tarif imkoniyatlari (Boshqaruv)"



class Subscription(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='subscription')
    start_date = models.DateTimeField(auto_now_add=True)
    end_date = models.DateTimeField()
    next_payment_date = models.DateTimeField(null=True, blank=True, verbose_name="Keyingi to'lov muddati")

    is_paid = models.BooleanField(default=False, verbose_name="To'langanmi")

    def __str__(self):
        paid = "To'langan" if self.is_paid else "Tekin"
        return f"{self.student.full_name} - {paid}"

    class Meta:
        verbose_name = "Obuna"
        verbose_name_plural = "Obunalar"


class Payment(models.Model):
    store_id = models.CharField(max_length=100, null=True, blank=True, verbose_name="Multicard ID raqami")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="payments")
    invoice_uuid = models.CharField(max_length=100, null=True, blank=True, verbose_name="Invoys ID raqami")
    uuid = models.CharField(max_length=100, null=True, blank=True, verbose_name="To'lov tranzaksiyasining ID raqami")
    billing_id = models.CharField(max_length=100, null=True, blank=True, verbose_name="Hamkor billing tizimidagi tranzaksiyaning ID raqami")
    sign = models.CharField(max_length=100, null=True, blank=True, verbose_name="MD5 HASH")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="To'lov summasi")
    original_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="Chegirmasiz summa")
    transaction_id = models.CharField(max_length=100, verbose_name="Tranzaksiya ID")
    status = models.CharField(max_length=20, choices=[
        ("pending", "Kutilmoqda"),
        ("success", "Muvaffaqiyatli"),
        ("failed", "Muvaffaqiyatsiz")
    ], default="pending", verbose_name="Holat")
    payment_gateway = models.CharField(max_length=50, null=True, blank=True, verbose_name="To'lov tizimi")
    receipt_url = models.URLField(null=True, blank=True, verbose_name="To'lov chek havolasi")
    card_pan = models.CharField(max_length=32, null=True, blank=True, verbose_name="Karta raqami (yashirilgan)")
    # Ota-ona farzandi uchun to'lagan bo'lsa — kim to'lagani (o'quvchi o'zi to'lasa bo'sh)
    paid_by_parent = models.ForeignKey(
        "app_user.Parent", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="child_payments", verbose_name="To'lagan ota-ona"
    )
    
    # Coupon related fields
    coupon = models.ForeignKey(Coupon_Tutor_Student, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Ishlatilgan kupon")
    coupon_type = models.CharField(max_length=10, choices=[
        ('tutor', 'Tutor'),
        ('student', 'Student'),
        ('system', 'System')
    ], null=True, blank=True, verbose_name="Kupon turi")
    discount_percent = models.PositiveIntegerField(default=0, verbose_name="Chegirma foizi")
    subscription_months = models.PositiveIntegerField(default=1, verbose_name="Obuna muddati (oy)")
    # Qaysi tarif (Start / Start Pro) uchun to'langan — bir muddatda bir nechta tarif bo'lgani uchun
    plan = models.ForeignKey(
        "SubscriptionPlan", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="payments", verbose_name="Tarif"
    )
    
    # To'lov nima uchun: obuna (tarif) yoki liga kirish to'lovi
    PURPOSE_SUBSCRIPTION = "subscription"
    PURPOSE_LIGA = "liga"
    purpose = models.CharField(
        max_length=20,
        choices=[(PURPOSE_SUBSCRIPTION, "Obuna"), (PURPOSE_LIGA, "Liga")],
        default=PURPOSE_SUBSCRIPTION,
        db_index=True,
        verbose_name="To'lov maqsadi",
    )
    liga_season = models.ForeignKey(
        "app_liga.LigaSeason", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="entry_payments", verbose_name="Liga mavsumi",
    )

    # Cashback fields
    student_cashback_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name="Studentga keshbek")
    teacher_cashback_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name="Teacherga keshbek")
    
    # Date fields - default qiymatlarni to'g'rilaymiz
    payment_date = models.DateTimeField(null=True, blank=True, verbose_name="To'lov sanasi")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Yaratilgan sana")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Yangilangan sana")

    def __str__(self):
        return f"{self.student.full_name} - {self.amount} - {self.status}"

    class Meta:
        verbose_name = "To'lov"
        verbose_name_plural = "To'lovlar"
        ordering = ['-created_at']





class SubscriptionCategory(models.Model):
    title = models.CharField(
        max_length=100,
        verbose_name="Kategoriya nomi"
    )
    slug = models.SlugField(
        max_length=100,
        unique=True,
        verbose_name="Slug"
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Faolmi"
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Yaratilgan vaqti"
    )

    class Meta:
        verbose_name = "Obuna kategoriyasi"
        verbose_name_plural = "Obuna kategoriyalari"

    def __str__(self):
        return self.title

class SubscriptionBenefit(models.Model):
    title = models.CharField(
        max_length=255,
        verbose_name="Ustunlik nomi"
    )
    description = models.TextField(
        blank=True,
        null=True,
        verbose_name="Izoh (ixtiyoriy)"
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Faolmi"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "Kurs ustunligi"
        verbose_name_plural = "Kurs ustunliklari"


class SubscriptionPlan(models.Model):
    PLAN_CHOICES = (
        (1, '1 oylik'),
        (3, '3 oylik'),
        (6, '6 oylik'),
        (12, '12 oylik'),
    )

    name = models.CharField(
        max_length=500,
        null=True,
        blank=True,
        verbose_name="Tarif reja nomi"
    )

    category = models.ForeignKey(
        SubscriptionCategory,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="plans",
        verbose_name="Kategoriya (badge)"
    )

    months = models.PositiveIntegerField(
        choices=PLAN_CHOICES,
        verbose_name="Davomiylik (oy)"
    )

    benefits = models.ManyToManyField(
        SubscriptionBenefit,
        blank=True,
        related_name="plans",
        verbose_name="Kurs ustunliklari"
    )

    discount_percent = models.PositiveIntegerField(
        default=0,
        verbose_name="Chegirma foizi"
    )

    price_per_month = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name="Oyiga narx"
    )

    is_active = models.BooleanField(
        default=True,
        verbose_name="Faolmi"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def total_price(self):
        full_price = self.months * self.price_per_month
        discount_amount = (full_price * self.discount_percent) / 100
        return full_price - discount_amount

    def __str__(self):
        # Start / Start Pro farqlanishi uchun nomi ham ko'rsatiladi
        prefix = f"{self.name} — " if self.name else ""
        return f"{prefix}{self.get_months_display()} ({self.discount_percent}% chegirma)"

    class Meta:
        verbose_name = "Obuna rejasi"
        verbose_name_plural = "Obuna rejalar"
