"""
Yutuqlar (medallar) API.

O'quvchi:
  GET  /api/v1/func_student/achievements/new/    — berilgan, lekin hali "olinmagan" medallar (kirishda oyna)
  POST /api/v1/func_student/achievements/claim/  — {"ids": [..]} yoki {"all": true}: medallarni "olish"

Mentor (teacher) va superadmin:
  GET /api/v1/func_student/mentor/achievements/                 — yutuqlar jadvali + nechta o'quvchi olgan
  GET /api/v1/func_student/mentor/achievements/<id>/students/   — shu yutuqni olgan o'quvchilar (?search=&page=)
"""
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from django_app.app_management.permissions import IsTeacherOrSuperAdmin
from django_app.app_student.achievements import achievement_payload, check_achievements_safe
from django_app.app_student.models import Achievement, StudentAchievement
from django_app.app_user.models import Student

STUDENTS_PAGE_SIZE = 50


def _student_of(request):
    return getattr(request.user, "student_profile", None)


def _fmt(dt):
    return timezone.localtime(dt).strftime("%d.%m.%Y %H:%M") if dt else None


class StudentNewAchievementsAPIView(APIView):
    """Kirishda chiqadigan oyna uchun: yangi (olinmagan) medallar. Avval shartlar qayta tekshiriladi."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        student = _student_of(request)
        if student is None:
            return Response({"items": []})

        check_achievements_safe(student)
        awards = (
            StudentAchievement.objects.filter(student=student, claimed_at__isnull=True, achievement__is_active=True)
            .select_related("achievement")
            .order_by("achievement__order", "achievement_id")
        )
        items = []
        for award in awards:
            data = achievement_payload(award.achievement, request)
            data["awarded_at"] = award.awarded_at.isoformat()
            items.append(data)
        return Response({"items": items, "count": len(items)})


class StudentClaimAchievementsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        student = _student_of(request)
        if student is None:
            return Response({"detail": "O'quvchi topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        queryset = StudentAchievement.objects.filter(student=student, claimed_at__isnull=True)
        if not request.data.get("all"):
            ids = request.data.get("ids") or []
            if not isinstance(ids, list) or not ids:
                return Response({"detail": "ids ro'yxati kerak."}, status=status.HTTP_400_BAD_REQUEST)
            queryset = queryset.filter(achievement_id__in=ids)

        claimed = queryset.update(claimed_at=timezone.now())
        return Response({"claimed": claimed})


class MentorAchievementsAPIView(APIView):
    """Mentor uchun yutuqlar jadvali: rasm, nom, izoh, shart va nechta o'quvchi olgani."""
    permission_classes = [IsTeacherOrSuperAdmin]

    def get(self, request):
        total_students = Student.objects.count()
        achievements = (
            Achievement.objects.all()
            .select_related("subject")
            .annotate(
                earned_count=Count("awards", distinct=True),
                claimed_count=Count("awards", filter=Q(awards__claimed_at__isnull=False), distinct=True),
                last_awarded_at=Max("awards__awarded_at"),
            )
            .order_by("order", "id")
        )
        items = []
        for achievement in achievements:
            data = achievement_payload(achievement, request)
            data.update({
                "mentor_description_uz": achievement.mentor_description_uz,
                "mentor_description_ru": achievement.mentor_description_ru,
                "condition_label": achievement.get_condition_type_display(),
                "subject": getattr(achievement.subject, "name_uz", None) if achievement.subject_id else None,
                "is_active": achievement.is_active,
                "order": achievement.order,
                "earned_count": achievement.earned_count,
                "claimed_count": achievement.claimed_count,
                "earned_percent": round(achievement.earned_count * 100 / total_students, 1) if total_students else 0,
                "last_awarded_at": _fmt(achievement.last_awarded_at),
            })
            items.append(data)

        return Response({
            "total_students": total_students,
            "students_with_achievements": StudentAchievement.objects.values("student").distinct().count(),
            "total_awards": StudentAchievement.objects.count(),
            "items": items,
        })


class MentorAchievementStudentsAPIView(APIView):
    """Bitta yutuqni olgan o'quvchilar ro'yxati (eng oxirgi olganlar birinchi)."""
    permission_classes = [IsTeacherOrSuperAdmin]

    def get(self, request, pk):
        achievement = get_object_or_404(Achievement, pk=pk)
        awards = (
            StudentAchievement.objects.filter(achievement=achievement)
            .select_related("student", "student__user", "student__class_name", "student__class_name__classes")
            .order_by("-awarded_at")
        )
        search = (request.query_params.get("search") or "").strip()
        if search:
            awards = awards.filter(
                Q(student__full_name__icontains=search) | Q(student__identification__icontains=search)
            )

        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        total = awards.count()
        start = (page - 1) * STUDENTS_PAGE_SIZE

        results = []
        for award in awards[start:start + STUDENTS_PAGE_SIZE]:
            student = award.student
            subject = student.class_name
            classes = getattr(subject, "classes", None) if subject else None
            results.append({
                "id": student.id,
                "full_name": student.full_name,
                "identification": student.identification,
                "phone": getattr(student.user, "phone", None) if student.user_id else None,
                "class_uz": (f"{classes.name}-sinf {subject.name_uz}" if classes else getattr(subject, "name_uz", None))
                if subject else None,
                "region": student.region,
                "awarded_at": _fmt(award.awarded_at),
                "claimed": award.claimed_at is not None,
            })

        return Response({
            "achievement": {"id": achievement.id, "title_uz": achievement.title_uz, "title_ru": achievement.title_ru},
            "count": total,
            "page": page,
            "page_size": STUDENTS_PAGE_SIZE,
            "results": results,
        })
