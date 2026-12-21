from django import template
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse

from shop.admin_filters import STOCK_LEVELS, order_period
from shop.helpers import format_currency_vietnam
from shop.models import Order, Product

register = template.Library()


@register.simple_tag
def store_overview(user):
    cards = []
    if user.has_perm("shop.view_order") or user.has_perm("shop.change_order"):
        url = reverse("admin:shop_order_changelist")
        filters = {
            "pending": ("Chờ xác nhận", "status__exact=order", Q(status="order")),
            "delivery": ("Đang giao hàng", "status__exact=delivery", Q(status="delivery")),
            "today": ("Đơn hôm nay", "period=today", order_period("today")),
            "completed": ("Giao xong hôm nay", "period=finished_today", order_period("finished_today")),
        }
        aggregates = {key: Count("pk", filter=condition) for key, (_, _, condition) in filters.items()}
        if user.is_superuser:
            aggregates["sales"] = Sum(
                F("total") - Coalesce("shipping_fee", 0, output_field=Order._meta.get_field("total")),
                filter=order_period("finished_month"),
            )
        stats = Order.objects.aggregate(**aggregates)
        for key, (label, query, _) in filters.items():
            cards.append((label, stats[key], f"{url}?{query}", key))

    if user.has_perm("shop.view_product") or user.has_perm("shop.change_product"):
        url = reverse("admin:shop_product_changelist")
        keys = ("low", "empty", "unknown")
        counts = Product.objects.aggregate(**{
            key: Count("pk", filter=STOCK_LEVELS[key][1]) for key in keys
        })
        for key in keys:
            cards.append((STOCK_LEVELS[key][0], counts[key], f"{url}?inventory={key}", key))

    if user.is_superuser:
        orders = reverse("admin:shop_order_changelist")
        cards.append(("Tiền hàng đã giao tháng này", format_currency_vietnam(stats["sales"] or 0),
                      f"{orders}?period=finished_month", "sales"))
    return cards


@register.simple_tag
def store_sections(app_list):
    # Chỉ sắp xếp các mục Django đã cho phép người dùng xem.
    groups = {"Cửa hàng": [], "Cẩm nang": [], "Chăm sóc khách hàng": [], "Hệ thống": []}
    for app in app_list:
        for model in app["models"]:
            if app["app_label"] == "news":
                section = "Cẩm nang"
            elif model["object_name"] in ("Contact", "CustomerProfile"):
                section = "Chăm sóc khách hàng"
            elif app["app_label"] == "shop" and model["object_name"] != "SiteSettings":
                section = "Cửa hàng"
            else:
                section = "Hệ thống"
            groups[section].append(model)
    priority = {"Order": 0, "Product": 1, "StockMovement": 2}
    groups["Cửa hàng"].sort(key=lambda model: priority.get(model["object_name"], 3))
    return [(title, models) for title, models in groups.items() if models]
