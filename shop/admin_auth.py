"""Khôi phục mật khẩu quản trị độc lập với tài khoản khách hàng."""

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from .admin_forms import AdminPasswordResetForm
from .models import SiteSettings
from .rate_limit import RATE_LIMIT_MESSAGE, is_rate_limited
from .send_mail import MAIL_UNAVAILABLE, console_email


class AdminResetTokenGenerator(PasswordResetTokenGenerator):
    # Liên kết của khách hàng không được dùng ở Admin sau khi tài khoản được cấp quyền.
    key_salt = "shop.admin_auth.AdminResetTokenGenerator"


admin_reset_token = AdminResetTokenGenerator()


@method_decorator(never_cache, name="dispatch")
class AdminPasswordResetView(PasswordResetView):
    form_class = AdminPasswordResetForm
    template_name = "admin/password_reset.html"
    email_template_name = "admin/reset_email.txt"
    html_email_template_name = "admin/reset_email.html"
    subject_template_name = "admin/reset_subject.txt"
    token_generator = admin_reset_token
    success_url = reverse_lazy("admin_password_reset_done")

    def form_valid(self, form):
        if not settings.DEBUG and console_email():
            form.add_error(None, MAIL_UNAVAILABLE)
            return self.form_invalid(form)
        if is_rate_limited(self.request, "admin_password_reset", limit=5, window=600):
            form.add_error(None, RATE_LIMIT_MESSAGE)
            return self.form_invalid(form)
        self.extra_email_context = {
            "store": SiteSettings.for_request(self.request),
            "timeout_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
        }
        return super().form_valid(form)


@method_decorator(never_cache, name="dispatch")
class AdminPasswordResetDoneView(PasswordResetDoneView):
    template_name = "admin/password_reset_done.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            console_email=settings.DEBUG and console_email(), **kwargs
        )


class AdminPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "admin/password_reset_confirm.html"
    token_generator = admin_reset_token
    success_url = reverse_lazy("admin_password_reset_complete")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        if user and user.is_active and user.is_staff and user.has_usable_password():
            return user
        return None


@method_decorator(never_cache, name="dispatch")
class AdminPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "admin/password_reset_complete.html"
