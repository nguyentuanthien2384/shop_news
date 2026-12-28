from django import template
from django.db.models import Count, Exists, F, Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse

from shop.admin_filters import (
    AWAITING_PAYMENT_Q, SANDBOX_ORDER_Q, order_needs_review_subquery, order_period, stock_levels,
)
from shop.helpers import format_currency_vietnam
from shop.models import Contact, Order, Product

register = template.Library()


@register.simple_tag
def related_value(cl, item):
    # Use the same field Django validated for this lookup, including non-PK relations.
    return str(item.serializable_value(cl.to_field or item._meta.pk.attname))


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
            "awaiting": ("Chờ thanh toán", "payment_state=awaiting", AWAITING_PAYMENT_Q),
            "review": ("Cần đối soát", "payment_state=review", Q(needs_review=True)),
        }
        aggregates = {key: Count("pk", filter=condition) for key, (_, _, condition) in filters.items()}
        if user.is_superuser:
            aggregates["sales"] = Sum(
                F("total") - Coalesce("shipping_fee", 0, output_field=Order._meta.get_field("total")),
                filter=order_period("finished_month") & ~SANDBOX_ORDER_Q,
            )
        stats = Order.objects.alias(needs_review=Exists(order_needs_review_subquery())).aggregate(**aggregates)
        for key, (label, query, _) in filters.items():
            cards.append((label, stats[key], f"{url}?{query}", key))

    if user.has_perm("shop.view_product") or user.has_perm("shop.change_product"):
        url = reverse("admin:shop_product_changelist")
        levels = stock_levels()
        keys = ("low", "empty", "unknown")
        counts = Product.objects.aggregate(**{
            key: Count("pk", filter=levels[key][1]) for key in keys
        })
        for key in keys:
            cards.append((levels[key][0], counts[key], f"{url}?inventory={key}", key))

    if user.has_perm("shop.view_contact") or user.has_perm("shop.change_contact"):
        url = reverse("admin:shop_contact_changelist")
        cards.append((
            "Liên hệ chưa phản hồi",
            Contact.objects.filter(contacted=False).count(),
            f"{url}?contacted__exact=0",
            "contact",
        ))

    if user.is_superuser:
        orders = reverse("admin:shop_order_changelist")
        cards.append(("Tiền hàng đã giao tháng này", format_currency_vietnam(stats["sales"] or 0),
                      f"{orders}?period=finished_month&env=live", "sales"))
    return cards


@register.simple_tag
def store_sections(app_list):
    # Chỉ sắp xếp các mục Django đã cho phép người dùng xem.
    groups = {"Cửa hàng": [], "Cẩm nang": [], "Chăm sóc khách hàng": [], "Hệ thống": []}
    for app in app_list:
        for model in app["models"]:
            if app["app_label"] == "news":
                section = "Cẩm nang"
            elif model["object_name"] in ("Contact", "Review", "CustomerProfile", "Subscriber", "StockAlert"):
                section = "Chăm sóc khách hàng"
            elif app["app_label"] == "shop" and model["object_name"] != "SiteSettings":
                section = "Cửa hàng"
            else:
                section = "Hệ thống"
            groups[section].append(model)
    priority = {"Order": 0, "PaymentAttempt": 1, "Product": 2, "StockMovement": 3}
    groups["Cửa hàng"].sort(key=lambda model: priority.get(model["object_name"], 4))
    return [(title, models) for title, models in groups.items() if models]


@register.simple_tag
def admin_filter_summary(cl):
    active = []
    for spec in cl.filter_specs:
        choices = list(spec.choices(cl))
        if not choices:
            continue
        reset_url = choices[0]["query_string"]
        for choice in choices[1:]:
            if choice.get("selected"):
                active.append({
                    "title": spec.title,
                    "display": choice["display"],
                    "remove_url": reset_url,
                })
    return active
