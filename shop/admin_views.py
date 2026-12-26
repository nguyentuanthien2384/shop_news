import sys
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import django
from django.conf import settings
from django.contrib import admin, messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError
from django.core.validators import validate_email
from django.db import connection
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from mysite.images import versions_ready
from mysite.public_cache import CATEGORIES, RECENT, STORE, TOPICS
from news.models import Article

from .admin_filters import REVIEW_ATTEMPT_Q, SANDBOX_ORDER_Q
from .helpers import format_currency_vietnam
from .management.backups import backup_database
from .models import Order, OrderItem, PaymentAttempt, Product, SiteSettings
from .payments.config import local_sandbox, payment_profile
from .send_mail import send_mail

REPORT_RANGES = (
    ("7", "7 ngày qua"),
    ("30", "30 ngày qua"),
    ("month", "Tháng này"),
    ("90", "90 ngày qua"),
)


def _require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied


def _backup_dir():
    if connection.vendor == "sqlite":
        name = connection.settings_dict["NAME"]
        if connection.creation.is_in_memory_db(name):
            return None
        return Path(name).parent / "backups"
    if connection.vendor == "mysql":
        return settings.DATA_DIR / "backups"
    return None


def store_reports_view(request):
    _require_superuser(request)
    range_key = request.GET.get("range", "30")
    valid_ranges = {key for key, _ in REPORT_RANGES}
    if range_key not in valid_ranges:
        range_key = "30"
    env = request.GET.get("env", "live")
    if env not in ("live", "all"):
        env = "live"

    today = timezone.localdate()
    if range_key == "7":
        start_date = today - timedelta(days=6)
    elif range_key == "90":
        start_date = today - timedelta(days=89)
    elif range_key == "month":
        start_date = today.replace(day=1)
    else:
        start_date = today - timedelta(days=29)

    base_orders = Order.objects.exclude(SANDBOX_ORDER_Q) if env == "live" else Order.objects.all()
    finished = base_orders.filter(status="finish", completed_at__date__range=(start_date, today))
    placed = base_orders.filter(created__date__range=(start_date, today))

    total_field = Order._meta.get_field("total")
    goods_expr = F("total") - Coalesce("shipping_fee", 0, output_field=total_field)
    fin_stats = finished.aggregate(
        count=Count("pk"),
        goods=Sum(goods_expr),
        gross=Sum("total"),
        shipping=Sum(Coalesce("shipping_fee", 0, output_field=total_field)),
        discount=Sum("discount"),
    )
    placed_stats = placed.aggregate(
        count=Count("pk"),
        cancelled=Count("pk", filter=Q(status="cancel")),
        returned=Count("pk", filter=Q(status="returned")),
    )
    finished_count = fin_stats["count"] or 0
    goods_revenue = fin_stats["goods"] or 0
    gross_revenue = fin_stats["gross"] or 0
    total_shipping = fin_stats["shipping"] or 0
    total_discount = fin_stats["discount"] or 0
    avg_order = round(goods_revenue / finished_count) if finished_count else 0

    placed_count = placed_stats["count"] or 0
    cancelled_count = placed_stats["cancelled"] or 0
    returned_count = placed_stats["returned"] or 0
    loss_rate = round((cancelled_count + returned_count) * 100 / placed_count, 1) if placed_count else 0

    daily_rows = list(
        finished.annotate(day=TruncDate("completed_at", tzinfo=timezone.get_current_timezone()))
        .values("day")
        .annotate(orders=Count("pk"), goods=Sum(goods_expr))
        .order_by("-day")[:31]
    )
    max_goods = max((row["goods"] or 0 for row in daily_rows), default=0)
    for row in daily_rows:
        amount = row["goods"] or 0
        row["goods"] = amount
        row["pct"] = round(amount * 100 / max_goods) if max_goods else 0

    top_products = list(
        OrderItem.objects.filter(order__in=finished)
        .values("product_id", "product__name")
        .annotate(units=Sum("quantity"), revenue=Sum("total"))
        .order_by("-units", "-revenue")[:10]
    )
    top_favorites = list(
        Product.objects.annotate(fav_count=Count("favorite"))
        .filter(fav_count__gt=0)
        .order_by("-fav_count", "pk")
        .values("pk", "name", "stock", "fav_count")[:10]
    )

    method_labels = dict(Order.PAYMENT_METHODS)
    payment_rows = list(
        finished.values("payment_method")
        .annotate(orders=Count("pk"), goods=Sum(goods_expr))
        .order_by("-orders", "-goods")
    )
    for row in payment_rows:
        amount = row["goods"] or 0
        row["label"] = method_labels.get(row["payment_method"], "Chưa ghi nhận")
        row["goods"] = amount
        row["pct"] = round(amount * 100 / goods_revenue, 1) if goods_revenue else 0

    coupon_rows = list(
        placed.exclude(coupon_code="")
        .exclude(status__in=("cancel", "returned"))
        .values("coupon_code")
        .annotate(uses=Count("pk"), discounted=Sum("discount"), revenue=Sum("total"))
        .order_by("-uses", "-discounted")[:10]
    )

    return render(request, "admin/shop/reports.html", {
        **admin.site.each_context(request),
        "title": "Báo cáo kinh doanh",
        "ranges": REPORT_RANGES,
        "range_key": range_key,
        "env": env,
        "start_date": start_date,
        "today": today,
        "finished_count": finished_count,
        "goods_revenue": format_currency_vietnam(goods_revenue),
        "gross_revenue": format_currency_vietnam(gross_revenue),
        "total_shipping": format_currency_vietnam(total_shipping),
        "total_discount": format_currency_vietnam(total_discount),
        "avg_order": format_currency_vietnam(avg_order),
        "placed_count": placed_count,
        "cancelled_count": cancelled_count,
        "returned_count": returned_count,
        "loss_rate": loss_rate,
        "daily_rows": daily_rows,
        "top_products": top_products,
        "top_favorites": top_favorites,
        "payment_rows": payment_rows,
        "coupon_rows": coupon_rows,
    })


