from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_app.app_teacher.models import  Topic, Question, Chapter, CompositeSubQuestion, Choice
from django_app.app_user.models import  Subject, Subject_Category
from django_app.app_user.models import Student, Class
from .serializers import (
    SubjectSerializer, CustomQuestionSerializer, CheckAnswersSerializer, ChapterSerializer, 
    TopicSerializer, TopicSerializer1, Chapter_STUDENT_ID_Serializer, Topic_STUDENT_ID_Serializer
    )
import random
from django.db.models import Q, Count
from collections import defaultdict
from bs4 import BeautifulSoup  # HTML teglarini tozalash uchun
from django.utils.html import strip_tags
from random import sample
from .models import Diagnost_Student, TopicProgress, StudentScoreLog, StudentScore, StudentPointLog
from rest_framework import status
from django.utils import timezone
import re
from django.shortcuts import get_object_or_404
###################################   TIZIMGA KIRGAN O"QUVCHI BILIM DARAJASINI TEKSHIRISH #####################
from django.utils.timezone import now
from django_app.app_payments.models import Subscription
from random import sample
from django_app.app_management.models import SolutionStatus
from .math_answer_check import advanced_math_check
class GenerateTestAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            student = Student.objects.get(user=request.user)
        except Student.DoesNotExist:
            return Response({"message": "Foydalanuvchi topilmadi"}, status=404)

        if not student.class_name:
            return Response({"message": "Foydalanuvchining sinfi topilmadi"}, status=400)

        current_class_name = student.class_name.classes.name
        try:
            current_class = Class.objects.get(name=current_class_name)
        except Class.DoesNotExist:
            return Response({"message": "Joriy sinf topilmadi"}, status=400)

        try:
            level = int(request.data.get("level"))
        except (TypeError, ValueError):
            return Response({"message": "Level noto'g'ri formatda"}, status=400)

        subject_id = request.data.get("subject_id")
        if subject_id:
            try:
                subject = Subject.objects.get(id=subject_id)
            except Subject.DoesNotExist:
                return Response({"message": "Berilgan subject_id bo'yicha fan topilmadi"}, status=404)
        else:
            subjects = Subject.objects.filter(classes=current_class).order_by("id")
            if not subjects.exists():
                return Response({"message": "Ushbu sinf uchun hech qanday fan topilmadi"}, status=404)
            subject = subjects.first()

        chapters = subject.chapters.all()
        questions = Question.objects.filter(topic__chapter__in=chapters, level=level).distinct()
        question_list = sample(list(questions), min(30, questions.count()))

        serializer = CustomQuestionSerializer(question_list, many=True, context={'request': request})
        filtered_data = list(filter(None, serializer.data))

        return Response({
            "questions": filtered_data,
            "level": level,
            "subject_id": subject.id  # kerak bo'lsa frontga subject qaytariladi
        })


from datetime import timedelta


def pick_text_answer(answer, question):
    """
    Matnli savol uchun (o'quvchi javobi, to'g'ri javob) juftligini bir xil
    tilda qaytaradi.

    Frontend `answer_uz` va `answer_ru` kalitlarining ikkalasini ham yuborishi
    (biri bo'sh bo'lishi) mumkin. Shu sababli javob va to'g'ri javob bir xil
    tildan olinishi kafolatlanishi kerak, aks holda ruscha javob o'zbekcha
    to'g'ri javob bilan solishtirilib, to'g'ri javob noto'g'ri deb chiqadi.

    Hozircha frontend faqat bitta til kalitini yuboradi, shuning uchun bu
    funksiya joriy xatti-harakatni o'zgartirmaydi — u kelajakda ikkala kalit
    yuborilsa ham til chalkashib ketmasligi uchun himoya sifatida turadi.

    Ataylab cross-til fallback QILINMAYDI: tanlangan tilda to'g'ri javob
    kiritilmagan bo'lsa, bo'sh qaytariladi va chaqiruvchi savolni o'tkazib
    yuboradi (eski xatti-harakat aynan shunday edi).
    """
    answer_uz = (answer.get('answer_uz') or '').strip()
    answer_ru = (answer.get('answer_ru') or '').strip()

    if answer_uz:
        return answer_uz, (question.correct_text_answer_uz or '').strip()
    if answer_ru:
        return answer_ru, (question.correct_text_answer_ru or '').strip()

    # Javob bo'sh — qaysi til kaliti yuborilganiga qarab to'g'ri javobni beramiz
    if 'answer_ru' in answer and 'answer_uz' not in answer:
        return '', (question.correct_text_answer_ru or '').strip()
    return '', (question.correct_text_answer_uz or '').strip()


class GenerateCheckAnswersAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = CheckAnswersSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"message": "Noto'g'ri formatdagi ma'lumotlar."}, status=400)

        try:
            student_instance = Student.objects.get(user=request.user)
        except Student.DoesNotExist:
            return Response({"message": "Student topilmadi"}, status=404)

        correct_answers, total_answers, index = 0, 0, 1
        question_details, wrong_topics = [], {}
        weak_topics_map = {}
        wrong_topic_instances = set()

        def add_wrong_topic(question):
            topic = question.topic
            if not topic:
                return

            wrong_topic_instances.add(topic)

            # Legacy shape (kept for backward compatibility)
            if topic.name_uz not in wrong_topics:
                wrong_topics[topic.name_uz] = {
                    'index': len(wrong_topics) + 1,
                    'topic_name_ru': topic.name_ru,
                    'topic_name_uz': topic.name_uz
                }

            # Shape consumed by the diagnostic result upsell (frontend)
            if topic.id not in weak_topics_map:
                weak_topics_map[topic.id] = {
                    'topic_id': topic.id,
                    'chapter_uz': topic.chapter.name_uz if topic.chapter else '',
                    'chapter_ru': topic.chapter.name_ru if topic.chapter else '',
                    'topic_uz': topic.name_uz,
                    'topic_ru': topic.name_ru,
                    'wrong_count': 0
                }
            weak_topics_map[topic.id]['wrong_count'] += 1

        # TEXT
        for answer in serializer.validated_data.get('text_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type='text').first()
            if not question:
                continue

            # Til mos kelishi SHART: avval qaysi til bo'yicha javob kelganini
            # aniqlaymiz, keyin AYNAN o'sha tilning to'g'ri javobini olamiz.
            # Ilgari student_answer `answer_uz or answer_ru` dan, correct_answer esa
            # `'answer_uz' in answer` (kalit bor-yo'qligi) bo'yicha olinardi —
            # natijada ruscha javob o'zbekcha to'g'ri javob bilan solishtirilardi.
            student_answer, correct_answer = pick_text_answer(answer, question)
            if not student_answer or not correct_answer:
                continue

            # advanced_math_check dan foydalanish
            is_correct = advanced_math_check(student_answer, correct_answer)
            total_answers += 1
            if is_correct:
                correct_answers += 1
            else:
                add_wrong_topic(question)

            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                # "Xatolar" sahifasi uchun: o'quvchi nima belgilagani va to'g'ri javob
                "question_type": question.question_type,
                "student_answer": student_answer,
                "correct_answer": correct_answer
            })
            index += 1

        # CHOICE
        for answer in serializer.validated_data.get('choice_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type='choice').first()
            if not question:
                continue

            correct_choices = set(Choice.objects.filter(question=question, is_correct=True).values_list('id', flat=True))
            selected_choices = set(answer['choices'])

            is_correct = correct_choices == selected_choices
            total_answers += 1
            if is_correct:
                correct_answers += 1
            else:
                add_wrong_topic(question)

            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                # "Xatolar" sahifasi uchun: o'quvchi nima belgilagani va to'g'ri javob
                "question_type": question.question_type,
                "student_answer": sorted(selected_choices),
                "correct_answer": sorted(correct_choices)
            })
            index += 1

        # COMPOSITE - BU QISMI O'ZGARDI!
        # COMPOSITE qismi - to'liq tuzatilgan
        for answer in serializer.validated_data.get('composite_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type='composite').first()
            if not question:
                continue

            # order_by('id') SHART: tartibsiz queryset da javoblar boshqa
            # kichik savolga solishtirilib, to'g'ri javob noto'g'ri deb chiqadi.
            correct_subs = list(question.sub_questions.order_by('id'))
            student_answers = answer['answers']

            # Javoblar soni kichik savollar soniga teng bo'lishi shart —
            # aks holda zip() ortiqchasini jimgina tashlab yuborardi.
            if len(student_answers) != len(correct_subs):
                all_correct = False
            else:
                all_correct = True
                for student_ans, sub_question in zip(student_answers, correct_subs):
                    if not advanced_math_check(str(student_ans), str(sub_question.correct_answer)):
                        all_correct = False
                        break

            is_correct = all_correct
            total_answers += 1
            if is_correct:
                correct_answers += 1
            else:
                add_wrong_topic(question)

            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                # "Xatolar" sahifasi uchun: o'quvchi nima belgilagani va to'g'ri javob
                "question_type": question.question_type,
                "student_answer": [str(ans) for ans in student_answers],
                "correct_answer": [str(sub.correct_answer) for sub in correct_subs]
            })
            index += 1

        score = round((correct_answers / total_answers) * 100, 2) if total_answers else 0.0

        # Faqat haqiqiy pullik (aktiv) obunachilar to'lov reklamasini ko'rmaydi.
        # Bepul sinov muddatidagilar ham hali "to'lamagan" hisoblanadi.
        is_paid = False
        try:
            subscription = student_instance.subscription
            now_time = now()
            if subscription.is_paid and subscription.start_date <= now_time <= subscription.end_date:
                is_paid = True
        except Subscription.DoesNotExist:
            pass

        weak_topics = sorted(weak_topics_map.values(), key=lambda item: item['wrong_count'], reverse=True)

        # Test uchun sarflangan vaqt (soniya) — frontend yuboradi, bo'lmasa None
        try:
            duration_seconds = int(request.data.get('duration_seconds'))
            duration_seconds = duration_seconds if 0 <= duration_seconds <= 6 * 3600 else None
        except (TypeError, ValueError):
            duration_seconds = None

        result_json = {
            "question": question_details,
            "duration_seconds": duration_seconds,
            "Topic": list(wrong_topics.values()),
            "is_paid": is_paid,
            "weak_topics": weak_topics,
            "result": [{
                "total_answers": total_answers,
                "correct_answers": correct_answers,
                "score": score
            }]
        }

        # Fan, level va topiclardan subject aniqlaymiz
        subject = None
        level = None
        first_question = Question.objects.filter(id=question_details[0]['question_id']).select_related(
            'topic__chapter__subject').first() if question_details else None

        if first_question and first_question.topic and first_question.topic.chapter:
            subject = first_question.topic.chapter.subject
            level = first_question.level

        diagnost = Diagnost_Student.objects.create(
            student=student_instance,
            level=level,
            subject=subject,
            result=result_json,
            create_date=timezone.now() + timedelta(hours=5)  # 🇺🇿 O'zbekiston vaqti
        )

        # Xato qilingan topic va chapterlarni yozamiz
        wrong_chapter_instances = set(topic.chapter for topic in wrong_topic_instances)
        diagnost.topic.set(wrong_topic_instances)
        diagnost.chapters.set(wrong_chapter_instances)

        from django_app.app_student.achievements import check_achievements_safe
        check_achievements_safe(student_instance)

        return Response(result_json)





class StudentSubjectListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        # 👉 Agar teacher yoki admin bo'lsa — barcha fanlar to'liq ochiq
        if user.role in ['teacher', 'admin']:
            all_subjects = Subject.objects.all().annotate(
                topics_count=Count("chapters__topics", distinct=True),
                questions_count=Count("chapters__topics__questions", distinct=True),
            ).order_by('order')
            result = []

            for subject in all_subjects:
                serialized = SubjectSerializer(subject, context={
                    "is_open": True,
                    "is_diagnost_open": True
                }).data
                result.append(serialized)

            return Response(result, status=status.HTTP_200_OK)

        # 👉 Student bo'lsa
        try:
            student = Student.objects.get(user=user)
            now_time = now()

            is_subscription_valid = False
            is_free_trial_active = False

            try:
                subscription = student.subscription
                if subscription.is_paid and subscription.start_date <= now_time <= subscription.end_date:
                    is_subscription_valid = True
                elif not subscription.is_paid and subscription.start_date <= now_time <= subscription.end_date:
                    is_free_trial_active = True
            except Subscription.DoesNotExist:
                pass

            all_subjects = Subject.objects.filter(active=True).select_related('classes').annotate(
                topics_count=Count("chapters__topics", distinct=True),
                questions_count=Count("chapters__topics__questions", distinct=True),
            ).order_by('order')
            result = []
            is_open = is_subscription_valid or is_free_trial_active

            # Start tarifida faqat o'quvchi tanlagan fan ochiq; qolganlari "Start Pro" belgisi bilan yopiq.
            # None — cheklov yo'q (Start Pro yoki fan tanlanmagan).
            start_only_subject_id = None
            if is_open:
                from .demo_access import start_subject_id
                start_only_subject_id = start_subject_id(student)

            # Demo: obunasiz o'quvchiga har sinfning 2 ta bepul mavzusi bor fan ochiq ko'rinadi
            demo_subject_ids = set()
            if not is_open:
                from .demo_access import demo_topic_ids_for_class
                demo_ids = set()
                for class_id in {s.classes_id for s in all_subjects if s.classes_id}:
                    demo_ids |= demo_topic_ids_for_class(class_id)
                if demo_ids:
                    demo_subject_ids = set(
                        Topic.objects.filter(id__in=demo_ids).values_list('chapter__subject_id', flat=True)
                    )

            # Diagnostika va tugatilgan mavzular — har fan uchun alohida emas, bitta so'rovda
            diagnost_subject_ids = set(
                Diagnost_Student.objects.filter(student=student).values_list('subject_id', flat=True)
            )
            # Mavzu holati: ball >= 80 — yakunlangan, topshirilgan lekin < 80 — davom etilmoqda
            progress_map = {
                row['topic__chapter__subject_id']: row
                for row in TopicProgress.objects.filter(user=student)
                .values('topic__chapter__subject_id')
                .annotate(
                    done=Count('topic', filter=Q(score__gte=80), distinct=True),
                    started=Count('topic', filter=Q(score__lt=80), distinct=True),
                )
            }

            for subject in all_subjects:
                row = progress_map.get(subject.id, {})
                is_demo = not is_open and subject.id in demo_subject_ids
                requires_pro = start_only_subject_id is not None and subject.id != start_only_subject_id
                serialized = SubjectSerializer(subject, context={
                    "is_open": (is_open and not requires_pro) or is_demo,
                    "is_diagnost_open": subject.id in diagnost_subject_ids,
                    "completed_topics": row.get('done', 0),
                    "in_progress_topics": row.get('started', 0),
                }).data
                serialized["is_demo"] = is_demo
                # Start'da tanlanmagan fan — faqat Start Pro'da ochiladi (kartada "Start Pro" belgisi)
                serialized["requires_pro"] = requires_pro

                result.append(serialized)

            return Response(result, status=status.HTTP_200_OK)

        except Student.DoesNotExist:
            return Response({"detail": "Student topilmadi"}, status=status.HTTP_404_NOT_FOUND)


class SubjectNameListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        subjects = Subject.objects.select_related("classes").order_by("order", "id")

        if request.user.role not in ["teacher", "admin", "superadmin"]:
            subjects = subjects.filter(active=True)

        data = [
            {
                "id": subject.id,
                "name_uz": subject.name_uz,
                "name_ru": subject.name_ru,
                "class_name_uz": (
                    f"{subject.classes.name}-sinf {subject.name_uz}"
                    if subject.classes else subject.name_uz
                ),
                "class_name_ru": (
                    f"{subject.classes.name}-класс {subject.name_ru}"
                    if subject.classes else subject.name_ru
                ),
            }
            for subject in subjects
        ]

        return Response(data, status=status.HTTP_200_OK)

class ChapterListBySubjectAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, subject_id):
        try:
            subject = Subject.objects.get(id=subject_id)
            chapters = Chapter.objects.filter(subject=subject).order_by('order')
            serializer = ChapterSerializer(chapters, many=True, context={'request': request})
            return Response(serializer.data, status=status.HTTP_200_OK)
        
        except Subject.DoesNotExist:
            return Response({"detail": "Subject topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        

class ChapterListBySubject_STUDENT_ID_APIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, subject_id):
        student_id = request.data.get("student_id")

        if not student_id:
            return Response({"detail": "student_id talab qilinadi"}, status=400)

        # Student tekshirish
        try:
            student = Student.objects.get(id=student_id)
        except Student.DoesNotExist:
            return Response({"detail": "Student topilmadi"}, status=404)

        # Subject topish
        try:
            subject = Subject.objects.get(id=subject_id)
        except Subject.DoesNotExist:
            return Response({"detail": "Subject topilmadi"}, status=404)

        chapters = Chapter.objects.filter(subject=subject).order_by("order")
        serializer = Chapter_STUDENT_ID_Serializer(
            chapters, many=True, context={"student": student}
        )

        return Response(serializer.data, status=200)
    


class TopicListByChapter_STUDENT_ID_APIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, chapter_id):
        """
        Teacher/Admin -> student_id talab qilinmaydi
        Student -> student_id yuborishi shart
        """

        user = request.user
        student_id = request.data.get("student_id")

        # 1️⃣ Teacher/Admin → to'g'ridan-to'g'ri qaytariladi
        if user.role in ['teacher', 'admin']:

            try:
                chapter = Chapter.objects.get(id=chapter_id)
            except Chapter.DoesNotExist:
                return Response({"detail": "Chapter topilmadi"}, status=404)

            topics = Topic.objects.filter(chapter=chapter).order_by('order')
            serializer = TopicSerializer(
                topics, many=True,
                context={"student": None, "is_staff": True}
            )
            return Response(serializer.data, status=200)

        # 2️⃣ Student → student_id talab qilinadi
        if not student_id:
            return Response({"detail": "student_id talab qilinadi"}, status=400)

        try:
            student = Student.objects.get(id=student_id)
        except Student.DoesNotExist:
            return Response({"detail": "Student topilmadi"}, status=404)

        # 3️⃣ Obuna tekshirish
        try:
            subscription = student.subscription
        except Subscription.DoesNotExist:
            return Response({"detail": "Obuna mavjud emas"}, status=403)

        if subscription.end_date < timezone.now():
            return Response({"detail": "Obuna muddati tugagan"}, status=403)

        # 4️⃣ Chapter → Topics
        try:
            chapter = Chapter.objects.get(id=chapter_id)
        except Chapter.DoesNotExist:
            return Response({"detail": "Chapter topilmadi"}, status=404)

        topics = Topic.objects.filter(chapter=chapter).order_by("order")

        serializer = Topic_STUDENT_ID_Serializer(
            topics,
            many=True,
            context={"student": student, "is_staff": False}
        )

        return Response(serializer.data, status=200)

class TopicListByChapterAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, chapter_id):
        user = request.user

        # 👨‍🏫👨‍💼 Agar teacher yoki admin bo'lsa, to'g'ridan-to'g'ri barcha mavzular ko'rsatiladi
        if user.role in ['teacher', 'admin']:
            try:
                chapter = Chapter.objects.get(id=chapter_id)
                topics = Topic.objects.filter(chapter=chapter).order_by('order')
                serializer = TopicSerializer(topics, many=True, context={'request': request})
                return Response(serializer.data, status=status.HTTP_200_OK)
            except Chapter.DoesNotExist:
                return Response({"detail": "Chapter topilmadi"}, status=status.HTTP_404_NOT_FOUND)

        # 👩‍🎓 Student bo'lsa, subscription tekshiriladi
        student = getattr(user, 'student_profile', None)
        if not student:
            return Response({"detail": "Foydalanuvchi uchun student profili topilmadi"}, status=status.HTTP_400_BAD_REQUEST)

        from .demo_access import student_can_open_subject, demo_topic_ids_for_class

        try:
            chapter = Chapter.objects.select_related('subject').get(id=chapter_id)
        except Chapter.DoesNotExist:
            return Response({"detail": "Chapter topilmadi"}, status=status.HTTP_404_NOT_FOUND)

        topics = Topic.objects.filter(chapter=chapter).order_by('order')

        # Start tarifida boshqa fan — obunasizdek (faqat demo mavzular) ishlaydi
        if student_can_open_subject(student, chapter.subject_id):
            serializer = TopicSerializer(topics, many=True, context={'request': request})
            return Response(serializer.data, status=status.HTTP_200_OK)

        # Obunasiz: faqat sinfning demo mavzulari ochiq, qolganlari to'lov talab qiladi
        demo_ids = demo_topic_ids_for_class(chapter.subject.classes_id if chapter.subject else None)
        if not any(t.id in demo_ids for t in topics) and not Topic.objects.filter(
            id__in=demo_ids, chapter__subject_id=chapter.subject_id
        ).exists():
            return Response({"detail": "Obuna mavjud emas. To'lovni amalga oshiring"}, status=status.HTTP_403_FORBIDDEN)

        data = TopicSerializer(topics, many=True, context={'request': request}).data
        for item in data:
            is_demo = item['id'] in demo_ids
            item['is_open'] = is_demo
            item['is_locked'] = not is_demo
            item['is_demo'] = is_demo
            item['requires_payment'] = not is_demo
        return Response(data, status=status.HTTP_200_OK)

class QuestionListByTopicAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, topic_id):
        level = request.query_params.get('level', None)

        try:
            topic = Topic.objects.select_related('chapter__subject').get(id=topic_id)

            from .demo_access import is_topic_available
            if not is_topic_available(request.user, topic):
                return Response(
                    {"detail": "Obuna mavjud emas. To'lovni amalga oshiring", "requires_payment": True},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if level is not None:
                questions = Question.objects.filter(topic=topic, level=level)
            else:
                questions = Question.objects.filter(topic=topic)

            serializer = CustomQuestionSerializer(questions, many=True)
            try:
                solution_status = SolutionStatus.objects.first()
                subject_is_active = solution_status.subject_is_active if solution_status else False
            except:
                subject_is_active = False

            return Response(
                {
                    "subject_is_active": subject_is_active,
                    "topic": {
                        "id": topic.id,
                        "name_uz": getattr(topic, 'name_uz', None) or topic.name,
                        "name_ru": getattr(topic, 'name_ru', None) or topic.name,
                    },
                    "questions": serializer.data
                },
                status=status.HTTP_200_OK
            )

        except Topic.DoesNotExist:
            return Response({"detail": "Mavzu topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        

from django.utils.html import strip_tags
from .math_answer_check import advanced_math_check, is_blank_answer
from .helper_coin import get_today_coin_count, get_daily_coin_limit, get_or_create_daily_log
class CheckAnswersAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django.db import transaction
        serializer = CheckAnswersSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"message": "Noto'g'ri formatdagi ma'lumotlar."}, status=400)

        with transaction.atomic():
            return self._handle(request, serializer)

    def _is_topic_accessible(self, student, topic):
        # Barcha mavzular ochiq — oldingi mavzudan 80% talab qilinmaydi
        return True

    def _handle(self, request, serializer):
        # Admin yoki Teacher bo'lsa student sifatida log yozilmaydi
        is_staff_user = request.user.role in ['teacher', 'admin']

        student_instance = None
        student_score = None
        awarded_questions = set()

        if not is_staff_user:
            try:
                student_instance = Student.objects.get(user=request.user)
                student_score, _ = StudentScore.objects.select_for_update().get_or_create(student=student_instance)
                awarded_questions = set(
                    StudentScoreLog.objects.filter(student_score=student_score).values_list('question_id', flat=True)
                )
            except Student.DoesNotExist:
                return Response({"message": "Student topilmadi"}, status=404)

            # Topic lock tekshiruvi olib tashlandi — barcha mavzular ochiq

        correct_answers = 0
        total_answers = 0
        question_details = []
        index = 1
        last_question_topic = None
        awarded_totals = {'coin': 0, 'score': 0}  # hamyon tarixi uchun
        new_log_ids = []  # shu topshiriqda yangi yechilgan misollar (gol uchun)
        gol_awarded = 0
        today_coin_count = get_today_coin_count(student_score) if not is_staff_user else 0
        daily_limit = get_daily_coin_limit() if not is_staff_user else 0
        daily_log = get_or_create_daily_log(student_instance) if not is_staff_user else None

        def process_question(question, is_correct):
            nonlocal correct_answers, student_score, awarded_questions, student_instance, today_coin_count, daily_log

            if is_correct:
                correct_answers += 1

                if not is_staff_user and question.id not in awarded_questions:
                    awarded_questions.add(question.id)

                    give_coin = False
                    if today_coin_count < daily_limit:
                        # Kunlik chegara to'lmagan: faqat tanga beriladi
                        student_score.coin += 1
                        today_coin_count += 1
                        give_coin = True
                        if daily_log is not None:
                            daily_log.coin_count += 1
                    else:
                        # Kunlik chegara to'lgan: faqat ball beriladi
                        student_score.score += 1

                    awarded_totals['coin' if give_coin else 'score'] += 1
                    score_log = StudentScoreLog.objects.create(
                        student_score=student_score,
                        question=question,
                        awarded_coin=give_coin,
                        award_type='coin' if give_coin else 'score',
                        awarded_at=timezone.now()
                    )
                    new_log_ids.append(score_log.id)

        # TEXT SAVOLLAR
        for answer in serializer.validated_data.get('text_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type='text').first()
            if not question:
                continue

            # Til mos kelishi SHART — izohni yuqoridagi TEXT blokida qarang.
            student_answer, correct_answer = pick_text_answer(answer, question)

            # Javob berilmagan savol hisobga olinmaydi (topshiriqni ochib qo'yish natija bermaydi)
            if student_answer is None or correct_answer is None or is_blank_answer(student_answer):
                continue

            # To'g'ri javobi kiritilmagan savolda bo'sh == bo'sh "to'g'ri" bo'lib qolmasin
            if is_blank_answer(correct_answer):
                is_correct = False
            else:
                is_correct = advanced_math_check(student_answer.strip(), correct_answer.strip())
            total_answers += 1
            process_question(question, is_correct)

            last_question_topic = question.topic
            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                "answer_text": student_answer
            })
            index += 1

        # CHOICE SAVOLLAR
        for answer in serializer.validated_data.get('choice_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type__in=['choice', 'image_choice']).first()
            if not question:
                continue

            selected_choices = set(answer['choices'])
            # Variant tanlanmagan savol hisobga olinmaydi
            if not selected_choices:
                continue

            correct_choices = set(Choice.objects.filter(question=question, is_correct=True).values_list('id', flat=True))
            is_correct = bool(correct_choices) and (correct_choices == selected_choices)

            total_answers += 1
            process_question(question, is_correct)

            last_question_topic = question.topic
            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                "selected_choices": list(selected_choices)
            })
            index += 1

        # COMPOSITE SAVOLLAR - BU QISMI O'ZGARDI!
        for answer in serializer.validated_data.get('composite_answers', []):
            question = Question.objects.filter(id=answer['question_id'], question_type='composite').first()
            if not question:
                continue

            # order_by('id') SHART: tartibsiz queryset da javoblar boshqa
            # kichik savolga solishtirilib, to'g'ri javob noto'g'ri deb chiqadi.
            correct_subs = list(question.sub_questions.order_by('id'))
            student_answers = answer['answers']

            # Birorta kichik savolga ham javob berilmagan bo'lsa — savol hisobga olinmaydi
            if all(is_blank_answer(a) for a in student_answers):
                continue

            # Javoblar soni kichik savollar soniga teng bo'lishi shart —
            # aks holda zip() ortiqchasini jimgina tashlab yuborardi.
            if len(student_answers) != len(correct_subs):
                all_correct = False
            else:
                all_correct = True
                for student_ans, sub_question in zip(student_answers, correct_subs):
                    if (
                        is_blank_answer(student_ans)
                        or is_blank_answer(sub_question.correct_answer)
                        or not advanced_math_check(str(student_ans), str(sub_question.correct_answer))
                    ):
                        all_correct = False
                        break

            is_correct = all_correct
            total_answers += 1
            process_question(question, is_correct)

            last_question_topic = question.topic
            question_details.append({
                "index": index,
                "question_id": question.id,
                "question_uz": question.question_text_uz,
                "question_ru": question.question_text_ru,
                "answer": is_correct,
                "sub_answers": answer['answers']
            })
            index += 1

        score = round((correct_answers / total_answers) * 100, 2) if total_answers else 0.0

        # Faqat student uchun saqlaymiz
        if not is_staff_user:
            student_score.save()
            if daily_log is not None:
                daily_log.save()

            # Hamyon tarixi: bitta topshiriq uchun bitta yozuv (tanga va ball alohida)
            from django_app.app_student.wallet import Log, log_wallet
            topic_name = getattr(last_question_topic, 'name', '') or ''
            lesson_text = f"“{topic_name}” mavzusi" if topic_name else "Mashq"
            for currency, balance in ((Log.CURRENCY_COIN, student_score.coin), (Log.CURRENCY_SCORE, student_score.score)):
                gained = awarded_totals[currency]
                if gained:
                    log_wallet(
                        student_instance.id, currency, gained, Log.SOURCE_LESSON,
                        f"{lesson_text}: {gained} ta yangi to'g'ri javob", balance_after=balance,
                        ref=f"topic:{last_question_topic.id}" if last_question_topic else "",
                    )

            # Gol: olingan tanga soniga teng (1 tanga = 1 gol). Tanga kunlik chegarali (masalan 15),
            # chegara to'lgach faqat ball beriladi va gol qo'shilmaydi — misollar cheksiz gol bermaydi.
            # Faqat ligaga qo'shilgan o'quvchiga. Bitta topshiriq — bitta yozuv (ref = birinchi ball logi)
            from django_app.app_student.gol import LESSON_GOL_PER_COIN, award_gol, is_liga_joined
            coins_gained = awarded_totals['coin']
            if coins_gained and new_log_ids and is_liga_joined(student_instance.id):
                gol_gained = coins_gained * LESSON_GOL_PER_COIN
                gol_log = award_gol(
                    student_instance.id,
                    StudentPointLog.SOURCE_LESSON,
                    gol_gained,
                    ref=f"lesson:{min(new_log_ids)}",
                    comment=f"{lesson_text}: {coins_gained} tanga olindi",
                )
                if gol_log:
                    gol_awarded = gol_gained

            # Hech bo'lmasa bitta javob yuborilgandagina mavzu natijasi yoziladi
            if last_question_topic and total_answers:
                topic_progress, _ = TopicProgress.objects.get_or_create(
                    user=student_instance, topic=last_question_topic
                )
                if score > topic_progress.score:
                    topic_progress.score = score
                topic_progress.completed_at = timezone.now()

                # Urinish ma'lumotlari (sarflangan vaqt va h.k.) — result JSON ichida
                try:
                    duration_seconds = int(request.data.get('duration_seconds'))
                    duration_seconds = duration_seconds if 0 <= duration_seconds <= 6 * 3600 else None
                except (TypeError, ValueError):
                    duration_seconds = None
                progress_result = topic_progress.result if isinstance(topic_progress.result, dict) else {}
                progress_result["attempts_count"] = (progress_result.get("attempts_count") or 0) + 1
                if duration_seconds is not None:
                    progress_result["total_duration_seconds"] = (
                        (progress_result.get("total_duration_seconds") or 0) + duration_seconds
                    )
                progress_result["last_attempt"] = {
                    "date": timezone.now().isoformat(),
                    "score": score,
                    "correct_answers": correct_answers,
                    "total_answers": total_answers,
                    "duration_seconds": duration_seconds,
                }
                topic_progress.result = progress_result
                topic_progress.save()

                # Shart bajarilgan bo'lsa yangi yutuq beriladi
                from django_app.app_student.achievements import check_achievements_safe
                check_achievements_safe(student_instance)

        response_data = {
            "gol_gained": gol_awarded,  # shu topshiriq uchun berilgan gol (ligaga qo'shilmagan bo'lsa 0)
            "question": question_details,
            "result": [{
                "total_answers": total_answers,
                "correct_answers": correct_answers,
                "score": score
            }]
        }

        # Qo'shimcha info
        if last_question_topic:
            topic = last_question_topic
            chapter = topic.chapter
            subject = chapter.subject

            response_data["info"] = {
                "topic": {"id": topic.id},
                "chapter": {"id": chapter.id},
                "subject": {"id": subject.id}
            }

            first_question_with_level = Question.objects.filter(topic=topic).first()
            if first_question_with_level:
                response_data["level"] = first_question_with_level.level

        return Response(response_data)

