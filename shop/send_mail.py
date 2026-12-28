import logging
from functools import partial
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import EmailMessage, EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import SiteSettings

logger = logging.getLogger(__name__)
CONSOLE_BACKEND = "django.core.mail.backends.console.EmailBackend"
MAIL_UNAVAILABLE = "Chưa cấu hình gửi email. Vui lòng liên hệ người quản lý máy chủ."


def console_email():
    return settings.EMAIL_BACKEND == CONSOLE_BACKEND


def _deliver(message):
    try:
        return bool(message.send())
    except (SMTPException, OSError, ValueError):
        logger.warning("Không gửi được email. Kiểm tra cấu hình email.")
        return False


def send_account_email(template, subject, email, details):
    # Thư xác minh và bảo mật chỉ được gửi đến chủ tài khoản.
    store = SiteSettings.cached()
    context = {"store": store, **details}
    body = render_to_string(f"shop/emails/{template}.txt", context)
    message = EmailMultiAlternatives(f"{store.name} · {subject}", body, to=[email])
    message.attach_alternative(render_to_string(f"shop/emails/{template}.html", context), "text/html")
    return _deliver(message)


def notify_password_changed(sender, instance, created, raw, update_fields, using, **kwargs):
    # Django 5.2 đánh dấu set_password() đến cuối save(), trừ khi tự nâng cấp mã băm.
    if created or raw or not instance.email or instance._password is None:
        return
    if update_fields is not None and "password" not in update_fields:
        return
    details = {
        "username": instance.get_username(),
        "changed_at": timezone.localtime(),
        "admin_account": instance.is_staff,
    }
    transaction.on_commit(
        partial(send_account_email, "password_changed", "Mật khẩu đã được thay đổi", instance.email, details),
        using=using, robust=True,
    )


def mail_content_order(order, lines, link_order_check):
    return render_to_string("shop/emails/order.html", {
        "store": SiteSettings.cached(), "order": order, "lines": lines, "link": link_order_check,
    })


def mail_content_order_status(order, link_order_check):
    return render_to_string("shop/emails/order_status.html", {
        "store": SiteSettings.cached(), "order": order, "link": link_order_check,
    })


def mail_content_contact(contact):
    return render_to_string("shop/emails/contact.html", {"store": SiteSettings.cached(), "contact": contact})


def mail_content_stock_alert(product, link_product):
    return render_to_string("shop/emails/restock.html", {
        "store": SiteSettings.cached(), "product": product, "link": link_product,
    })


def send_mail(subject, content, email, *, include_bcc=True):
    store = SiteSettings.cached()
    bcc = [settings.ADMIN_EMAIL_RECEIVE] if include_bcc and settings.ADMIN_EMAIL_RECEIVE else []
    message = EmailMessage(f"{store.name} - {subject}", content, to=[email], bcc=bcc)
    message.content_subtype = "html"
    return _deliver(message)
