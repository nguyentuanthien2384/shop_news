from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Sum
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from shop.cart import cart_lines, public_coupons
from shop.decorators import customer_required
from shop.forms import (
    CustomerLoginForm,
    CustomerPasswordResetForm,
    CustomerProfileForm,
    CustomerRegistrationForm,
    RegistrationEmailForm,
    is_customer,
)
from shop.helpers import numeric
from shop.models import CustomerProfile, PendingRegistration, SiteSettings, StockAlert, Subscriber
from shop.rate_limit import RATE_LIMIT_MESSAGE, email_rate_limited
from shop.send_mail import MAIL_UNAVAILABLE, console_email, send_account_email

REGISTRATION_SESSION = "registration_token"


@never_cache
@customer_required
@require_GET
def offers(request):
    coupons = public_coupons(cart_lines(request), request.session.get("coupon_code", ""), request.user.pk, show_all=True)
    return render(request, "shop/pages/account/offers.html", {"title_page": "Ưu đãi của tôi", "coupons": coupons})


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def subscriptions(request):
    email = request.user.email.strip().lower()
    # Đăng ký tài khoản đã xác minh email. Không dùng địa chỉ khách nhập khi mua hàng.
    if not email or get_user_model().objects.filter(email__iexact=email).exclude(pk=request.user.pk).exists():
        return render(request, "shop/pages/account/subscriptions.html", {"title_page": "Quản lý nhận tin"})

    # Cho phép dừng cả đăng ký đang tạm ẩn, không công khai thông tin cây.
    alerts = StockAlert.objects.filter(email=email, notified=False)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "subscribe":
            Subscriber.objects.update_or_create(email=email, defaults={"is_active": True})
            messages.success(request, "Bạn đã đăng ký nhận bản tin.")
        elif action == "unsubscribe":
            Subscriber.objects.filter(email=email).update(is_active=False)
            messages.success(request, "Đã dừng nhận bản tin.")
        elif action == "stop_alert":
            pk = numeric(request.POST.get("alert", ""), 18)
            if pk and alerts.filter(pk=pk).delete()[0]:
                messages.success(request, "Đã dừng báo có hàng.")
            else:
                messages.info(request, "Đăng ký này không còn trong danh sách chờ.")
        return redirect("shop:subscriptions")
    return render(request, "shop/pages/account/subscriptions.html", {
        "title_page": "Quản lý nhận tin", "email": email, "alerts": alerts.select_related("product__category"),
        "subscribed": Subscriber.objects.filter(email=email, is_active=True).exists(),
    })


@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def profile(request):
    profile = CustomerProfile.objects.filter(user=request.user).first()
    form = CustomerProfileForm(
        request.POST if request.method == "POST" else None,
        instance=profile or CustomerProfile(user=request.user),
    )
    if form.is_valid():
        form.save()
        messages.success(request, "Đã cập nhật hồ sơ cá nhân.")
        return redirect("shop:profile")

    purchases = request.user.orders.filter(is_test=False, status="finish").aggregate(
        count=Count("pk"), last_delivery=Max("completed_at"), total_spent=Sum(F("total") - F("refunded"), default=0),
    )
    return render(
        request,
        "shop/pages/account/profile.html",
        {"title_page": "Hồ sơ cá nhân", "form": form, "submit_label": "Lưu thay đổi", "purchases": purchases},
    )