#############################   STUDENT BALL ###############################

class StudentScoreAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        # Agar teacher bo'lsa, oddiy javob qaytariladi
        if hasattr(user, 'teacher_profile'):
            return Response({
                "detail": "Bu sahifa faqat talaba profili uchun mo'ljallangan.",
                "score": 9999
            }, status=status.HTTP_200_OK)

        # Talaba uchun davom etadi
        try:
            student = Student.objects.get(user=user)
        except Student.DoesNotExist:
            return Response({"detail": "Talaba topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        try:
            score_obj = StudentScore.objects.get(student=student)
            return Response({
                "student": student.full_name,
                "score": score_obj.score,
                "coin": score_obj.coin,
                "sum": score_obj.som,
                "created_at": score_obj.created_at
            })
        except StudentScore.DoesNotExist:
            return Response({
                "student": student.full_name,
                "score": 0,
                "message": "Hozircha sizga hech qanday ball biriktirilmagan."
            })


class DiagnostLevelOverviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        student = Student.objects.get(user=user)
        levels = [1, 2, 3]
        data = []

        for lvl in levels:
            diagnost = Diagnost_Student.objects.filter(student=student, level=lvl).order_by('-id').first()
            if diagnost:
                score = diagnost.result['result'][0]['score']
                data.append({
                    "level": lvl,
                    "score": score
                })
            else:
                data.append({
                    "level": lvl,
                    "score": None,
                    "message": "Bu level uchun hali test topshirilmagan"
                })

        return Response(data)
    
class DiagnostLevelDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        student = Student.objects.get(user=user)
        level = request.query_params.get('level')

        if not level:
            return Response({"error": "Level parametrini yuboring"}, status=400)

        try:
            level = int(level)
        except ValueError:
            return Response({"error": "Level butun son bo'lishi kerak"}, status=400)

        diagnost = Diagnost_Student.objects.filter(student=student, level=level).order_by('-id').first()
        if not diagnost:
            return Response({"message": "Bu level uchun hali test topshirilmagan"}, status=404)

        topics = diagnost.topic.all()
        topic_list = [
            {"id": topic.id, "name_uz": topic.name_uz, "name_ru": topic.name_ru}
            for topic in topics
        ]

        return Response({
            "level": level,
            "topics": topic_list
        })
    

class Diagnostika_TopicDetailAPIView(APIView):
    def get(self, request, id):
        topic = get_object_or_404(Topic, id=id)
        serializer = TopicSerializer1(topic)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
import unicodedata

def slugify_uz(text):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^\w\s-]', '', text.lower()).strip().replace(' ', '-')

def slugify_ru(text):
    return re.sub(r'\s+', '-', text.strip().lower())

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404

class PathFromIdsAPIView(APIView):
    def post(self, request):
        subject_id = request.data.get("subject")
        chapter_id = request.data.get("chapter")
        topic_id = request.data.get("topic")  # optional

        if not subject_id:
            return Response({"error": "Subject ID majburiy"}, status=400)

        subject = get_object_or_404(Subject, id=subject_id)

        # Faqat subject bo'lsa, faqat subjectni qaytaramiz
        if not chapter_id:
            subject_data = {
                "id": str(subject.id),
                "title_uz": f"{subject.classes.name}-sinf {subject.name}",
                "title_ru": f"{subject.classes.name}-класс {subject.name}"
            }
            return Response([subject_data], status=status.HTTP_200_OK)

        # chapter bo'lsa, uni ham qaytaramiz
        chapter = get_object_or_404(Chapter, id=chapter_id, subject=subject)
        response_data = [
            {
                "id": str(subject.id),
                "title_uz": f"{subject.classes.name}-sinf {subject.name}",
                "title_ru": f"{subject.classes.name}-класс {subject.name}"
            },
            {
                "id": str(chapter.id),
                "title_uz": chapter.name_uz,
                "title_ru": chapter.name_ru
            }
        ]

        # topic bo'lsa, uni ham qo'shamiz
        if topic_id:
            topic = get_object_or_404(Topic, id=topic_id, chapter=chapter)
            response_data.append({
                "id": str(topic.id),
                "title_uz": topic.name_uz,
                "title_ru": topic.name_ru
            })

        return Response(response_data, status=status.HTTP_200_OK)


class PathFromIdsStudentAPIView(APIView):
    def post(self, request):
        student_id = request.data.get("student")
        subject_id = request.data.get("subject")
        chapter_id = request.data.get("chapter")
        topic_id = request.data.get("topic")

        # Studentni tekshiramiz
        if not student_id:
            return Response({"error": "Student ID majburiy"}, status=400)

        student = get_object_or_404(Student, id=student_id)

        # Subjectni tekshiramiz
        if not subject_id:
            return Response({"error": "Subject ID majburiy"}, status=400)

        subject = get_object_or_404(Subject, id=subject_id)

        # Javob tuzish
        path_data = []

        # Faqat subject bo'lsa
        if not chapter_id:
            path_data.append({
                "id": str(subject.id),
                "title_uz": f"{subject.classes.name}-sinf {subject.name_uz}",
                "title_ru": f"{subject.classes.name}-класс {subject.name_ru}"
            })
        else:
            # chapterni ham qo'shamiz
            chapter = get_object_or_404(Chapter, id=chapter_id, subject=subject)
            path_data.extend([
                {
                    "id": str(subject.id),
                    "title_uz": f"{subject.classes.name}-sinf {subject.name_uz}",
                    "title_ru": f"{subject.classes.name}-класс {subject.name_ru}"
                },
                {
                    "id": str(chapter.id),
                    "title_uz": chapter.name_uz,
                    "title_ru": chapter.name_ru
                }
            ])

            # agar topic bo'lsa, uni ham qo'shamiz
            if topic_id:
                topic = get_object_or_404(Topic, id=topic_id, chapter=chapter)
                path_data.append({
                    "id": str(topic.id),
                    "title_uz": topic.name_uz,
                    "title_ru": topic.name_ru
                })

        # Yakuniy response
        response_data = {
            "student": {
                "id": student.id,
                "full_name": student.full_name
            },
            "path": path_data
        }

        return Response(response_data, status=status.HTTP_200_OK)
