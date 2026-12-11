from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from django_app.app_payments.models import TariffFeatureSetting
from django_app.app_payments.VIEW.subscription_setting_crud import IsSuperAdminOrMentor


class TariffFeatureSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = TariffFeatureSetting
        fields = ['start_all_classes', 'start_chat', 'start_send_to_mentor', 'snow_effect', 'updated_at']
        read_only_fields = ['updated_at']


class TariffFeatureSettingAPIView(APIView):
    """Mentor "Boshqaruv" sahifasi: Start tarifidagi imkoniyatlarni yoqish/o'chirish.
    GET — joriy holat; PATCH — bitta yoki bir nechta maydonni o'zgartirish."""
    permission_classes = [IsSuperAdminOrMentor]

    def get(self, request):
        return Response(TariffFeatureSettingSerializer(TariffFeatureSetting.get_solo()).data)

    def patch(self, request):
        obj = TariffFeatureSetting.get_solo()
        serializer = TariffFeatureSettingSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class AppEffectsAPIView(APIView):
    """Mobil ilova uchun ochiq (tokensiz) sozlamalar: "Boshqaruv" → "Effekt" bo'limi.
    Login sahifasida ham o'qiladi, shuning uchun autentifikatsiya talab qilinmaydi.
    GET → {"snow": true/false}"""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        setting = TariffFeatureSetting.get_solo()
        return Response({"snow": bool(setting.snow_effect)})
