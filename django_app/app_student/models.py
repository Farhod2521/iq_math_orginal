from django.db import models
from django_app.app_user.models import Student, Teacher
from django_app.app_teacher.models import Topic, Question, Chapter
from django_app.app_management.models import Product, Coupon_Tutor_Student, Referral_Tutor_Student
from django_app.app_user.models import Subject
from django.utils import timezone
class Diagnost_Student(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, null=True)  
    chapters = models.ManyToManyField(Chapter, blank=True)  
    topic = models.ManyToManyField(Topic, blank=True)       
    level = models.PositiveIntegerField()
    result = models.JSONField()
    create_date =  models.DateTimeField(blank=True, null=True)
    def __str__(self):
        return f"{self.student.full_name} - {self.subject}"



class ChapterProgress(models.Model):
    user = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='chapter_progress')
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name='progress')
    progress_percentage = models.FloatField(default=0.0)  # 0 - 100

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user', 'chapter')
        verbose_name = "Bob bo'yicha yutuq"
        verbose_name_plural = "Boblar bo'yicha yutuqlar"

    def __str__(self):
        return f"{self.user} - {self.chapter.name} - {self.progress_percentage}%"

class TopicProgress(models.Model):
    user = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='topic_progress')
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='progress')
    score = models.FloatField(default=0.0)  # Testdagi ball (0 - 100)
    is_unlocked = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    # Urinishlar haqida qo'shimcha ma'lumot: sarflangan vaqt, oxirgi urinish natijasi va h.k.
    result = models.JSONField(null=True, blank=True, verbose_name="Urinishlar ma'lumoti")

    def __str__(self):
        return f"{self.user} - {self.topic.name} - {self.score}%"

    class Meta:
        verbose_name = "Mavzu bo'yicha yutuq"
        verbose_name_plural = "Mavzular bo'yicha yutuqlar"
        ordering = ['-completed_at']




class StudentScore(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    score = models.PositiveIntegerField(default=0)
    coin = models.PositiveIntegerField(default=0)
    som =  models.PositiveIntegerField(default=0)
    # Gol — balldan alohida hisob: kundalik kirish va haftalik testlar uchun (tarixi: StudentPointLog)
    gol = models.PositiveIntegerField(default=0, verbose_name="Gol")
    created_at = models.DateTimeField(auto_now_add=True)
    

    class Meta:
        unique_together = ('student',)
        verbose_name = "Talaba bali"
        verbose_name_plural = "Talabalar ballari"
        ordering = ['-score']

    def __str__(self):
        return f"{self.student.user.username} - {self.score} ball"



class ConversionHistory(models.Model):
    CONVERT_TYPE_CHOICES = (
        ('SCORE_TO_COIN', 'Ball → Tanga'),
        ('SCORE_TO_SOM', 'Ball → Soʻm'),
        ('COIN_TO_SOM', 'Tanga → Soʻm'),
    )

    STATUS_CHOICES = (
        ('pending', 'Kutilmoqda'),
        ('approved', 'Tasdiqlandi'),
        ('rejected', 'Rad etildi'),
    )

    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    conversion_type = models.CharField(max_length=20, choices=CONVERT_TYPE_CHOICES)
    amount_from = models.PositiveIntegerField()  # konvertatsiya qilingan miqdor (masalan: 30 ball)
    amount_to = models.PositiveIntegerField()    # natijada olingan miqdor (masalan: 2 tanga yoki 100 so'm)
    som_after = models.PositiveIntegerField(default=0, verbose_name="So'm balans (konvertatsiyadan keyin)")
    comment = models.TextField(blank=True, null=True, verbose_name="Izoh")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='approved')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "Konvertatsiya tarixi"
        verbose_name_plural = "Konvertatsiyalar tarixi"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.student.user.username} - {self.conversion_type} ({self.status})"


class StudentScoreLog(models.Model):
    AWARD_TYPE_CHOICES = (
        ('coin', 'Tanga'),
        ('score', 'Ball'),
    )

    student_score = models.ForeignKey(StudentScore, on_delete=models.CASCADE)
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    awarded_at = models.DateTimeField(auto_now_add=True)
    awarded_coin = models.BooleanField(default=False)
    award_type = models.CharField(
        max_length=5,
        choices=AWARD_TYPE_CHOICES,
        default='score',
        verbose_name="Mukofot turi"
    )

    class Meta:
        unique_together = ('student_score', 'question')
        verbose_name = "Ball olish tarixi"
        verbose_name_plural = "Ballar olish tarixi"
        ordering = ['-awarded_at']

    def __str__(self):
        return f"{self.student_score.student.full_name} - {self.award_type} - {self.question.id}"


