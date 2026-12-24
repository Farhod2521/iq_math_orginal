"""
O'qituvchi (tutor) uchun bitta o'quvchining to'liq profili.

GET /api/v1/tutor/tutor/students/<student_id>/overview/

Bitta so'rovda sahifadagi barcha bloklar uchun ma'lumot qaytadi:
profil, KPI, fanlar → boblar → mavzular, kuchli/zaif mavzular, faollik kalendari,
natijalar dinamikasi, battle, liga, yutuqlar, murojaatlar va so'nggi faoliyat.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from django_app.app_student.achievements import activity_dates, streak_from_dates
from django_app.app_student.models import (
    Achievement,
    Diagnost_Student,
    StudentAchievement,
    StudentScore,
    StudentScoreLog,
    TopicHelpRequestIndependent,
    TopicProgress,
)
from django_app.app_teacher.models import Chapter, Topic, UnsolvedQuestionReport
from django_app.app_user.models import StudentLoginHistory

from .helpers import IsTutor, get_tutor, get_tutor_students
from .models import TutorGroup

MASTERY_THRESHOLD = 80   # o'zlashtirgan
WORKING_THRESHOLD = 50   # ishlayapti (50–79), undan pasti — qiyinchilik
HEATMAP_DAYS = 182       # faollik kalendari: ~6 oy
DYNAMICS_DAYS = 365      # natijalar dinamikasi: 1 yil (frontend davr bo'yicha kesadi)


def _round(value, digits=1):
    return round(float(value or 0), digits)


def _local(dt):
    return timezone.localtime(dt) if dt else None


def _fmt_dt(dt, pattern="%d.%m.%Y %H:%M"):
    return _local(dt).strftime(pattern) if dt else None


def _topic_status(progress):
    if progress is None:
        return "not_started"
    if progress.score >= MASTERY_THRESHOLD:
        return "mastered"
    if progress.score >= WORKING_THRESHOLD:
        return "working"
    return "struggling"


def _progress_result(progress):
    result = progress.result if progress and isinstance(progress.result, dict) else {}
    last = result.get("last_attempt") if isinstance(result.get("last_attempt"), dict) else {}
    return {
        "attempts": int(result.get("attempts_count") or (1 if progress and progress.completed_at else 0)),
        "duration_seconds": int(result.get("total_duration_seconds") or 0),
        "last_attempt": {
            "date": last.get("date"),
            "score": last.get("score"),
            "correct_answers": last.get("correct_answers"),
            "total_answers": last.get("total_answers"),
            "duration_seconds": last.get("duration_seconds"),
        } if last else None,
    }


def _subject_label(subject):
    if subject is None:
        return None
    classes = getattr(subject, "classes", None)
    name = getattr(subject, "name_uz", None) or subject.name
    return f"{classes.name}-sinf {name}" if classes else name


def _file_url(request, field):
    if not field:
        return None
    try:
        return request.build_absolute_uri(field.url)
    except ValueError:
        return None


class TutorStudentOverviewAPIView(APIView):
    permission_classes = [IsTutor]

    def get(self, request, student_id):
        tutor = get_tutor(request)
        student = get_tutor_students(tutor).filter(id=student_id).first()
        if student is None:
            return Response(
                {"detail": "Bu o'quvchi sizning o'quvchingiz emas"},
                status=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()
        today = timezone.localdate()

        progresses = list(
            TopicProgress.objects.filter(user=student)
            .select_related("topic", "topic__chapter", "topic__chapter__subject",
                            "topic__chapter__subject__classes")
        )
        progress_by_topic = {p.topic_id: p for p in progresses}

        # ================= Fanlar → boblar → mavzular =================
        subject_ids = {
            p.topic.chapter.subject_id for p in progresses
            if p.topic and p.topic.chapter and p.topic.chapter.subject_id
        }
        if student.class_name_id:
            subject_ids.add(student.class_name_id)

        chapters = list(
            Chapter.objects.filter(subject_id__in=subject_ids)
            .select_related("subject", "subject__classes")
            .order_by("subject__order", "subject_id", "order", "id")
        )
        topics_by_chapter = defaultdict(list)
        for topic in Topic.objects.filter(chapter__in=chapters).order_by("order", "id"):
            topics_by_chapter[topic.chapter_id].append(topic)

        subjects = {}
        for chapter in chapters:
            subject = chapter.subject
            bucket = subjects.setdefault(subject.id, {
                "id": subject.id,
                "name": getattr(subject, "name_uz", None) or subject.name,
                "label": _subject_label(subject),
                "is_main": subject.id == student.class_name_id,
                "chapters": [],
            })

            topic_rows = []
            for index, topic in enumerate(topics_by_chapter.get(chapter.id, []), start=1):
                progress = progress_by_topic.get(topic.id)
                info = _progress_result(progress)
                last = info["last_attempt"] or {}
                topic_rows.append({
                    "id": topic.id,
                    "order": index,
                    "name": getattr(topic, "name_uz", None) or topic.name,
                    "status": _topic_status(progress),
                    "score": _round(progress.score) if progress else None,
                    "attempts": info["attempts"],
                    "duration_seconds": info["duration_seconds"],
                    "correct_answers": last.get("correct_answers"),
                    "total_answers": last.get("total_answers"),
                    "last_attempt": info["last_attempt"],
                    "completed_at": _fmt_dt(progress.completed_at, "%d.%m.%Y") if progress else None,
                    "video_url": getattr(topic, "video_url_uz", None),
                })

            total = len(topic_rows)
            scored = [row["score"] for row in topic_rows if row["score"] is not None]
            bucket["chapters"].append({
                "id": chapter.id,
                "order": len(bucket["chapters"]) + 1,
                "name": getattr(chapter, "name_uz", None) or chapter.name,
                # bob foizi: barcha mavzular bo'yicha o'rtacha (boshlanmaganlari 0 hisoblanadi)
                "percent": _round(sum(scored) / total) if total else 0.0,
                "total_topics": total,
                "attempted_topics": len(scored),
                "mastered_topics": sum(1 for row in topic_rows if row["status"] == "mastered"),
                "topics": topic_rows,
            })

        subject_list = []
        for bucket in subjects.values():
            all_topics = [t for c in bucket["chapters"] for t in c["topics"]]
            scored = [t["score"] for t in all_topics if t["score"] is not None]
            bucket.update({
                "total_topics": len(all_topics),
                "attempted_topics": len(scored),
                "mastered_topics": sum(1 for t in all_topics if t["status"] == "mastered"),
                "average_score": _round(sum(scored) / len(scored)) if scored else 0.0,
                "percent": _round(sum(scored) / len(all_topics)) if all_topics else 0.0,
            })
            subject_list.append(bucket)
        subject_list.sort(key=lambda s: (not s["is_main"], -s["attempted_topics"]))

        # ================= KPI =================
        attempted = len(progresses)
        mastered = sum(1 for p in progresses if p.score >= MASTERY_THRESHOLD)
        total_topics = sum(s["total_topics"] for s in subject_list)
        average = _round(sum(p.score for p in progresses) / attempted) if attempted else 0.0
        total_duration = sum(_progress_result(p)["duration_seconds"] for p in progresses)

        # o'rtacha ball trendi: oxirgi 30 kun vs undan oldingi 30 kun
        def _avg_between(start, end):
            items = [p.score for p in progresses if p.completed_at and start <= p.completed_at < end]
            return sum(items) / len(items) if items else None

        recent_avg = _avg_between(now - timedelta(days=30), now + timedelta(days=1))
        previous_avg = _avg_between(now - timedelta(days=60), now - timedelta(days=30))
        average_trend = (
            _round((recent_avg - previous_avg) / previous_avg * 100)
            if recent_avg is not None and previous_avg else None
        )

        active_days = activity_dates(student, days=400)
        streak = streak_from_dates(active_days)

        # ================= Faollik kalendari =================
        heat_start = today - timedelta(days=HEATMAP_DAYS - 1)
        questions_per_day = {
            row["day"]: row["n"]
            for row in StudentScoreLog.objects.filter(
                student_score__student=student, awarded_at__date__gte=heat_start
            ).annotate(day=TruncDate("awarded_at")).values("day").annotate(n=Count("id"))
        }
        topics_per_day = defaultdict(int)
        duration_per_day = defaultdict(int)
        for p in progresses:
            if p.completed_at:
                day = _local(p.completed_at).date()
                if day >= heat_start:
                    topics_per_day[day] += 1
                    last = _progress_result(p)["last_attempt"] or {}
                    duration_per_day[day] += int(last.get("duration_seconds") or 0)

        heatmap = []
        for offset in range(HEATMAP_DAYS):
            day = heat_start + timedelta(days=offset)
            questions = questions_per_day.get(day, 0)
            topics = topics_per_day.get(day, 0)
            heatmap.append({
                "date": day.isoformat(),
                "questions": questions,
                "topics": topics,
                "minutes": round(duration_per_day.get(day, 0) / 60),
                "active": day in active_days,
                "value": questions + topics * 3 + (1 if day in active_days else 0),
            })

        # Hafta kunlari bo'yicha faollik (oxirgi 30 kun)
        weekday_counts = [0] * 7
        for item in heatmap[-30:]:
            weekday_counts[date.fromisoformat(item["date"]).weekday()] += item["questions"] + item["topics"]

        # ================= Natijalar dinamikasi =================
        dyn_start = now - timedelta(days=DYNAMICS_DAYS)
        by_day = defaultdict(list)
        for p in progresses:
            if p.completed_at and p.completed_at >= dyn_start:
                by_day[_local(p.completed_at).date()].append(p.score)
        dynamics = [
            {"date": day.isoformat(), "score": _round(sum(scores) / len(scores)), "topics": len(scores)}
            for day, scores in sorted(by_day.items())
        ]

        # ================= Kuchli / zaif tomonlar =================
        def _topic_brief(p):
            info = _progress_result(p)
            return {
                "topic_id": p.topic_id,
                "name": getattr(p.topic, "name_uz", None) or p.topic.name,
                "chapter": (getattr(p.topic.chapter, "name_uz", None) or p.topic.chapter.name) if p.topic.chapter else None,
                "score": _round(p.score),
                "attempts": info["attempts"],
            }

        valid = [p for p in progresses if p.topic]
        strong_topics = [_topic_brief(p) for p in sorted(valid, key=lambda p: -p.score)[:5] if p.score >= MASTERY_THRESHOLD]
        weak_topics = [
            _topic_brief(p)
            for p in sorted(valid, key=lambda p: (p.score, -_progress_result(p)["attempts"]))
            if p.score < MASTERY_THRESHOLD
        ][:5]

        recommendation = None
        if weak_topics:
            worst = weak_topics[0]
            recommendation = {
                "topic": worst["name"],
                "score": worst["score"],
                "attempts": worst["attempts"],
            }

        main_subject = next((s for s in subject_list if s["is_main"]), subject_list[0] if subject_list else None)
        radar = [
            {"name": c["name"], "percent": c["percent"]}
            for c in (main_subject["chapters"] if main_subject else [])
        ][:8]

        # ================= Diagnostika =================
        diagnostics = list(
            Diagnost_Student.objects.filter(student=student).select_related("subject").order_by("create_date")
        )
        diagnostics_data = {
            "count": len(diagnostics),
            "first_level": diagnostics[0].level if diagnostics else None,
            "last_level": diagnostics[-1].level if diagnostics else None,
            "items": [{
                "subject": _subject_label(d.subject),
                "level": d.level,
                "date": _fmt_dt(d.create_date, "%d.%m.%Y"),
            } for d in diagnostics[-10:]],
        }

        # ================= Hamyon =================
        score = StudentScore.objects.filter(student=student).first()
        wallet = {
            "score": score.score if score else 0,
            "coin": score.coin if score else 0,
            "som": score.som if score else 0,
            "gol": score.gol if score else 0,
        }

        # ================= Battle =================
        rating = getattr(student, "battle_rating", None)  # yo'q bo'lsa RelatedObjectDoesNotExist (AttributeError) → None
        battle = {
            "elo": rating.elo if rating else 0,
            "level": rating.level if rating else 0,
            "is_placement": bool(rating and rating.level == 0),
            "matches": rating.matches_played if rating else 0,
            "wins": rating.wins if rating else 0,
            "losses": rating.losses if rating else 0,
            "draws": rating.draws if rating else 0,
            "win_streak": rating.win_streak if rating else 0,
            "best_elo": rating.best_elo if rating else 0,
        }

        # ================= Liga =================
        liga_attempts = list(
            student.liga_attempts.exclude(status="in_progress")
            .select_related("test", "test__season").order_by("-started_at")[:10]
        )
        liga = [{
            "id": a.id,
            "week": a.test.week_number if a.test else None,
            "season": str(a.test.season) if a.test and a.test.season_id else None,
            "score": a.score,
            "max_score": a.max_score,
            "correct": a.correct_count,
            "total": a.total_questions,
            "percent": _round(a.score / a.max_score * 100) if a.max_score else 0.0,
            "date": _fmt_dt(a.finished_at or a.started_at, "%d.%m.%Y"),
        } for a in liga_attempts]

        # ================= Yutuqlar =================
        earned = {
            sa.achievement_id: sa.awarded_at
            for sa in StudentAchievement.objects.filter(student=student)
        }
        achievement_qs = Achievement.objects.filter(is_active=True).order_by("order", "id")
        achievements = [{
            "id": a.id,
            "title": a.title_uz,
            "description": a.description_uz,
            "image": _file_url(request, a.image),
            "unlocked": a.id in earned,
            "awarded_at": _fmt_dt(earned.get(a.id), "%d.%m.%Y"),
            "awarded_iso": earned[a.id].isoformat() if a.id in earned else None,
            "condition_type": a.condition_type,
        } for a in achievement_qs]
        # Avval olinganlar (eng yangisi birinchi), keyin olinmaganlar
        achievements.sort(key=lambda a: (not a["unlocked"], -(earned[a["id"]].timestamp() if a["unlocked"] else 0)))

        # ================= Murojaatlar =================
        reports = [{
            "id": r.id,
            "topic": (getattr(r.question.topic, "name_uz", None) or r.question.topic.name) if r.question and r.question.topic else None,
            "message": r.message,
            "status": r.status,
            "date": _fmt_dt(r.created_at),
            "answered_at": _fmt_dt(r.answered_at),
        } for r in UnsolvedQuestionReport.objects.filter(student=student)
            .select_related("question__topic").order_by("-created_at")[:20]]

        help_requests = [{
            "id": h.id,
            "subject": _subject_label(h.subject),
            "status": h.status,
            "status_label": h.get_status_display(),
            "comment": h.commit,
            "date": _fmt_dt(h.created_at),
        } for h in TopicHelpRequestIndependent.objects.filter(student=student)
            .select_related("subject", "subject__classes").order_by("-created_at")[:20]]

        # ================= So'nggi faoliyat =================
        timeline = []
        for p in sorted([p for p in valid if p.completed_at], key=lambda p: p.completed_at, reverse=True)[:8]:
            timeline.append({
                "type": "topic",
                "name": getattr(p.topic, "name_uz", None) or p.topic.name,
                "score": round(p.score),
                "at": p.completed_at.isoformat(),
            })
        for sa in StudentAchievement.objects.filter(student=student).select_related("achievement").order_by("-awarded_at")[:5]:
            timeline.append({"type": "achievement", "name": sa.achievement.title_uz, "at": sa.awarded_at.isoformat()})
        for a in liga_attempts[:3]:
            stamp = a.finished_at or a.started_at
            timeline.append({
                "type": "liga", "week": a.test.week_number if a.test else None,
                "score": a.score, "at": stamp.isoformat(),
            })
        for part in student.battle_participations.order_by("-joined_at")[:5]:
            if part.elo_after is None:
                continue
            diff = part.elo_after - part.elo_before
            result = "win" if diff > 0 else ("loss" if diff < 0 else "draw")
            timeline.append({"type": "battle", "result": result, "diff": diff, "at": part.joined_at.isoformat()})
        timeline.sort(key=lambda item: item["at"], reverse=True)
        timeline = timeline[:12]

        # ================= Profil =================
        last_login = StudentLoginHistory.objects.filter(student=student).order_by("-login_time").first()
        last_seen = last_login.login_time if last_login else None
        if timeline:
            latest = datetime.fromisoformat(timeline[0]["at"])
            if last_seen is None or latest > last_seen:
                last_seen = latest
        group = TutorGroup.objects.filter(tutor=tutor, students=student).first()
        user = student.user if student.user_id else None

        return Response({
            "student": {
                "id": student.id,
                "full_name": student.full_name,
                "identification": student.identification,
                "phone": getattr(user, "phone", None),
                "email": getattr(user, "email", None),
                "region": student.region,
                "districts": student.districts,
                "school": student.academy_or_school_name,
                "birthday": student.brithday,
                "class_uz": _subject_label(student.class_name),
                "registered_at": _fmt_dt(student.student_date, "%d.%m.%Y"),
                "last_seen": last_seen.isoformat() if last_seen else None,
                "is_active_today": bool(last_seen and _local(last_seen).date() == today),
                "group_id": group.id if group else None,
                "group_name": group.name if group else None,
            },
            "kpi": {
                "mastery_percent": _round(mastered / total_topics * 100) if total_topics else 0.0,
                "average_score": average,
                "average_trend": average_trend,
                "attempted_topics": attempted,
                "total_topics": total_topics,
                "mastered_topics": mastered,
                "streak_days": streak,
                "total_duration_seconds": total_duration,
                "active_days_30": sum(1 for d in active_days if d > today - timedelta(days=30)),
            },
            "subjects": subject_list,
            "strong_topics": strong_topics,
            "weak_topics": weak_topics,
            "recommendation": recommendation,
            "radar": radar,
            "heatmap": heatmap,
            "weekday_activity": weekday_counts,
            "dynamics": dynamics,
            "diagnostics": diagnostics_data,
            "wallet": wallet,
            "battle": battle,
            "liga": liga,
            "achievements": achievements,
            "reports": reports,
            "help_requests": help_requests,
            "timeline": timeline,
        }, status=status.HTTP_200_OK)
