"""Gửi từng thư đến đúng người đăng ký, giữ các lượt lỗi để thử lại."""

from django.core import signing
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from news.models import Article

from .define import NOTIFY_EMAIL_SUBJECT_RESTOCK
from .models import NewsletterDelivery, OrderItem, SiteSettings, StockAlert, Subscriber
from .send_mail import console_email, mail_content_stock_alert, send_mail


def notify_restock(alert, link, deliver=send_mail):
    if console_email():
        return False
    # Khi danh sách đã tải, khách vẫn có thể dừng nhận hoặc cửa hàng có thể đổi tồn kho.
    with transaction.atomic():
        alert = StockAlert.objects.select_for_update().select_related("product__category").filter(
            pk=alert.pk, email=alert.email, product_id=alert.product_id, notified=False,
        ).first()
        if not alert or not alert.ready:
            return None  # Đã hủy hoặc không còn đủ điều kiện, không phải lỗi gửi thư.
        ok = deliver(NOTIFY_EMAIL_SUBJECT_RESTOCK, mail_content_stock_alert(alert.product, link),
                     alert.email, include_bcc=False)
        StockAlert.objects.filter(pk=alert.pk).update(
            notified=ok, last_attempt=timezone.now(), last_error="" if ok else "Không gửi được email",
        )
        return ok


@transaction.atomic
def remind_care(line, base_url):
    if console_email():
        return False
    # Đọc lại sau khi khóa để không gửi trùng hoặc gửi sau khi khách đã bấm dừng.
    line = OrderItem.pending_care().select_related("product", "order").select_for_update().filter(
        pk=line.pk, care_due__lte=timezone.localdate(),
    ).first()
    if not line:
        return None
    guide = Article.published().filter(products=line.product).first()
    link = base_url + (guide or line.product).get_absolute_url()
    body = render_to_string("shop/emails/care.html", {
        "store": SiteSettings.cached(), "line": line, "guide": guide, "link": link,
    })
    ok = send_mail("Nhắc chăm cây", body, line.order.email, include_bcc=False)
    attempted = timezone.now()
    OrderItem.objects.filter(pk=line.pk).update(care_attempted=attempted, care_sent=attempted if ok else None)
    return ok


@transaction.atomic
def deliver_newsletter(newsletter, subscriber, base_url):
    if console_email():
        return False
    # Khách có thể vừa dừng nhận tin sau khi lấy danh sách người nhận.
    if not Subscriber.audience(newsletter.scheduled).select_for_update().filter(pk=subscriber.pk, email=subscriber.email).exists():
        return True
    log, _ = NewsletterDelivery.objects.select_for_update().get_or_create(
        newsletter=newsletter, subscriber=subscriber,
    )
    if log.sent:
        return True
    token = signing.dumps([subscriber.pk, subscriber.email], salt="shop.unsubscribe")
    link = base_url + reverse("shop:unsubscribe", args=[token])
    body = render_to_string("shop/emails/newsletter.html", {
        "store": SiteSettings.cached(), "newsletter": newsletter, "link": link,
    })
    log.sent = send_mail(newsletter.title, body, subscriber.email, include_bcc=False)
    log.save()
    return log.sent