class StudentDailyCoinLog(models.Model):
    """
    Har bir o"quvchi uchun kunlik yig'ilgan tanga soni."
    Admin panelda kun bo"yicha ko'rish va cheklash uchun ishlatiladi."
    """
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='daily_coin_logs',
        verbose_name="O'quvchi"
    )
    date = models.DateField(verbose_name="Sana")
    coin_count = models.PositiveIntegerField(default=0, verbose_name="Yig'ilgan tanga soni")

    class Meta:
        unique_together = ('student', 'date')
        verbose_name = "Kunlik tanga tarixi"
        verbose_name_plural = "Kunlik tanga tarixi"
        ordering = ['-date']

    def __str__(self):
        return f"{self.student.full_name} | {self.date} | {self.coin_count} tanga"


class ProductExchange(models.Model):
    DELIVERY_STATUS = (
        ('new', 'Yangi kelgan xabar'),
        ('viewed', "Ko'rildi"),
        ('preparing', 'Tayyorlanmoqda'),
        ('delivering', 'Yetkazilmoqda'),
        ('delivered', 'Yetkazib berildi'),
        ('confirmed', "O'quvchi tasdiqladi"),
    )

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='product_exchanges')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    used_coin = models.PositiveIntegerField()

    # Mentor o'zgartiradigan status
    delivery_status = models.CharField(
        max_length=20,
        choices=DELIVERY_STATUS,
        default='new',
        verbose_name="Tovar holati"
    )

    # O'quvchi tasdiqlaganmi
    is_confirmed_by_student = models.BooleanField(default=False)

    # Qachon tasdiqlagan
    confirmed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Mahsulotga almashtirish"
        verbose_name_plural = "Mahsulotga almashtirishlar"

    def __str__(self):
        return f"{self.student.full_name} → {self.product.name} ({self.used_coin} ball)"


class SomTransferLog(models.Model):
    """
    Student ↔ Student so"m o'tkazish logi."
    - is_confirmed=False  →  OTP kutilmoqda (pending)
    - is_confirmed=True   →  Tasdiqlangan, so"m o'tkazilgan"
    - is_expired=True     →  Muddati o'tgan yoki bekor qilingan
    """
    sender   = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='sent_transfers',    verbose_name="Yuboruvchi")
    receiver = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='received_transfers', verbose_name="Qabul qiluvchi")
    amount   = models.PositiveIntegerField(verbose_name="O'tkazilgan so'm")

    otp_code     = models.CharField(max_length=5, verbose_name="OTP kod")
    is_confirmed = models.BooleanField(default=False, verbose_name="Tasdiqlandi")
    is_expired   = models.BooleanField(default=False, verbose_name="Muddati o'tgan")

    created_at   = models.DateTimeField(auto_now_add=True, verbose_name="So'rov vaqti")
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name="Tasdiq vaqti")

    def __str__(self):
        return f"{self.sender.full_name} → {self.receiver.full_name} | {self.amount} so'm"

    class Meta:
        verbose_name = "So'm o'tkazish"
        verbose_name_plural = "So'm o'tkazishlar"
        ordering = ['-created_at']


class TopicHelpRequestIndependent(models.Model):
    STATUS_CHOICES = [
        ('sent', "Yuborilgan"),
        ('seen', "Ko'rildi"),
        ('reviewing', "Ko'rib chiqilmoqda"),
        ('answered', "Javob berildi"),
        ('closed', "Yopildi / Yakunlandi"),
        ('rejected', "Rad etildi"),
    ]
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='student_results')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    chapters = models.ManyToManyField(Chapter)
    topics = models.ManyToManyField(Topic)
    level = models.PositiveSmallIntegerField(default=1)
    question_json = models.JSONField()
    result_json = models.JSONField()

    teacher = models.ForeignKey(
        Teacher,
        on_delete=models.PROTECT,
        verbose_name="Tekshiruvchi o'qituvchi",
        null=True,
        blank=True
    )

    commit = models.TextField(null=True, blank=True, verbose_name="O'qituvchi izohi")
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name="Tekshirilgan vaqt")
    created_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='sent',
        verbose_name="Savol holati"
    )
    is_seen = models.BooleanField(default=False, verbose_name="Ko'rildi")

    def __str__(self):
        return f"{self.student} - {self.subject}"