@sensitive_post_parameters("old_password", "new_password1", "new_password2")
@never_cache
@customer_required
@require_http_methods(["GET", "POST"])
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Đã đổi mật khẩu thành công.")
        return redirect("shop:profile")

    return render(
        request,
        "shop/pages/account/password_change.html",
        {"title_page": "Đổi mật khẩu", "form": form, "submit_label": "Cập nhật mật khẩu"},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("shop:index")

    form = RegistrationEmailForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        email = form.cleaned_data["email"]
        if not settings.DEBUG and console_email():
            form.add_error(None, MAIL_UNAVAILABLE)
        elif email_rate_limited(request, "registration", email, limit=12):
            form.add_error(None, RATE_LIMIT_MESSAGE)
        elif get_user_model().objects.filter(email__iexact=email).exists():
            return redirect("shop:registration_sent")
        else:
            token = PendingRegistration.issue(email)
            path = reverse("shop:verify_registration", kwargs={"token": token})
            if send_account_email("verify", "Xác minh email đăng ký", email, {
                "link": request.build_absolute_uri(path),
                "hours": settings.REGISTRATION_TIMEOUT // 3600,
            }):
                return redirect("shop:registration_sent")
            form.add_error(None, "Chưa gửi được thư xác minh. Vui lòng thử lại sau một phút.")

    return render(
        request,
        "shop/pages/account/register.html",
        {"title_page": "Đăng ký", "form": form, "submit_label": "Gửi liên kết xác minh"},
    )


@never_cache
@require_GET
def registration_sent(request):
    return render(request, "shop/pages/account/registration_sent.html", {
        "title_page": "Kiểm tra email",
        "hours": settings.REGISTRATION_TIMEOUT // 3600,
        "console_email": settings.DEBUG and console_email(),
    })


@never_cache
@require_GET
def verify_registration(request, token):
    if request.user.is_authenticated:
        return redirect("shop:index")
    # Đưa mã ra khỏi thanh địa chỉ trước khi hiển thị biểu mẫu đặt mật khẩu.
    if PendingRegistration.from_token(token):
        request.session[REGISTRATION_SESSION] = token
        return redirect("shop:finish_registration")
    messages.error(request, "Liên kết không hợp lệ, đã hết hạn hoặc đã được dùng. Hãy yêu cầu liên kết mới.")
    return redirect("shop:register")


def _create_verified_customer(pending, user):
    # Băm mật khẩu trước khi vào giao dịch. Lệnh ghi đầu tiên chỉ thành công
    # cho một yêu cầu, kể cả khi mở cùng liên kết trên nhiều thiết bị.
    with transaction.atomic():
        deleted, _ = PendingRegistration.objects.filter(pk=pending.pk, email=user.email).delete()
        if not deleted or get_user_model().objects.filter(email__iexact=user.email).exists():
            return False
        user.save()
    return True


@sensitive_post_parameters("password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def finish_registration(request):
    if request.user.is_authenticated:
        return redirect("shop:index")

    pending = PendingRegistration.from_token(request.session.get(REGISTRATION_SESSION, ""))
    submitting = request.method == "POST"
    if not pending or get_user_model().objects.filter(email__iexact=pending.email).exists():
        request.session.pop(REGISTRATION_SESSION, None)
        messages.error(request, "Liên kết đã hết hạn hoặc đã được dùng. Hãy đăng nhập hoặc yêu cầu liên kết mới.")
        return redirect("shop:register")
    if submitting and request.POST.get("registration_id") != str(pending.pk):
        messages.error(request, "Email xác minh đã thay đổi. Hãy mở lại liên kết trong thư của bạn.")
        return redirect("shop:register")

    form = CustomerRegistrationForm(request.POST if submitting else None, verified_email=pending.email)
    if form.is_valid():
        user = form.save(commit=False)
        try:
            created = _create_verified_customer(pending, user)
        except IntegrityError:
            if not get_user_model().objects.filter(username__iexact=user.username).exists():
                raise
            form.add_error("username", "Tên đăng nhập này đã được sử dụng.")
        else:
            request.session.pop(REGISTRATION_SESSION, None)
            if created:
                messages.success(request, "Đăng ký thành công. Bạn có thể đăng nhập ngay.")
            else:
                messages.error(request, "Liên kết đã được sử dụng. Hãy đăng nhập bằng tài khoản đã tạo.")
            return redirect("shop:login")

    return render(request, "shop/pages/account/finish_registration.html", {
        "title_page": "Hoàn tất đăng ký",
        "form": form,
        "email": pending.email,
        "registration_id": pending.pk,
        "submit_label": "Tạo tài khoản",
    })


class CustomerLoginView(LoginView):
    template_name = "shop/pages/account/login.html"
    authentication_form = CustomerLoginForm
    redirect_authenticated_user = True
    next_page = "shop:index"
    extra_context = {"title_page": "Đăng nhập"}


class CustomerLogoutView(LogoutView):
    next_page = "shop:index"


@method_decorator(never_cache, name="dispatch")
class CustomerPasswordResetView(PasswordResetView):
    form_class = CustomerPasswordResetForm
    template_name = "shop/pages/account/password_reset.html"
    email_template_name = "shop/pages/account/reset_email.txt"
    html_email_template_name = "shop/emails/reset.html"
    subject_template_name = "shop/pages/account/reset_subject.txt"
    success_url = reverse_lazy("shop:password_reset_done")
    extra_context = {"title_page": "Quên mật khẩu", "submit_label": "Gửi liên kết"}

    def form_valid(self, form):
        if not settings.DEBUG and console_email():
            form.add_error(None, MAIL_UNAVAILABLE)
            return self.form_invalid(form)
        if email_rate_limited(self.request, "customer_password_reset", form.cleaned_data["email"]):
            form.add_error(None, RATE_LIMIT_MESSAGE)
            return self.form_invalid(form)
        self.extra_email_context = {
            "store": SiteSettings.for_request(self.request),
            "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
        }
        return super().form_valid(form)


@method_decorator(never_cache, name="dispatch")
class CustomerPasswordResetDoneView(PasswordResetDoneView):
    template_name = "shop/pages/account/password_reset_done.html"
    extra_context = {"title_page": "Kiểm tra email"}

    def get_context_data(self, **kwargs):
        return super().get_context_data(console_email=settings.DEBUG and console_email(), **kwargs)


class CustomerPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "shop/pages/account/password_reset_confirm.html"
    success_url = reverse_lazy("shop:password_reset_complete")
    extra_context = {"title_page": "Đặt lại mật khẩu", "submit_label": "Lưu mật khẩu mới"}

    def get_user(self, uidb64):
        # Tài khoản có thể bị khóa hoặc được cấp quyền quản trị sau khi gửi thư.
        user = super().get_user(uidb64)
        return user if user and is_customer(user) else None


class CustomerPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "shop/pages/account/password_reset_complete.html"
    extra_context = {"title_page": "Đã đổi mật khẩu"}
