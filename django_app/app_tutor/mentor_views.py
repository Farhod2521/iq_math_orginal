"""
Mentor (teacher) va superadmin uchun: o'qituvchilar (tutor) guruhlari statistikasi.

Faqat o'qish uchun — qaysi o'qituvchida qaysi guruhlar bor va ularda kimlar o'qiydi.
"""

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from django_app.app_management.permissions import IsTeacherOrSuperAdmin
from django_app.app_user.models import Student, Tutor

from .helpers import get_group_average_map
from .models import TutorGroup, TutorGroupInvitation
from .serializers import TutorStudentBriefSerializer


def _group_dict(group, average_map):
    return {
        'id': group.id,
        'name': group.name,
        'description': group.description,
        'is_active': group.is_active,
        'student_count': group.student_count,
        'average_score': average_map.get(group.id, 0.0),
        'created_at': group.created_at.strftime('%d/%m/%Y %H:%M') if group.created_at else None,
    }


def _tutor_dict(tutor):
    return {
        'id': tutor.id,
        'full_name': tutor.full_name,
        'identification': tutor.identification,
        'phone': getattr(tutor.user, 'phone', None),
        'region': tutor.region,
        'districts': tutor.districts,
    }


class MentorTutorGroupsAPIView(APIView):
    """
    GET /api/v1/tutor/mentor/tutor-groups/?search=&only_with_groups=1

    O'qituvchilar ro'yxati — har birining guruhlari va o'quvchilar soni bilan.
    search: o'qituvchi ismi/ID/telefoni yoki guruh nomi bo'yicha.
    """
    permission_classes = [IsTeacherOrSuperAdmin]

    def get(self, request):
        groups_qs = TutorGroup.objects.annotate(student_count=Count('students', distinct=True)).order_by('name')

        tutors = Tutor.objects.select_related('user').annotate(
            groups_count=Count('tutor_groups', distinct=True),
            students_count=Count('tutor_groups__students', distinct=True),
        ).prefetch_related(Prefetch('tutor_groups', queryset=groups_qs, to_attr='group_list'))

        search = (request.GET.get('search') or '').strip()
        if search:
            tutors = tutors.filter(
                Q(full_name__icontains=search)
                | Q(identification__icontains=search)
                | Q(user__phone__icontains=search)
                | Q(tutor_groups__name__icontains=search)
            ).distinct()

        only_with_groups = (request.GET.get('only_with_groups') or '').lower() in ('1', 'true', 'yes')
        if only_with_groups:
            tutors = tutors.filter(groups_count__gt=0)

        tutors = list(tutors.order_by('-groups_count', '-students_count', 'full_name'))

        group_ids = [group.id for tutor in tutors for group in tutor.group_list]
        average_map = get_group_average_map(group_ids)

        data = []
        for tutor in tutors:
            item = _tutor_dict(tutor)
            item['groups_count'] = tutor.groups_count
            item['students_count'] = tutor.students_count
            item['groups'] = [_group_dict(group, average_map) for group in tutor.group_list]
            data.append(item)

        # Umumiy statistika qidiruvdan qat'i nazar butun tizim bo'yicha
        summary = {
            'tutors_count': Tutor.objects.count(),
            'tutors_with_groups': Tutor.objects.filter(tutor_groups__isnull=False).distinct().count(),
            'groups_count': TutorGroup.objects.count(),
            'active_groups_count': TutorGroup.objects.filter(is_active=True).count(),
            'students_in_groups': Student.objects.filter(tutor_groups__isnull=False).distinct().count(),
            # Guruhga taklif qilingan, lekin hali javob bermagan o'quvchilar
            'pending_students': TutorGroupInvitation.objects.filter(
                status=TutorGroupInvitation.STATUS_PENDING
            ).values('student_id').distinct().count(),
        }

        return Response({'summary': summary, 'tutors': data}, status=status.HTTP_200_OK)


class MentorTutorGroupDetailAPIView(APIView):
    """
    GET /api/v1/tutor/mentor/tutor-groups/<pk>/

    Guruh detali: o'qituvchi, o'quvchilar va javob kutilayotgan takliflar.
    """
    permission_classes = [IsTeacherOrSuperAdmin]

    def get(self, request, pk):
        students_qs = Student.objects.select_related(
            'user', 'class_name', 'class_name__classes'
        ).prefetch_related('tutor_groups').order_by('full_name')
        group = get_object_or_404(
            TutorGroup.objects.select_related('tutor', 'tutor__user')
            .annotate(student_count=Count('students', distinct=True))
            .prefetch_related(Prefetch('students', queryset=students_qs)),
            pk=pk,
        )
        tutor = group.tutor

        data = _group_dict(group, get_group_average_map([group.id]))
        data['tutor'] = _tutor_dict(tutor)
        data['students'] = TutorStudentBriefSerializer(
            group.students.all(), many=True, context={'tutor': tutor}
        ).data

        pending = TutorGroupInvitation.objects.filter(
            group=group, status=TutorGroupInvitation.STATUS_PENDING
        ).select_related('student', 'student__user')
        data['pending_invitations'] = [
            {
                'id': invitation.id,
                'student_id': invitation.student_id,
                'full_name': invitation.student.full_name,
                'identification': invitation.student.identification,
                'created_at': invitation.created_at.strftime('%d/%m/%Y %H:%M'),
            }
            for invitation in pending
        ]

        return Response(data, status=status.HTTP_200_OK)