class StudentReferral(models.Model):
    referrer = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='referred_students')  # Taklif qilgan
    referred = models.OneToOneField(Student, on_delete=models.CASCADE, related_name='referred_by')     # Yangi ro'yxatdan o'tgan
    referred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Student referali"
        verbose_name_plural = "Student referallari"

    def __str__(self):
        return f"{self.referred.full_name} ← {self.referrer.full_name}"
    


class HelpRequestMessageLog(models.Model):
    help_request = models.ForeignKey(
        TopicHelpRequestIndependent,
        on_delete=models.CASCADE,
        related_name='message_logs'
    )
    chat_id = models.BigIntegerField()
    message_id = models.BigIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('help_request', 'chat_id')




class StudentCouponTransaction(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='used_student', verbose_name="Kuponni ishlatgan student")
    by_student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='coupon_transactions_student', verbose_name="Kupon egasi (Tutor)")
    coupon = models.ForeignKey(Coupon_Tutor_Student, on_delete=models.CASCADE, related_name='student_transactions', verbose_name="Kupon kodi")
    payment_amount = models.DecimalField(max_digits=12, decimal_places=2, verbose_name="To'lov summasi")
    cashback_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, verbose_name="Studentga berilgan keshbek")
    used_at = models.DateTimeField(auto_now_add=True, verbose_name="Kupon ishlatilgan sana")

    class Meta:
        verbose_name = "Tutor kupon tranzaksiyasi"
        verbose_name_plural = "Tutor kupon tranzaksiyalari"

    def __str__(self):
        return f"{self.student} → {self.coupon.code} ({self.payment_amount} so'm)"
    
class StudentReferralTransaction(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='used_student_referrals',
        verbose_name="Referal link orqali kelgan student"
    )
    by_student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='referral_transactions_student',
        verbose_name="Referal link egasi (student)"
    )
    payment_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="To'lov summasi"
    )
    bonus_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name="Studentga berilgan bonus"
    )
    used_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Referal ishlatilgan sana"
    )

    class Meta:
        verbose_name = "Student referal tranzaksiyasi"
        verbose_name_plural = "Student referal tranzaksiyalari"

    def __str__(self):
        return f"{self.student} → {self.referral.code} ({self.payment_amount} so'm)"