def store_system_view(request):
    _require_superuser(request)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "clear_cache":
            cache.delete_many((STORE, CATEGORIES, TOPICS, RECENT))
            messages.success(request, "Đã xóa cache công khai.")
        elif action == "test_email":
            target = request.POST.get("email", "").strip()
            try:
                validate_email(target)
            except ValidationError:
                messages.error(request, "Địa chỉ email nhận thử không hợp lệ.")
            else:
                ok = send_mail(
                    "Kiểm tra cấu hình email",
                    "<p>Thư kiểm tra cấu hình email từ trang quản trị.</p>",
                    target,
                )
                if ok:
                    messages.success(request, f"Đã gửi email kiểm tra tới {target}.")
                else:
                    messages.warning(request, "Chưa gửi được email kiểm tra. Hãy kiểm tra cấu hình SMTP.")
        elif action == "backup_db":
            try:
                path = backup_database("default", "manual", StringIO(), verbosity=0)
            except CommandError as error:
                messages.error(request, str(error))
            else:
                if path:
                    messages.success(request, f"Đã tạo bản sao lưu: {path.name}")
                else:
                    messages.info(request, "Cơ sở dữ liệu hiện tại (bộ nhớ tạm) không cần tạo tệp sao lưu.")
        else:
            messages.warning(request, "Thao tác không hợp lệ.")
        return redirect(reverse("admin_store_system"))

    payment_mode = "sandbox (localhost)" if local_sandbox() else (settings.PAYMENT_MODE or "Chưa cấu hình")
    channels = []
    for method, label in Order.PAYMENT_METHODS:
        if method == Order.COD:
            channels.append({"label": label, "active": True, "profile": "Luôn bật"})
        else:
            profile = payment_profile(method)
            channels.append({"label": label, "active": bool(profile), "profile": profile or "Chưa cấu hình"})

    attempt_stats = PaymentAttempt.objects.aggregate(
        pending=Count("pk", filter=Q(status=PaymentAttempt.Status.PENDING)),
        review=Count("pk", filter=REVIEW_ATTEMPT_Q),
    )

    store = SiteSettings.current()
    default_email = request.user.email or settings.ADMIN_EMAIL_RECEIVE or store.email

    backup_dir = _backup_dir()
    backup_count = 0
    latest_backup = None
    if backup_dir and backup_dir.is_dir():
        files = sorted(
            (p for p in backup_dir.iterdir() if p.is_file() and p.suffix in (".sqlite3", ".sql")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        backup_count = len(files)
        if files:
            newest = files[0]
            stat = newest.stat()
            modified = timezone.localtime(datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc))
            latest_backup = {
                "name": newest.name,
                "size_kb": round(stat.st_size / 1024, 1),
                "modified": modified,
            }

    illustration_count = Product.objects.filter(image__contains="-illustration-original.").count()
    missing_product_webp = sum(
        1 for product in Product.objects.exclude(image="").only("pk", "image")
        if not versions_ready(product.image)
    )
    missing_article_webp = sum(
        1 for article in Article.objects.exclude(image="").only("pk", "image")
        if not versions_ready(article.image)
    )

    cache_keys = [
        {"key": STORE, "label": "Thông tin cửa hàng", "warm": cache.get(STORE) is not None},
        {"key": CATEGORIES, "label": "Menu danh mục sản phẩm", "warm": cache.get(CATEGORIES) is not None},
        {"key": TOPICS, "label": "Menu chuyên mục cẩm nang", "warm": cache.get(TOPICS) is not None},
        {"key": RECENT, "label": "Bài viết gần đây", "warm": cache.get(RECENT) is not None},
    ]

    return render(request, "admin/shop/system.html", {
        **admin.site.each_context(request),
        "title": "Trạng thái hệ thống",
        "payment_mode": payment_mode,
        "channels": channels,
        "pending_attempts": attempt_stats["pending"] or 0,
        "review_attempts": attempt_stats["review"] or 0,
        "mail_mode": settings.MAIL_MODE,
        "email_host": settings.EMAIL_HOST if settings.MAIL_MODE == "smtp" else "Console",
        "default_from_email": settings.DEFAULT_FROM_EMAIL,
        "admin_email_configured": bool(settings.ADMIN_EMAIL_RECEIVE),
        "default_test_email": default_email,
        "db_vendor": connection.vendor,
        "backup_dir": str(backup_dir) if backup_dir else "Không áp dụng (in-memory)",
        "backup_count": backup_count,
        "latest_backup": latest_backup,
        "illustration_count": illustration_count,
        "missing_product_webp": missing_product_webp,
        "missing_article_webp": missing_article_webp,
        "cache_keys": cache_keys,
        "debug_mode": settings.DEBUG,
        "live_rss": settings.LIVE_RSS,
        "django_version": django.get_version(),
        "python_version": sys.version.split()[0],
    })
