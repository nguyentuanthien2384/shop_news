import logging
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string

from .models import SiteSettings

logger = logging.getLogger(__name__)


def _deliver(message):
    try:
        return bool(message.send())
    except (SMTPException, OSError, ValueError):
        logger.warning("Không gửi được email. Kiểm tra cấu hình email.")
        return False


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