class Achievement(models.Model):
    """
    Yutuq (badge). Admin panelda rasm, uz/ru matn va shart bilan yaratiladi.
    O'quvchining ko'rsatkichi (condition_type bo'yicha) threshold ga yetganda yutuq beriladi.
    """
    CONDITION_TYPES = (
        ("topics_completed", "O'zlashtirilgan mavzular soni (ball ≥ 80)"),
        ("correct_answers", "To'g'ri yechilgan savollar soni"),
        ("streak_days", "Ketma-ket faol kunlar (seriya)"),
        ("active_days_30", "So'nggi 30 kundagi faol kunlar soni"),
        ("subject_mastery", "Fan bo'yicha o'zlashtirish foizi (fan tanlanmasa — eng yaxshi fan)"),
        ("diagnostics_taken", "Topshirilgan diagnostikalar soni"),
        ("diagnostic_score", "Diagnostikadagi eng yuqori natija (%)"),
        ("total_score", "To'plangan ballar"),
        ("total_coins", "To'plangan tangalar"),
    )

    code = models.SlugField(
        max_length=50, unique=True, null=True, blank=True, verbose_name="Kod",
        help_text="Skript orqali yaratilgan yutuqlarni aniqlash uchun (masalan: topics_1). Admin uchun shart emas.",
    )
    # O'quvchi ko'radigan qism: qisqa nom va bir jumlalik izoh
    title_uz = models.CharField(max_length=120, verbose_name="Nomi (uz)")
    title_ru = models.CharField(max_length=120, verbose_name="Nomi (ru)")
    description_uz = models.CharField(max_length=255, blank=True, default="", verbose_name="Tavsif (uz)")
    description_ru = models.CharField(max_length=255, blank=True, default="", verbose_name="Tavsif (ru)")
    # Mentor (o'qituvchi) ko'radigan qism: yutuq nima uchun va qanday hisoblanib berilishi
    mentor_description_uz = models.TextField(blank=True, default="", verbose_name="Mentor uchun izoh (uz)")
    mentor_description_ru = models.TextField(blank=True, default="", verbose_name="Mentor uchun izoh (ru)")
    image = models.ImageField(upload_to="achievements/", verbose_name="Rasm (badge)")
    condition_type = models.CharField(max_length=30, choices=CONDITION_TYPES, verbose_name="Shart turi")
    threshold = models.PositiveIntegerField(
        default=1,
        verbose_name="Qiymat",
        help_text="Ko'rsatkich shu qiymatga yetganda yutuq beriladi (foizli shartlarda 0–100).",
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name="Fan",
        help_text="Faqat \"fan bo'yicha o'zlashtirish\" sharti uchun. Bo'sh qolsa — o'quvchining eng yaxshi fani olinadi.",
    )
    order = models.PositiveIntegerField(default=0, verbose_name="Tartib")
    is_active = models.BooleanField(default=True, verbose_name="Faol")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Yutuq"
        verbose_name_plural = "Yutuqlar"
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.title_uz} ({self.get_condition_type_display()} ≥ {self.threshold})"

    PERCENT_CONDITIONS = ("subject_mastery", "diagnostic_score")

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.condition_type in self.PERCENT_CONDITIONS and self.threshold > 100:
            raise ValidationError({"threshold": "Foizli shart uchun qiymat 0–100 oralig'ida bo'lishi kerak."})
        if self.threshold < 1:
            raise ValidationError({"threshold": "Qiymat kamida 1 bo'lishi kerak."})


class StudentAchievement(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="achievements", verbose_name="O'quvchi")
    achievement = models.ForeignKey(Achievement, on_delete=models.CASCADE, related_name="awards", verbose_name="Yutuq")
    awarded_at = models.DateTimeField(auto_now_add=True, verbose_name="Olingan vaqti")
    # O'quvchi oynada "Yutuqni olish" ni bosgan vaqt. Bo'sh bo'lsa — keyingi kirishda oyna chiqadi
    claimed_at = models.DateTimeField(null=True, blank=True, verbose_name="O'quvchi ko'rib olgan vaqti")

    class Meta:
        verbose_name = "O'quvchi yutug'i"
        verbose_name_plural = "O'quvchilar yutuqlari"
        unique_together = ("student", "achievement")
        ordering = ["-awarded_at"]

    def __str__(self):
        return f"{self.student.full_name} — {self.achievement.title_uz}"


class StudentPointLog(models.Model):
    """
    Gol tarixi: o'quvchi qayerdan (manba), qachon va qancha gol olgani.
    Gol — balldan (StudentScore.score) alohida; jami StudentScore.gol'da.
      - daily_login: kundalik kirish (ketma-ketlik kuni 1..7 → 1..7 gol), kuniga bir marta
      - weekly_test: haftalik (liga) test natijasi, ref = urinish id — bir test uchun bir marta
      - lesson: mavzu misollari — har bir yangi yechilgan misol uchun 1 gol (ball/tangadan tashqari)
    """
    SOURCE_DAILY_LOGIN = "daily_login"
    SOURCE_WEEKLY_TEST = "weekly_test"
    SOURCE_LESSON = "lesson"
    SOURCE_CHOICES = (
        (SOURCE_DAILY_LOGIN, "Kundalik kirish"),
        (SOURCE_WEEKLY_TEST, "Haftalik test"),
        (SOURCE_LESSON, "Mavzu misollari"),
    )

    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="point_logs", verbose_name="O'quvchi"
    )
    source = models.CharField(max_length=30, choices=SOURCE_CHOICES, verbose_name="Manba")
    gol = models.PositiveIntegerField(verbose_name="Gol")
    date = models.DateField(verbose_name="Sana (mahalliy)")
    # Manba obyekti (haftalik test: LigaAttempt id); kundalik kirishda bo'sh
    ref = models.CharField(max_length=50, blank=True, default="", verbose_name="Manba ID")
    # Kundalik kirish: ketma-ketlikning nechanchi kuni (1..7)
    streak_day = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Ketma-ketlik kuni")
    gol_after = models.PositiveIntegerField(default=0, verbose_name="Jami gol (keyin)")
    comment = models.CharField(max_length=255, blank=True, default="", verbose_name="Izoh")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Vaqti")

    class Meta:
        verbose_name = "Gol tarixi"
        verbose_name_plural = "Gol tarixi"
        ordering = ["-created_at"]
        constraints = [
            # Kundalik kirish — kuniga bir marta
            models.UniqueConstraint(
                fields=["student", "source", "date"],
                condition=models.Q(source="daily_login"),
                name="uniq_gol_daily_login",
            ),
            # Boshqa manbalar — bitta obyekt (masalan test urinishi) uchun bir marta
            models.UniqueConstraint(
                fields=["student", "source", "ref"],
                condition=~models.Q(ref=""),
                name="uniq_gol_source_ref",
            ),
        ]
        indexes = [models.Index(fields=["student", "source", "-date"], name="student_point_log_idx")]

    def __str__(self):
        return f"{self.student.full_name} | {self.get_source_display()} | +{self.gol} gol | {self.date}"


