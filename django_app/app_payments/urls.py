# urls.py
from django.urls import path
from .views import (
    PaymentCallbackAPIView, InitiatePaymentAPIView, 
    SubscriptionTrialDaysAPIView, MyPaymentsAPIView, CheckCouponAPIView, SubscriptionPlanListAPIView, PaymentTeacherListAPIView,
    PaymentSuperAdminAPIView, LigaEntryPaymentAPIView
)
from .VIEW.subscriptionplancrud import SubscriptionPlanCRUDAPIView, SubscriptionCategoryCRUDAPIView, SubscriptionBenefitCRUDAPIView
from .VIEW.subscription_setting_crud import SubscriptionSettingCRUDAPIView
from .VIEW.tariff_feature_setting import TariffFeatureSettingAPIView, AppEffectsAPIView
from .VIEW.subscription_crud import SubscriptionCRUDAPIView, MySubscriptionAPIView
urlpatterns = [
    path("payment-callback/", PaymentCallbackAPIView.as_view(), name="payment-callback"),
    path("initiate-payment/", InitiatePaymentAPIView.as_view(), name="initiate-payment"),
    path("liga-entry/", LigaEntryPaymentAPIView.as_view(), name="liga-entry-payment"),
    path("subscription/trial_days/", SubscriptionTrialDaysAPIView.as_view(), name="initiate-payment"),
    path('my-payments/', MyPaymentsAPIView.as_view(), name='my-payments'),
    path('check-coupon/', CheckCouponAPIView.as_view(), name='my-payments'),
    path('plans/', SubscriptionPlanListAPIView.as_view(), name='subscription-plan-list'),
    path("teacher/payments/", PaymentTeacherListAPIView.as_view(), name="teacher-payment-list"),


    #############################   SUPER ADMIN ###########################################
    path("superadmin/subscription-plan/", SubscriptionPlanCRUDAPIView.as_view()),          # GET list, POST create
    path("superadmin/subscription-plan/<int:pk>/", SubscriptionPlanCRUDAPIView.as_view()),
    path("superadmin/payments/", PaymentSuperAdminAPIView.as_view(), name="superadmin-payment-list"),
    path("superadmin/payments/<int:pk>/", PaymentSuperAdminAPIView.as_view(), name="superadmin-payment-detail"),




    path("superadmin/subscription-categories/", SubscriptionCategoryCRUDAPIView.as_view(), name="subscription-category-list-create"),
    path("superadmin/subscription-categories/<int:pk>/",SubscriptionCategoryCRUDAPIView.as_view(),name="subscription-category-detail"),
    path("superadmin/subscription-benefits/",SubscriptionBenefitCRUDAPIView.as_view(),name="subscription-benefit-list-create"),
    path("superadmin/subscription-benefits/<int:pk>/",SubscriptionBenefitCRUDAPIView.as_view(),name="subscription-benefit-detail"),

    path("superadmin/subscription-setting/", SubscriptionSettingCRUDAPIView.as_view()),
    path("superadmin/subscription-setting/<int:pk>/", SubscriptionSettingCRUDAPIView.as_view()),
    # Mentor "Boshqaruv" — Start tarifi imkoniyatlari (GET, PATCH)
    path("superadmin/tariff-features/", TariffFeatureSettingAPIView.as_view()),
    path("app-effects/", AppEffectsAPIView.as_view()),

    # Subscription CRUD (superadmin/admin)
    path("superadmin/subscriptions/", SubscriptionCRUDAPIView.as_view()),
    path("superadmin/subscriptions/<int:pk>/", SubscriptionCRUDAPIView.as_view()),

    # Student o'z obunasini ko'radi
    path("my-subscription/", MySubscriptionAPIView.as_view()),
]
