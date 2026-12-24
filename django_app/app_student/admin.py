from django.contrib import admin
from .models import Diagnost_Student, TopicProgress, StudentScore, StudentScoreLog, ChapterProgress, ProductExchange, TopicHelpRequestIndependent, StudentDailyCoinLog, ConversionHistory, StudentPointLog, StudentWalletLog
from modeltranslation.admin import TranslationAdmin

admin.site.register(Diagnost_Student)
admin.site.register(ProductExchange)
# Register your models here.






@admin.register(ChapterProgress)
class ChapterProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'chapter', 'progress_percentage', 'updated_at')
    list_filter = ('chapter', 'updated_at')
    search_fields = ('user__full_name', 'chapter__name')  # Student modelda full_name bo'lsa"
    ordering = ('-updated_at',)


@admin.register(TopicProgress)
class TopicProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'topic', 'score', 'is_unlocked', 'completed_at')
    list_filter = ('is_unlocked', 'completed_at')
    search_fields = ('user__user__username', 'topic__name')
    ordering = ('-completed_at',)
    verbose_name = "Mavzu bo'yicha yutuq"
    verbose_name_plural = "Mavzular bo'yicha yutuqlar"


@admin.register(StudentScore)
class StudentScoreAdmin(admin.ModelAdmin):
    list_display = ('student', 'score', 'gol', 'created_at')
    search_fields = ('student__user__username',)
    ordering = ('-score',)
    verbose_name = "Talaba bali"
    verbose_name_plural = "Talabalar ballari"


@admin.register(StudentScoreLog)
class StudentScoreLogAdmin(admin.ModelAdmin):
    list_display = ('get_student_name', 'award_type', 'get_subject', 'get_question_uz', 'awarded_at')
    list_filter = ('award_type', 'awarded_at')
    search_fields = ('student_score__student__full_name', 'student_score__student__user__phone')
    ordering = ('-awarded_at',)

    @admin.display(description="O'quvchi", ordering='student_score__student__full_name')
    def get_student_name(self, obj):
        return obj.student_score.student.full_name

    @admin.display(description="Fan")
    def get_subject(self, obj):
        subject = obj.question.topic.chapter.subject
        sinf = subject.classes.name if subject.classes else ''
        return f"{sinf} {subject.name}".strip()

    @admin.display(description="Savol (O'zbekcha)")
    def get_question_uz(self, obj):
        text = obj.question.question_text_uz or obj.question.question_text or ''
        from django.utils.html import strip_tags
        clean = strip_tags(str(text))
        return clean[:80] + '...' if len(clean) > 80 else clean


@admin.register(StudentDailyCoinLog)
class StudentDailyCoinLogAdmin(admin.ModelAdmin):
    list_display = ('student', 'date', 'coin_count')
    list_filter = ('date',)
    search_fields = ('student__full_name', 'student__user__phone')
    ordering = ('-date', '-coin_count')
    readonly_fields = ('student', 'date', 'coin_count')







@admin.register(ConversionHistory)
class ConversionHistoryAdmin(admin.ModelAdmin):
    list_display = ('student', 'conversion_type', 'amount_from', 'amount_to', 'som_after', 'status', 'created_at')
    list_filter = ('conversion_type', 'status', 'created_at')
    search_fields = ('student__user__username', 'student__user__phone')
    ordering = ('-created_at',)
    readonly_fields = ('created_at',)


@admin.register(TopicHelpRequestIndependent)
class TopicHelpRequestIndependentAdmin(TranslationAdmin):
    list_display = ('student', 'subject', 'teacher', 'level', 'reviewed_at', 'created_at')
    list_filter = ('subject', 'teacher', 'level', 'created_at')
    search_fields = ('student__user__phone', 'teacher__full_name', 'commit_uz', 'commit_ru')
    readonly_fields = ('created_at', 'reviewed_at')






from django.utils.html import format_html
from .models import Achievement, StudentAchievement


@admin.register(Achievement)
class AchievementAdmin(admin.ModelAdmin):
    """
    Yutuqlar: rasm, uz/ru matn va shart. O'quvchining ko'rsatkichi "Qiymat"ga yetganda
    yutuq avtomatik beriladi (test/diagnostika tekshirilganda, kirishda va sahifa ochilganda).
    """
    list_display = ("badge", "title_uz", "condition_type", "threshold", "subject", "order", "is_active", "awarded_count")
    list_display_links = ("badge", "title_uz")
    list_editable = ("order", "is_active")
    list_filter = ("condition_type", "is_active")
    search_fields = ("title_uz", "title_ru")
    fieldsets = (
        ("Ko'rinishi", {"fields": ("image", "badge_preview", "title_uz", "title_ru", "description_uz", "description_ru")}),
        ("Mentor uchun", {"fields": ("mentor_description_uz", "mentor_description_ru", "code")}),
        ("Shart", {
            "fields": ("condition_type", "threshold", "subject"),
            "description": "Masalan: \"To'g'ri yechilgan savollar soni\" va Qiymat = 100 — 100 ta savolni to'g'ri yechgan o'quvchiga beriladi. "
                           "\"Fan bo'yicha o'zlashtirish\" uchun Fanni tanlang va Qiymatni foizda kiriting (masalan 80).",
        }),
        ("Holat", {"fields": ("order", "is_active")}),
    )
    readonly_fields = ("badge_preview",)

    def badge(self, obj):
        if not obj.image:
            return "—"
        return format_html('<img src="{}" style="height:40px;width:40px;object-fit:contain" />', obj.image.url)

    badge.short_description = "Rasm"

    def badge_preview(self, obj):
        if not obj or not obj.image:
            return "—"
        return format_html('<img src="{}" style="height:96px;width:96px;object-fit:contain" />', obj.image.url)

    badge_preview.short_description = "Ko'rinishi"

    def awarded_count(self, obj):
        return obj.awards.count()

    awarded_count.short_description = "Olganlar"


@admin.register(StudentAchievement)
class StudentAchievementAdmin(admin.ModelAdmin):
    list_display = ("student", "achievement", "awarded_at")
    list_filter = ("achievement",)
    search_fields = ("student__full_name", "student__user__phone")
    raw_id_fields = ("student",)
    readonly_fields = ("awarded_at",)


@admin.register(StudentPointLog)
class StudentPointLogAdmin(admin.ModelAdmin):
    """Gol tarixi: kim, qayerdan (manba), qachon va necha gol olgan."""
    list_display = ("student", "source", "gol", "streak_day", "ref", "gol_after", "date", "created_at")
    list_filter = ("source", "date")
    search_fields = ("student__full_name", "student__user__username", "student__user__phone")
    date_hierarchy = "date"
    ordering = ("-created_at",)
    list_select_related = ("student",)
    readonly_fields = ("student", "source", "gol", "date", "ref", "streak_day", "gol_after", "comment", "created_at")


@admin.register(StudentWalletLog)
class StudentWalletLogAdmin(admin.ModelAdmin):
    """Hamyon tarixi: ball, tanga, so'm va gol bo'yicha barcha kirim/chiqimlar."""
    list_display = ("student", "source", "currency", "amount", "balance_after", "description", "created_at")
    list_filter = ("currency", "source", "created_at")
    search_fields = ("student__full_name", "student__user__username", "student__user__phone", "description")
    list_select_related = ("student",)
    readonly_fields = ("student", "currency", "source", "amount", "balance_after", "description", "ref", "created_at")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False