class StudentWalletLog(models.Model):
    """
    O'quvchining umumiy hamyon tarixi: ball, tanga, so'm va gol bo'yicha har bir kirim/chiqim.
    Balans o'zgaradigan har bir joy yozuv qo'shadi (app_student/wallet.py → log_wallet).
    amount — ishorali: kirim musbat, chiqim manfiy. balance_after — amaldan keyingi qoldiq.
    """
    CURRENCY_SCORE = "score"
    CURRENCY_COIN = "coin"
    CURRENCY_SOM = "som"
    CURRENCY_GOL = "gol"
    CURRENCY_CHOICES = (
        (CURRENCY_SCORE, "Ball"),
        (CURRENCY_COIN, "Tanga"),
        (CURRENCY_SOM, "So'm"),
        (CURRENCY_GOL, "Gol"),
    )

    SOURCE_DAILY_LOGIN = "daily_login"
    SOURCE_LESSON = "lesson"
    SOURCE_WEEKLY_TEST = "weekly_test"
    SOURCE_BATTLE = "battle"
    SOURCE_REWARD = "reward"
    SOURCE_FINE = "fine"
    SOURCE_CONVERT = "convert"
    SOURCE_SHOP = "shop"
    SOURCE_BOOK = "book"
    SOURCE_TRANSFER = "transfer"
    SOURCE_OTHER = "other"
    SOURCE_CHOICES = (
        (SOURCE_DAILY_LOGIN, "Kundalik kirish"),
        (SOURCE_LESSON, "Dars"),
        (SOURCE_WEEKLY_TEST, "Haftalik test"),
        (SOURCE_BATTLE, "O'yin"),
        (SOURCE_REWARD, "Rag'bat"),
        (SOURCE_FINE, "Jarima"),
        (SOURCE_CONVERT, "Almashtirish"),
        (SOURCE_SHOP, "Do'kon"),
        (SOURCE_BOOK, "Kitob"),
        (SOURCE_TRANSFER, "O'tkazma"),
        (SOURCE_OTHER, "Boshqa"),
    )

    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, related_name="wallet_logs", verbose_name="O'quvchi"
    )
    currency = models.CharField(max_length=10, choices=CURRENCY_CHOICES, verbose_name="Turi")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, verbose_name="Bo'lim (manba)")
    amount = models.IntegerField(verbose_name="Miqdor")
    balance_after = models.IntegerField(null=True, blank=True, verbose_name="Qoldiq")
    description = models.CharField(max_length=255, blank=True, default="", verbose_name="Tavsif")
    ref = models.CharField(max_length=50, blank=True, default="", verbose_name="Bog'liq yozuv")
    created_at = models.DateTimeField(default=timezone.now, db_index=True, verbose_name="Vaqti")

    def __str__(self):
        sign = "+" if self.amount > 0 else ""
        return f"{self.student} | {self.get_source_display()} | {sign}{self.amount} {self.get_currency_display()}"

    class Meta:
        verbose_name = "Hamyon tarixi"
        verbose_name_plural = "Hamyon tarixi"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["student", "currency", "-created_at"], name="student_wallet_log_idx"),
        ]
