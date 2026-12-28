from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from shop.decorators import customer_required
from shop.forms import (
    CustomerLoginForm,
    CustomerPasswordResetForm,
    CustomerProfileForm,
    CustomerRegistrationForm,
    is_customer,
)
from shop.models import CustomerProfile, SiteSettings
from shop.rate_limit import RATE_LIMIT_MESSAGE, email_rate_limited
from shop.send_mail import MAIL_UNAVAILABLE, console_email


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

    return render(
        request,
        "shop/pages/account/profile.html",
        {"title_page": "Hồ sơ cá nhân", "form": form, "submit_label": "Lưu thay đổi"},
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


@sensitive_post_parameters("password1", "password2")
@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("shop:index")

    form = CustomerRegistrationForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        form.save()
        messages.success(request, "Đăng ký thành công. Bạn có thể đăng nhập ngay.")
        return redirect("shop:login")

    return render(
        request,
        "shop/pages/account/register.html",
        {"title_page": "Đăng ký", "form": form},
    )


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
