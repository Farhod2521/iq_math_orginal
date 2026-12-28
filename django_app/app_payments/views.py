# views.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from django.conf import settings
from .models import Payment, Subscription, SubscriptionSetting, SubscriptionPlan, TariffFeatureSetting
from django_app.app_management.models import  Coupon_Tutor_Student, CouponUsage_Tutor_Student, ReferralAndCouponSettings
from datetime import timedelta
import hashlib
from .utils import (
    get_multicard_token, expire_pending_payments, plan_base_price, coupon_discount_amount,
    normalize_payment_system, SECRET_KEY as MULTICARD_SECRET_KEY,
)
from django_app.app_user.models import Student, User
import requests
import uuid
from rest_framework.permissions import IsAuthenticated
from datetime import datetime
from dateutil.relativedelta import relativedelta
from .serializers import PaymentSerializer, SubscriptionPlanSerializer, PaymentTeacherSerializer, PaymentSuperAdminSerializer
from django_app.app_student.models import  StudentCouponTransaction
from django_app.app_tutor.models import TutorCouponTransaction
from django_app.app_teacher.models import TeacherCouponTransaction
from django.db.models import Q
from rest_framework.permissions import BasePermission
URL_TEST = "https://dev-mesh.multicard.uz"
URL_DEV = "https://mesh.multicard.uz"
def resolve_paying_student(request):
    """
    To'lov kim uchun: o'quvchi o'zi uchun yoki ota-ona tasdiqlangan farzandi uchun
    (request.data["student_id"]). Topilmasa None.
    """
    student = getattr(request.user, "student_profile", None)
    if student is not None:
        return student
    parent = getattr(request.user, "parent_profile", None)
    student_id = request.data.get("student_id")
    if parent is not None and student_id:
        from django_app.app_user.models import ParentStudentRelation
        relation = ParentStudentRelation.objects.filter(
            parent=parent, student_id=student_id, is_confirmed=True
        ).select_related("student").first()
        return relation.student if relation else None
    return None


class InitiatePaymentAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Ma'lumotlarni olish
        subscription_id = request.data.get('subscription_id')
        coupon_code = request.data.get('coupon_code', None)
        
        # O'quvchi o'zi yoki ota-ona farzandi uchun (student_id)
        student = resolve_paying_student(request)
        if student is None:
            return Response({"error": "Talaba topilmadi"}, status=status.HTTP_404_NOT_FOUND)

        # Muddatidan o'tgan pending paymentlarni failed holatiga o'tkazamiz
        expire_pending_payments(student=student)

        # Subscription plan tekshirish
        if not subscription_id:
            return Response({"error": "subscription_id kiritilmadi"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            plan = SubscriptionPlan.objects.get(id=subscription_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            return Response({"error": "Obuna rejasi topilmadi"}, status=status.HTTP_400_BAD_REQUEST)

        # Asl narxni hisoblash (planning o'zidagi chegirma bilan)
        original_price = plan_base_price(plan)

        # Kupon tekshirish
        discount_percent = 0
        coupon_type = None
        coupon_obj = None
        coupon_owner_name = None
        sale_price = original_price
        
        # Standart matn
        coupon_text = f"IQMATH.UZ {plan.get_months_display()} obuna to'lovi"

        # Keshbek sozlamalari - BARCHA HOLATLAR UCHUN
        cashback_settings = ReferralAndCouponSettings.objects.first()
        
        # ✅ DEFAULT: Hech qanday kupon bo'lmasa, keshbek BERILMAYDI
        student_cashback_amount = 0
        teacher_cashback_amount = 0

        if coupon_code:
            try:
                coupon_obj = Coupon_Tutor_Student.objects.get(
                    code=coupon_code, 
                    is_active=True,
                    valid_from__lte=timezone.now(),
                    valid_until__gte=timezone.now()
                )
                
                discount_percent = coupon_obj.discount_percent
                
                # Kupon turini aniqlash
                if coupon_obj.created_by_tutor:
                    coupon_type = "tutor"
                    coupon_owner_name = coupon_obj.created_by_tutor.full_name
                    
                    # ✅ TUTOR KUPONI: Faqat tutorga keshbek
                    if cashback_settings:
                        teacher_cashback_percent = cashback_settings.coupon_teacher_cashback_percent
                        teacher_cashback_amount = sale_price * teacher_cashback_percent / 100
                        student_cashback_amount = 0  # Studentga keshbek BERILMAYDI
                    
                elif coupon_obj.created_by_student:
                    coupon_type = "student"
                    coupon_owner_name = coupon_obj.created_by_student.full_name
                    
                    # ✅ STUDENT KUPONI: Faqat studentga (kupon egasi) keshbek
                    if cashback_settings:
                        student_cashback_percent = cashback_settings.coupon_student_cashback_percent
                        student_cashback_amount = sale_price * student_cashback_percent / 100
                        teacher_cashback_amount = 0  # Teacherga keshbek BERILMAYDI
                    
                else:
                    coupon_type = "system"
                    # ✅ SYSTEM KUPONI: Hech kimga keshbek BERILMAYDI
                    student_cashback_amount = 0
                    teacher_cashback_amount = 0
                
                # Sale price = original_price - 1 oylik kupon chegirma (check-coupon bilan bir xil)
                sale_price = max(original_price - coupon_discount_amount(discount_percent), 0)
                
                # Matnni yaratish
                if coupon_owner_name:
                    coupon_text = f"IQMATH {discount_percent}% chegirma asosida {plan.get_months_display()} to'lov"
                else:
                    coupon_text = f"IQMATH {discount_percent}% chegirma asosida {plan.get_months_display()} to'lov"
                    
            except Coupon_Tutor_Student.DoesNotExist:
                return Response({"error": "Kupon topilmadi yoki muddati tugagan"}, status=status.HTTP_400_BAD_REQUEST)

        # Token olish
        try:
            token = get_multicard_token()
        except Exception as e:
            return Response({"error": "Token olishda xatolik", "details": str(e)}, status=500)

        # Ota-ona farzandi uchun to'layaptimi
        paying_parent = None
        if getattr(request.user, "student_profile", None) is None:
            paying_parent = getattr(request.user, "parent_profile", None)

        # To'lovdan keyin qaytish sahifasi: ota-ona — farzand sahifasiga, o'quvchi — bosh sahifaga
        return_url = "https://iqmath.uz/"
        if paying_parent is not None:
            return_url = f"https://iqmath.uz/dashboard/parent/my-children/{student.id}"

        # Tranzaksiya ID yaratish
        transaction_id = str(uuid.uuid4())
        headers = {"Authorization": f"Bearer {token}"}
        amount_in_tiyin = int(sale_price * 100)
        
        # Multicardga jo'natiladigan ma'lumotlar
        data = {
            "store_id": 1915,
            "amount": amount_in_tiyin,
            "invoice_id": transaction_id,
            "return_url": return_url,
            "callback_url": "https://api.iqmath.uz/api/v1/payments/payment-callback/",
            "ofd": [
                {
                    "vat": 0,
                    "price": amount_in_tiyin,
                    "qty": 1,
                    "name": coupon_text,
                    "package_code": "1165336",
                    "mxik": "10899001001000000",
                    "total": amount_in_tiyin
                }
            ]
        }

        # Multicardga so'rov yuborish
        try:
            response = requests.post(f"{URL_DEV}/payment/invoice", headers=headers, json=data)
        except requests.exceptions.RequestException as e:
            return Response({"error": "Multicard bilan bog'lanishda xatolik", "details": str(e)}, status=500)

        if response.status_code != 200:
            return Response({"error": "To'lov yaratilishda xatolik", "details": response.text}, status=500)

        # ✅ TO'G'RI KESHBEK QIYMATLARI BILAN TO'LOVNI YARATISH
        payment = Payment.objects.create(
            student=student,
            amount=sale_price,
            original_amount=original_price,
            transaction_id=transaction_id,
            status="pending",
            # Multicard orqali boshlanadi; aniq tizim (click, payme, uzcard...) callback'da yoziladi
            payment_gateway="multicard",
            paid_by_parent=paying_parent,
            coupon=coupon_obj,
            coupon_type=coupon_type,
            discount_percent=discount_percent,
            student_cashback_amount=student_cashback_amount,
            teacher_cashback_amount=teacher_cashback_amount,
            subscription_months=plan.months,
            plan=plan,
        )

        # Agar kupon ishlatilgan bo'lsa, foydalanish tarixini yozish
        if coupon_obj:
            CouponUsage_Tutor_Student.objects.create(
                coupon=coupon_obj,
                used_by_student=student,
                used_by_tutor=coupon_obj.created_by_tutor if coupon_obj.created_by_tutor else None
            )

        payment_data = response.json()
        return Response({
            "payment_data": payment_data,
            "checkout_url": (payment_data.get("data") or {}).get("checkout_url") if isinstance(payment_data, dict) else None,
            "payment_id": payment.id,
            "paid_by_parent": paying_parent is not None,
            "price_details": {
                "original_price": original_price,
                "sale_price": sale_price,
                "discount_percent": discount_percent,
                "coupon_type": coupon_type,
                "subscription_months": plan.months,
                "subscription_name": plan.get_months_display(),
                "cashback_details": {
                    "student_cashback": student_cashback_amount,
                    "teacher_cashback": teacher_cashback_amount
                }
            }
        }, status=200)

class LigaEntryPaymentAPIView(APIView):
    """
    Ligaga kirish to'lovi (mavsumda "payment_required" yoqilgan bo'lsa).
    POST /api/v1/payments/liga-entry/  {"season_id": 3}
    Javob: checkout_url — Multicard to'lov sahifasi. To'lovdan keyin "Ligaga qo'shilish" ochiladi.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from django_app.app_liga.models import LigaSeason
        from django_app.app_liga.services import has_paid_entry

        student = getattr(request.user, "student_profile", None)
        if student is None:
            return Response({"error": "Talaba topilmadi"}, status=status.HTTP_404_NOT_FOUND)

        season = LigaSeason.objects.filter(
            id=request.data.get("season_id"), is_published=True, closed_at__isnull=True
        ).first()
        if season is None:
            return Response({"error": "Mavsum topilmadi yoki yopilgan"}, status=status.HTTP_400_BAD_REQUEST)
        if not season.is_paid_entry:
            return Response({"error": "Bu mavsumda liga to'lovi talab qilinmaydi"}, status=status.HTTP_400_BAD_REQUEST)
        if has_paid_entry(season, student):
            return Response({"error": "To'lov allaqachon qilingan", "entry_paid": True}, status=status.HTTP_400_BAD_REQUEST)

        expire_pending_payments(student=student)

        try:
            token = get_multicard_token()
        except Exception as e:
            return Response({"error": "Token olishda xatolik", "details": str(e)}, status=500)

        price = season.entry_fee
        transaction_id = str(uuid.uuid4())
        amount_in_tiyin = int(price * 100)
        data = {
            "store_id": 1915,
            "amount": amount_in_tiyin,
            "invoice_id": transaction_id,
            "return_url": "https://iqmath.uz/liga",
            "callback_url": "https://api.iqmath.uz/api/v1/payments/payment-callback/",
            "ofd": [
                {
                    "vat": 0,
                    "price": amount_in_tiyin,
                    "qty": 1,
                    "name": f"IQMATH Liga {season.number}-mavsum ishtirok to'lovi",
                    "package_code": "1165336",
                    "mxik": "10899001001000000",
                    "total": amount_in_tiyin,
                }
            ],
        }
        try:
            response = requests.post(
                f"{URL_DEV}/payment/invoice",
                headers={"Authorization": f"Bearer {token}"},
                json=data,
                timeout=20,
            )
        except requests.exceptions.RequestException as e:
            return Response({"error": "Multicard bilan bog'lanishda xatolik", "details": str(e)}, status=500)
        if response.status_code != 200:
            return Response({"error": "To'lov yaratilishda xatolik", "details": response.text}, status=500)

        payment = Payment.objects.create(
            student=student,
            amount=price,
            original_amount=price,
            transaction_id=transaction_id,
            status="pending",
            payment_gateway="multicard",
            purpose=Payment.PURPOSE_LIGA,
            liga_season=season,
            subscription_months=0,
        )

        payment_data = response.json()
        return Response({
            "payment_data": payment_data,
            "checkout_url": (payment_data.get("data") or {}).get("checkout_url") if isinstance(payment_data, dict) else None,
            "payment_id": payment.id,
            "amount": float(price),
        }, status=200)


import logging

logger = logging.getLogger(__name__)

class PaymentCallbackAPIView(APIView):
    """
    Multicard to'lov callback API
    """
    authentication_classes = []
    permission_classes = []

    def generate_sign(self, store_id, invoice_id, amount, secret):
        """MD5 signature yaratish"""
        raw = f"{store_id}{invoice_id}{amount}{secret}"
        return hashlib.md5(raw.encode()).hexdigest()

    def post(self, request):
        """
        Multicard dan kelgan to'lov callback ni qayta ishlash
        """
        try:
            # 1. Ma'lumotlarni olish va validatsiya qilish
            expire_pending_payments()
            data = request.data
            logger.info(f"🔔 Payment callback received: {data}")
            
            store_id = str(data.get("store_id", ""))
            invoice_id = str(data.get("invoice_id", ""))
            amount = str(data.get("amount", ""))
            received_sign = data.get("sign", "")
            payment_time = data.get("payment_time")
            uuid_val = data.get("uuid")
            invoice_uuid = data.get("invoice_uuid")
            billing_id = data.get("billing_id")
            # Foydalanuvchi checkout'da tanlagan to'lov tizimi: click, payme, uzcard, humo...
            payment_system = normalize_payment_system(data.get("ps"))
            card_pan = data.get("card_pan")
            receipt_url = data.get("receipt_url")

            # 2. Signature tekshirish
            # Secret bo'sh bo'lsa imzoni istalgan odam yasay oladi — shuning uchun qabul qilinmaydi
            if not MULTICARD_SECRET_KEY:
                logger.error("❌ .env da MULTICARD_SECRET yo'q — callback rad etildi")
                return Response({"error": "Payment is not configured"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            EXPECTED_SIGN = self.generate_sign(store_id, invoice_id, amount, MULTICARD_SECRET_KEY)

            if received_sign != EXPECTED_SIGN:
                logger.error(f"❌ Invalid signature. Expected: {EXPECTED_SIGN}, Received: {received_sign}")
                return Response({"error": "Invalid signature"}, status=status.HTTP_400_BAD_REQUEST)

            # 3. Paymentni topish
            try:
                payment = Payment.objects.get(transaction_id=invoice_id)
                logger.info(f"✅ Payment found: ID={payment.id}, Student={payment.student.full_name}, Amount={payment.amount}")
            except Payment.DoesNotExist:
                logger.error(f"❌ Payment not found with transaction_id: {invoice_id}")
                return Response({"error": "Payment not found"}, status=status.HTTP_404_NOT_FOUND)

            # Callback qayta kelsa, obuna ikkinchi marta uzaytirilmasin
            if payment.status == "success":
                logger.info(f"ℹ️ Payment already processed: {payment.id}")
                return Response({"status": "ok", "message": "Payment already processed"}, status=status.HTTP_200_OK)

            # 4. Payment statusini yangilash
            payment.store_id = store_id
            payment.invoice_uuid = invoice_uuid
            payment.uuid = uuid_val
            payment.billing_id = billing_id
            payment.sign = received_sign
            payment.status = "success"
            payment.payment_date = timezone.now()
            payment.receipt_url = receipt_url or f"https://mesh.multicard.uz/invoice/{uuid_val}"
            if payment_system:
                payment.payment_gateway = payment_system
            if card_pan:
                payment.card_pan = str(card_pan)[:32]
            payment.save()
            logger.info(f"✅ Payment status updated to SUCCESS: {payment.id}")

            # Liga kirish to'lovi: obuna uzaytirilmaydi, keshbek berilmaydi
            if payment.purpose == Payment.PURPOSE_LIGA:
                logger.info(f"🏆 Liga entry payment processed: {payment.id} (season={payment.liga_season_id})")
                return Response({"status": "ok", "message": "Payment processed successfully"}, status=status.HTTP_200_OK)

            # 5. KESHBEK LOGIKASI
            self._process_cashback(payment)

            # 6. SUBSCRIPTION YANGILASH/YARATISH
            self._process_subscription(payment)

            logger.info(f"🎉 Payment callback successfully processed: {payment.id}")
            return Response({"status": "ok", "message": "Payment processed successfully"}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"💥 Payment callback error: {str(e)}", exc_info=True)
            return Response({"error": "Internal server error"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def _process_cashback(self, payment):
        """Keshbeklarni taqsimlash"""
        try:
            if not payment.coupon or not payment.coupon_type:
                logger.info("ℹ️ No coupon used, skipping cashback processing")
                return

            logger.info(f"💰 Processing cashback for coupon type: {payment.coupon_type}")

            if payment.coupon_type == "tutor" and payment.coupon.created_by_tutor:
                # TUTOR KUPONI: Faqat tutorga keshbek
                if payment.teacher_cashback_amount > 0:
                    TutorCouponTransaction.objects.create(
                        student=payment.student,
                        tutor=payment.coupon.created_by_tutor,
                        coupon=payment.coupon,
                        payment_amount=payment.amount,
                        cashback_amount=payment.teacher_cashback_amount
                    )
                    
                    tutor = payment.coupon.created_by_tutor
                    old_balance = tutor.balance
                    tutor.balance += payment.teacher_cashback_amount
                    tutor.save()
                    
                    logger.info(f"👨‍🏫 Teacher cashback added: {payment.teacher_cashback_amount} to {tutor.full_name} (Balance: {old_balance} -> {tutor.balance})")

            elif payment.coupon_type == "student" and payment.coupon.created_by_student:
                # STUDENT KUPONI: Faqat studentga (kupon egasi) keshbek
                if payment.student_cashback_amount > 0:
                    StudentCouponTransaction.objects.create(
                        student=payment.student,
                        by_student=payment.coupon.created_by_student,
                        coupon=payment.coupon,
                        payment_amount=payment.amount,
                        cashback_amount=payment.student_cashback_amount
                    )
                    
                    student_owner = payment.coupon.created_by_student
                    old_balance = student_owner.balance
                    student_owner.balance += payment.student_cashback_amount
                    student_owner.save()
                    
                    logger.info(f"👨‍🎓 Student cashback added: {payment.student_cashback_amount} to {student_owner.full_name} (Balance: {old_balance} -> {student_owner.balance})")

            elif payment.coupon_type == "system":
                # SYSTEM KUPONI: Hech kimga keshbek berilmaydi
                logger.info("ℹ️ System coupon used, no cashback applied")

                # SYSTEM kuponida transaction tarixini yaratish (cashback yo'q)
                if payment.coupon.created_by_tutor:   # kuponni kim yaratganiga qarab
                    TeacherCouponTransaction.objects.create(
                        student=payment.student,
                        teacher=payment.coupon.created_by_tutor,
                        coupon=payment.coupon,
                        payment_amount=payment.amount
                    )
                    logger.info(f"📝 TeacherCouponTransaction CREATED (system coupon): {payment.coupon.code}")


            # Kupon foydalanish tarixini yozish
            CouponUsage_Tutor_Student.objects.create(
                coupon=payment.coupon,
                used_by_student=payment.student,
                used_by_tutor=payment.coupon.created_by_tutor if payment.coupon.created_by_tutor else None
            )
            logger.info(f"📝 Coupon usage recorded: {payment.coupon.code}")

        except Exception as e:
            logger.error(f"💥 Cashback processing error: {str(e)}", exc_info=True)
            # Cashback xatosi to'lovni to'xtatmasligi kerak

    def _process_subscription(self, payment):
        """Subscriptionni yangilash/yaratish"""
        try:
            now = timezone.now()
            
            # Subscription months ni tekshirish
            subscription_months = payment.subscription_months
            if not subscription_months:
                subscription_months = 1
                logger.warning(f"⚠️ subscription_months not found, using default: {subscription_months}")
            else:
                logger.info(f"📅 Subscription months: {subscription_months}")

            # Subscription mavjudligini tekshirish
            try:
                subscription = Subscription.objects.get(student=payment.student)
                logger.info(f"📋 Existing subscription found: ID={subscription.id}")
                
                # Yangi tugash sanasini hisoblash
                if subscription.end_date and subscription.end_date > now:
                    # Obuna hali amal qilmoqda - muddatni uzaytiramiz
                    new_end_date = subscription.end_date + relativedelta(months=subscription_months)
                    logger.info(f"📈 Extending existing subscription from {subscription.end_date} to {new_end_date}")
                else:
                    # Obuna muddati tugagan - yangi muddat belgilaymiz
                    new_end_date = now + relativedelta(months=subscription_months)
                    logger.info(f"🔄 Subscription expired, setting new end date: {new_end_date}")
                
                # Subscriptionni yangilash
                old_end_date = subscription.end_date
                old_is_paid = subscription.is_paid
                
                subscription.end_date = new_end_date
                subscription.next_payment_date = new_end_date
                subscription.is_paid = True
                subscription.save()
                
                logger.info(f"✅ Subscription UPDATED: EndDate {old_end_date} → {subscription.end_date}, IsPaid {old_is_paid} → {subscription.is_paid}")
                
            except Subscription.DoesNotExist:
                # Yangi subscription yaratish
                new_end_date = now + relativedelta(months=subscription_months)
                
                subscription = Subscription.objects.create(
                    student=payment.student,
                    start_date=now,
                    end_date=new_end_date,
                    next_payment_date=new_end_date,
                    is_paid=True
                )
                
                logger.info(f"✅ NEW Subscription CREATED: ID={subscription.id}, EndDate={subscription.end_date}, IsPaid={subscription.is_paid}")

        except Exception as e:
            logger.error(f"💥 Subscription processing error: {str(e)}", exc_info=True)
            raise  # Subscription xatosi muhim, shuning uchun raise qilamiz









# class InitiatePaymentAPIView(APIView):
#     permission_classes = [IsAuthenticated]

#     def post(self, request):
#         # Bazadan oylik to'lov narxini olish
#         monthly_payment = MonthlyPayment.objects.first()
#         base_amount = monthly_payment.price if monthly_payment else 1000

#         # request.data dan amount olish, agar yuborilmagan bo'lsa bazadagi qiymat
#         amount = request.data.get('amount', base_amount)

#         coupon_code = request.data.get('coupon', None)

#         if not amount:
#             return Response({"error": "amount kerak"}, status=status.HTTP_400_BAD_REQUEST)

#         try:
#             student = Student.objects.get(user=request.user)
#         except Student.DoesNotExist:
#             return Response({"error": "Talaba topilmadi"}, status=status.HTTP_404_NOT_FOUND)

#         discount_percent = 0
#         coupon_text = "IQMATH.UZ oylik to'lov"

#         # Kupon kodni tekshirish
#         if coupon_code:
#             try:
#                 coupon = SystemCoupon.objects.get(code=coupon_code, is_active=True)
#                 if coupon.valid_until > timezone.now():
#                     discount_percent = coupon.discount_percent
#                     coupon_text = f"IQMATH {discount_percent}% chegirma asosida oylik to'lov"
#                 else:
#                     return Response({"error": "Kupon muddati tugagan"}, status=status.HTTP_400_BAD_REQUEST)
#             except SystemCoupon.DoesNotExist:
#                 return Response({"error": "Kupon topilmadi yoki faolligi yo'q"}, status=status.HTTP_400_BAD_REQUEST)

#         # Chegirmadan so'ng hisoblash
#         discounted_amount = float(amount)
#         if discount_percent > 0:
#             discounted_amount = discounted_amount * (1 - discount_percent / 100)

#         # Token olish va to'lov yaratish jarayoni...

#         try:
#             token = get_multicard_token()
#         except Exception as e:
#             return Response({"error": "Token olishda xatolik", "details": str(e)}, status=500)

#         transaction_id = str(uuid.uuid4())
#         headers = {
#             "Authorization": f"Bearer {token}"
#         }

#         amount_in_tiyin = int(discounted_amount * 100)

#         data = {
#             "store_id": 1915,
#             "amount": amount_in_tiyin,
#             "invoice_id": transaction_id,
#             "return_url": "https://iqmath.uz/",
#             "callback_url": "https://backend.iqmath.uz/api/v1/payments/payment-callback/",
#             "ofd": [
#                 {
#                     "vat": 0,
#                     "price": amount_in_tiyin,
#                     "qty": 1,
#                     "name": coupon_text,
#                     "package_code": "1508099",
#                     "mxik": "10202001002000000",
#                     "total": amount_in_tiyin
#                 }
#             ]
#         }

#         try:
#             response = requests.post(
#                 f"{URL_DEV}/payment/invoice",
#                 headers=headers,
#                 json=data
#             )
#         except requests.exceptions.RequestException as e:
#             return Response({"error": "Multicard bilan bog'lanishda xatolik", "details": str(e)}, status=500)

#         if response.status_code != 200:
#             return Response({"error": "To'lov yaratilishda xatolik", "details": response.text}, status=500)

#         Payment.objects.create(
#             student=student,
#             amount=discounted_amount,
#             transaction_id=transaction_id,
#             status="pending",
#             payment_gateway="multicard",
#         )

#         return Response(response.json(), status=200)



# class PaymentCallbackAPIView(APIView):
#     authentication_classes = []  # Multicard tashqi server bo'lganligi uchun
#     permission_classes = []

#     def generate_sign(self, store_id, invoice_id, amount, secret):
#         raw = f"{store_id}{invoice_id}{amount}{secret}"
#         return hashlib.md5(raw.encode()).hexdigest()

#     def post(self, request):
#         data = request.data

#         # Kelgan ma'lumotlarni olish
#         store_id = str(data.get("store_id"))
#         invoice_id = str(data.get("invoice_id"))
#         amount = str(data.get("amount"))
#         received_sign = data.get("sign")
#         payment_time = data.get("payment_time")
#         uuid = data.get("uuid")
#         invoice_uuid = data.get("invoice_uuid")
#         billing_id = data.get("billing_id")  # Null bo'lishi mumkin
#         sign = data.get("sign")

#         # Sizning secret keyingiz
#         SECRET_KEY = "***"
#         EXPECTED_SIGN = self.generate_sign(store_id, invoice_id, amount, SECRET_KEY)

#         # Imzo tekshirish
#         if received_sign != EXPECTED_SIGN:
#             return Response({"error": "Invalid sign"}, status=status.HTTP_400_BAD_REQUEST)
#         try:
#             payment = Payment.objects.get(transaction_id=invoice_id)
#         except Payment.DoesNotExist:
#             return Response({"error": "Payment not found"}, status=status.HTTP_404_NOT_FOUND)
#         payment.status = "success"
#         payment.payment_date = timezone.now()
#         payment.payment_time = payment_time
#         payment.uuid = uuid
#         payment.invoice_uuid = invoice_uuid
#         payment.billing_id = billing_id
#         payment.sign = sign
#         payment.receipt_url = f"{URL_DEV}/invoice/{uuid}"
#         payment.save()

#         # Obunani yaratish yoki olish
#         subscription, created = Subscription.objects.get_or_create(student=payment.student)

#         now = timezone.now()

#         if created:
#             # Agar yangi bo'lsa, hozirgi vaqtdan boshlab 1 oy qo'shiladi
#             subscription.start_date = now
#             subscription.end_date = now + relativedelta(months=1)
#         else:
#             # Agar mavjud bo'lsa, end_date tekshiriladi
#             if subscription.end_date > now:
#                 # Obuna muddati hali tugamagan bo'lsa, end_date ga 1 oy qo'shiladi
#                 subscription.end_date += relativedelta(months=1)
#             else:
#                 # Obuna muddati tugagan bo'lsa, hozirgi vaqtdan boshlab 1 oy belgilanadi
#                 subscription.end_date = now + relativedelta(months=1)

#         # next_payment_date yangi end_date ga 1 oy qo'shib belgilanadi
#         subscription.next_payment_date = subscription.end_date + relativedelta(months=1)
#         subscription.is_paid = True
#         subscription.save()

#         return Response({"status": "ok"}, status=status.HTTP_200_OK)







class SubscriptionTrialDaysAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        try:
            subscription = request.user.student_profile.subscription
        except (Student.DoesNotExist, Subscription.DoesNotExist):
            return Response(
                {"detail": "Obuna topilmadi."},
                status=status.HTTP_404_NOT_FOUND
            )

        # 🎁 Sinov kunlari
        trial_days_setting = SubscriptionSetting.objects.first()
        trial_days = trial_days_setting.free_trial_days if trial_days_setting else 0

        now = timezone.now()

        # ⏳ Qolgan kunlar
        if now < subscription.end_date:
            remaining_days = (subscription.end_date - now).days
        else:
            remaining_days = 0

        # 💳 To'lov holati
        is_paid = subscription.is_paid and remaining_days > 0

        # 💰 Eng arzon aktiv reja narxini olish (fallback)
        plan = SubscriptionPlan.objects.filter(is_active=True).order_by('price_per_month').first()
        payment_amount = float(plan.total_price()) if plan else 1000

        # 🔎 Oxirgi muvaffaqiyatli to'lovni topamiz
        last_payment = (
            Payment.objects
            .filter(student=request.user.student_profile, status="success")
            .order_by('-payment_date', '-created_at')
            .first()
        )

        current_plan_info = None
        tariff_info = None
        if last_payment:
            plan = _payment_plan(last_payment)
            if plan:
                name_uz = plan.name_uz or plan.name or ""
                tariff_info = {
                    "id": plan.id,
                    "name": plan.name or name_uz,
                    "name_uz": name_uz,
                    "name_ru": plan.name_ru or name_uz,
                    "months": plan.months,
                    # Start Pro — nomida "pro" bor tarif (ota-ona va chat bo'limlari faqat shunda)
                    "is_pro": "pro" in name_uz.lower(),
                }
            if plan:
                current_plan_info = {
                    "plan_name": plan.get_months_display(),
                    "discount_percent": plan.discount_percent,
                    "total_price": float(plan.total_price()),
                }
            else:
                current_plan_info = {
                    "plan_name": f"{last_payment.subscription_months} oylik (custom)",
                    "discount_percent": last_payment.discount_percent,
                    "total_price": float(last_payment.amount),
                }

        # Sinov muddatidagi tarif (Start / Start Pro) — admin sozlamasidan
        default_tariff = getattr(trial_days_setting, "default_tariff", None) or SubscriptionSetting.TARIFF_START_PRO
        trial_tariff = {
            "key": default_tariff,
            "name": dict(SubscriptionSetting.TARIFF_CHOICES).get(default_tariff, "Start Pro"),
            "is_pro": default_tariff == SubscriptionSetting.TARIFF_START_PRO,
        }

        # Start tarifida ochiq imkoniyatlar — mentor "Boshqaruv" sahifasidan; Start Pro'da hammasi ochiq
        is_pro = tariff_info["is_pro"] if tariff_info else trial_tariff["is_pro"]
        feature_setting = TariffFeatureSetting.get_solo()
        features = {
            "all_classes": is_pro or feature_setting.start_all_classes,
            "chat": is_pro or feature_setting.start_chat,
            "send_to_mentor": is_pro or feature_setting.start_send_to_mentor,
        }

        return Response(
            {
                "days_until_next_payment": remaining_days,
                "trial_days": trial_days,  # sinov muddati (kun) — mobil banner progressi uchun
                "trial_tariff": trial_tariff,
                "end_date": subscription.end_date.strftime("%d/%m/%Y"),
                "payment_amount": payment_amount,
                "is_paid": is_paid,
                "current_plan": current_plan_info,  # 🆕 tarif haqida ma'lumot
                # Joriy tarif (Start / Start Pro); to'lov qilinmagan (sinov) bo'lsa — null
                "tariff": tariff_info,
                # Amaldagi imkoniyatlar: all_classes, chat, send_to_mentor (true — ochiq)
                "features": features,
            },
            status=status.HTTP_200_OK
        )


def _payment_plan(payment):
    """To'lov qaysi tarif uchun bo'lgani. Yangi to'lovlarda `plan` yozilgan; eskilarida —
    muddat bo'yicha, bir muddatda bir nechta tarif (Start, Start Pro) bo'lsa — narxi
    to'lovning chegirmasiz summasiga eng yaqin tarif."""
    if payment.plan_id:
        return payment.plan
    plans = list(SubscriptionPlan.objects.filter(months=payment.subscription_months).order_by("price_per_month"))
    if len(plans) <= 1 or payment.original_amount is None:
        return plans[0] if plans else None
    paid = float(payment.original_amount)
    return min(plans, key=lambda p: abs(plan_base_price(p) - paid))



class MyPaymentsAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        student = request.user.student_profile    # Agar Student modelida OneToOneField bo'lsa
        expire_pending_payments(student=student)
        payments = (
            Payment.objects.filter(student=student, status="success")
            .select_related("coupon", "paid_by_parent", "student")
            .order_by("-payment_date", "-created_at")
        )
        serializer = PaymentSerializer(payments, many=True)
        return Response(serializer.data)
    
class CheckCouponAPIView(APIView):
    """
    Kupon kodini tekshiradi, 1 oylik chegirmani hisoblaydi
    va agar kupon allaqachon ishlatilgan bo'lsa — bloklaydi.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        code = request.data.get("code")
        subscription_id = request.data.get("subscription_id")

        if not code or not subscription_id:
            return Response(
                {"error": "Kupon kodi yoki subscription_id kiritilmadi"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # 🔍 Kuponni olish
        try:
            coupon = Coupon_Tutor_Student.objects.get(code=code)
        except Coupon_Tutor_Student.DoesNotExist:
            return Response(
                {"active": False, "message": "Kupon topilmadi"},
                status=status.HTTP_404_NOT_FOUND
            )

        # ⛔ Kupon yaroqliligini tekshirish
        if not coupon.is_active or not coupon.is_valid():
            return Response(
                {"active": False, "message": "Kupon muddati tugagan yoki faol emas"},
                status=status.HTTP_200_OK
            )

        # 👤 Joriy student (yoki ota-ona uchun — farzandi)
        student = resolve_paying_student(request)
        if not student:
            return Response({"error": "Foydalanuvchi student emas"}, status=403)

        # ⛔ Student o'z kuponini ishlata olmasin
        if coupon.created_by_student and coupon.created_by_student.id == student.id:
            return Response(
                {"active": False, "message": "Siz o'zingiz yaratgan kuponni ishlata olmaysiz"},
                status=status.HTTP_403_FORBIDDEN
            )

        # ⛔ Kupon allaqachon shu student tomonidan ishlatilganmi?
        used_in_tutor_tx = TutorCouponTransaction.objects.filter(
            student=student,
            coupon=coupon
        ).exists()
        used_in_teacher_tx = TeacherCouponTransaction.objects.filter(
            student=student,
            coupon=coupon
        ).exists()
        used_in_student_tx = StudentCouponTransaction.objects.filter(
            student=student,
            coupon=coupon
        ).exists()

        if used_in_tutor_tx or used_in_student_tx or used_in_teacher_tx:
            return Response(
                {"active": False, "message": "Ushbu kuponni siz allaqachon ishlatgansiz"},
                status=status.HTTP_403_FORBIDDEN
            )

        # 🎯 Kuponni kim yaratganini aniqlash
        student_id = coupon.created_by_student.id if coupon.created_by_student else None
        tutor_id = coupon.created_by_tutor.id if coupon.created_by_tutor else None

        # 📦 Tarifni olish
        try:
            plan = SubscriptionPlan.objects.get(id=subscription_id, is_active=True)
        except SubscriptionPlan.DoesNotExist:
            return Response({"error": "Tarif topilmadi"}, status=status.HTTP_400_BAD_REQUEST)

        # 💰 Narxlarni hisoblash — initiate-payment bilan bir xil formula
        original_price = plan_base_price(plan)
        discount_amount = coupon_discount_amount(coupon.discount_percent)
        sale_price = max(original_price - discount_amount, 0)
        saved_amount = float(plan.price_per_month) - sale_price

        # 🏷️ Kupon turi
        if coupon.created_by_student:
            coupon_type = "student"
        elif coupon.created_by_tutor:
            coupon_type = "tutor"
        else:
            coupon_type = "system"

        return Response({
            "active": True,
            "code": coupon.code,
            "discount_percent": coupon.discount_percent,
            "price": plan.price_per_month,
            "original_price": original_price,
            "sale_price": sale_price,
            "discount_amount": discount_amount,
            "saved_amount": saved_amount,
            "coupon_type": coupon_type
        }, status=status.HTTP_200_OK)

class SubscriptionPlanListAPIView(APIView):

    def get(self, request):
        plans = SubscriptionPlan.objects.filter(
            is_active=True
        ).order_by("months")

        serializer = SubscriptionPlanSerializer(
            plans,
            many=True,
            context={"request": request}   # 🔥 muhim
        )

        return Response(serializer.data, status=status.HTTP_200_OK)


class PaymentTeacherListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        expire_pending_payments()
        user = request.user

        # faqat teacher kirsin
        if not hasattr(user, 'teacher_profile'):
            return Response(
                {"detail": "Sizda bu sahifaga kirish huquqi yo'q (faqat o'qituvchilar uchun)."},
                status=status.HTTP_403_FORBIDDEN
            )

        # faqat muvaffaqiyatli to'lovlar (urinish / to'lanmaganlar ko'rsatilmaydi)
        payments = (
            Payment.objects.filter(status="success")
            .select_related("student__user", "coupon")
            .order_by("-payment_date", "-created_at")
        )

        # filtrlash parametrlari (ixtiyoriy)
        coupon_type = request.GET.get("coupon_type")

        if coupon_type:
            payments = payments.filter(coupon_type=coupon_type)

        serializer = PaymentTeacherSerializer(payments, many=True)

        # Jadval ko'rinishida JSON qaytarish
        table_data = {
            "columns": [
                "ID",
                "Student",
                "Phone",
                "Amount",
                "Original Amount",
                "Discount (%)",
                "Coupon",
                "Coupon Type",
                "Status",
                "Payment Gateway",
                "Student Cashback",
                "Teacher Cashback",
                "Payment Date",
                "Created At"
            ],
            "rows": serializer.data
        }

        return Response(table_data, status=status.HTTP_200_OK)


class PaymentSuperAdminAPIView(APIView):
    class IsSuperAdmin(BasePermission):
        def has_permission(self, request, view):
            return (
                request.user.is_authenticated
                and getattr(request.user, "role", None) == "superadmin"
            )

    permission_classes = [IsSuperAdmin]

    def get(self, request, pk=None):
        if pk is not None:
            try:
                payment = Payment.objects.select_related("student__user", "coupon").get(pk=pk)
            except Payment.DoesNotExist:
                return Response(
                    {"detail": "Payment topilmadi."},
                    status=status.HTTP_404_NOT_FOUND
                )
            serializer = PaymentSuperAdminSerializer(payment)
            return Response(serializer.data, status=status.HTTP_200_OK)

        # Faqat muvaffaqiyatli to'lovlar — urinish / to'lanmaganlar ko'rsatilmaydi
        payments = (
            Payment.objects.filter(status="success")
            .select_related("student__user", "coupon")
            .order_by("-payment_date", "-created_at")
        )

        # Filterlar
        subscription_months = request.GET.get("subscription_months")
        student_name = request.GET.get("student_name")
        date_from = request.GET.get("date_from")
        date_to = request.GET.get("date_to")

        if subscription_months:
            payments = payments.filter(subscription_months=subscription_months)
        if student_name:
            payments = payments.filter(student__full_name__icontains=student_name)
        if date_from:
            payments = payments.filter(created_at__date__gte=date_from)
        if date_to:
            payments = payments.filter(created_at__date__lte=date_to)

        serializer = PaymentSuperAdminSerializer(payments, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        try:
            payment = Payment.objects.get(pk=pk)
        except Payment.DoesNotExist:
            return Response(
                {"detail": "Payment topilmadi."},
                status=status.HTTP_404_NOT_FOUND
            )

        payment.delete()
        return Response(
            {"detail": "Payment muvaffaqiyatli o'chirildi."},
            status=status.HTTP_200_OK
        )
