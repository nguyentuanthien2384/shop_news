from datetime import timedelta

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import render
from django.utils import timezone

from .admin_filters import SANDBOX_ORDER_Q
from .helpers import format_currency_vietnam
from .models import Order, OrderItem, Product

REPORT_RANGES = (
    ("7", "7 ngày qua"),
    ("30", "30 ngày qua"),
    ("month", "Tháng này"),
    ("90", "90 ngày qua"),
)


def _require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied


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
