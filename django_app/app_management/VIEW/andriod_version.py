from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django_app.app_management.models import AndroidVersion
from django_app.app_management.serializers import AndroidVersionSerializer
from django_app.app_payments.VIEW.subscription_setting_crud import IsSuperAdminOrMentor


class AndroidVersionAPIView(APIView):
    """
    Mobil ilovaning so'nggi versiyasi (BAZADA FAQAT BITTA YOZUV BO'LADI).

    GET  — hamma uchun ochiq: mobil ilova ochilganda tekshiradi va eski
           versiyadagi foydalanuvchiga "Yangilang" oynasini ko'rsatadi.
    PUT / PATCH / POST — faqat superadmin yoki mentor ("Boshqaruv" sahifasi):
           versiya raqami va majburiy yangilash belgisini o'zgartiradi.
    """

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsSuperAdminOrMentor()]

    def get_object(self):
        obj, created = AndroidVersion.objects.get_or_create(
            id=1,
            defaults={
                "android_latest_version": "1.0.0",
                "android_force_update": False,
                "ios_latest_version": "1.0.0",
                "ios_force_update": False,
            }
        )
        return obj

    # 📥 CLIENT UCHUN (ANDROID / IOS)
    def get(self, request):
        obj = self.get_object()
        serializer = AndroidVersionSerializer(obj)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # 🛠 ADMIN / MENTOR UCHUN (UPDATE)
    def put(self, request):
        obj = self.get_object()
        serializer = AndroidVersionSerializer(
            obj, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request):
        return self.put(request)

    # POST ham PUT bilan bir xil ishlaydi
    def post(self, request):
        return self.put(request)
