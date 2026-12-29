from datetime import timedelta

from django import template
from django.core.exceptions import FieldDoesNotExist
from django.db.models import Count, Exists, F, Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from shop.admin_filters import (
    AttentionFilter, ContactWorkFilter, completion_day, order_attention, order_date_range, ready_alerts, urgent_return,
    AWAITING_PAYMENT_Q, SANDBOX_ORDER_Q, order_needs_review_subquery, order_period, stock_levels,
)
from shop.helpers import format_currency_vietnam
from shop.models import Contact, Order, Product, ReturnRequest, Review, StockAlert, StockInspection

register = template.Library()


@register.simple_tag
def readonly_value(field, request):
    # Django tự tạo liên kết cho khóa ngoại, kể cả khi nhân viên không mở được trang đích.
    obj = field.form.instance
    name = field.field["name"]
    try:
        relation = obj._meta.get_field(name)
    except FieldDoesNotExist:
        return field.contents()
    if relation.many_to_one or relation.one_to_one:
        site = field.model_admin.admin_site
        if site.is_registered(relation.related_model):
            other = site.get_model_admin(relation.related_model)
            value = getattr(obj, name, None)
            if value is not None and not other.has_view_or_change_permission(request, value):
                return str(value)
    return field.contents()


@register.simple_tag
def related_value(cl, item):
    # Use the same field Django validated for this lookup, including non-PK relations.
    return str(item.serializable_value(cl.to_field or item._meta.pk.attname))


@register.simple_tag
def store_overview(user):
    cards = []
    reports = user.has_perm("shop.view_reports") and user.has_perm("shop.view_order")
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
        if reports:
            aggregates["sales"] = Sum(
                F("total") - Coalesce("shipping_fee", 0, output_field=Order._meta.get_field("total")),
                filter=order_period("finished_month"),
            )
        stats = Order.objects.exclude(SANDBOX_ORDER_Q).alias(
            needs_review=Exists(order_needs_review_subquery())
        ).aggregate(**aggregates)
        for key, (label, query, _) in filters.items():
            cards.append((label, stats[key], f"{url}?{query}&env=live", key))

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

    if reports:
        orders = reverse("admin:shop_order_changelist")
        cards.append(("Tiền hàng đã giao tháng này", format_currency_vietnam(stats["sales"] or 0),
                      f"{orders}?period=finished_month&env=live", "sales"))
    return cards


@register.simple_tag
def daily_work(user):
    tasks = []
    result = {"tasks": tasks}
    if user.has_perm("shop.view_order"):
        base = Order.objects.filter(is_test=False)
        result["latest"] = base.order_by("-created", "-pk")[:5]
        counts = base.aggregate(**{
            key: Count("pk", distinct=True, filter=order_attention(key)) for key in AttentionFilter.options
        })
        for key, label in AttentionFilter.options.items():
            if counts[key]:
                url = reverse("admin:shop_order_changelist", query={"env": "live", "attention": key})
                tasks.append((label, counts[key], url))
        if user.has_perm("shop.view_reports"):
            today = timezone.localdate()
            dates = [today - timedelta(days=i) for i in reversed(range(7))]
            money = F("total") - Coalesce("shipping_fee", 0, output_field=Order._meta.get_field("total"))
            rows = base.filter(order_date_range("completed_at", dates[0], today), status="finish")
            daily = dict(rows.annotate(day=completion_day()).values("day")
                         .annotate(amount=Sum(money)).values_list("day", "amount"))
            result["chart"] = [(day, daily.get(day, 0)) for day in dates]
            result["maximum"] = max(daily.values(), default=0) or 1
            result["today"] = format_currency_vietnam(daily.get(today, 0))
            result["yesterday"] = format_currency_vietnam(daily.get(dates[-2], 0))
    if user.has_perm("shop.view_product"):
        wanted = Product.objects.filter(stock=0, favorite__isnull=False).distinct().count()
        if wanted:
            tasks.append(("Cây hết hàng có người yêu thích", wanted,
                          reverse("admin:shop_product_changelist", query={"inventory": "wanted"})))
    if user.has_perm("shop.view_contact"):
        counts = Contact.objects.aggregate(**{
            key: Count("pk", filter=ContactWorkFilter.condition(key, user)) for key in ContactWorkFilter.options
        })
        for key, label in ContactWorkFilter.options.items():
            if counts[key]:
                tasks.append((f"Tư vấn · {label}", counts[key],
                              reverse("admin:shop_contact_changelist", query={"work": key})))
    if user.has_perm("shop.manage_stock"):
        tasks.append(("Dòng hàng chờ kiểm tra kiện hoàn", StockInspection.objects.filter(checked_at=None).count(),
                      reverse("admin:shop_stockinspection_changelist", query={"checked_at__isempty": "1"})))
    if user.has_perm("shop.view_stockalert"):
        tasks.append(("Có hàng lại, chờ báo", StockAlert.objects.filter(ready_alerts()).count(),
                      reverse("admin:shop_stockalert_changelist", query={"state": "ready"})))
    if user.has_perm("shop.view_review"):
        tasks.append(("1–2 sao chưa phản hồi hoặc khách đã sửa", Review.objects.filter(Review.needs_reply()).count(),
                      reverse("admin:shop_review_changelist", query={"low_rating": "yes"})))
    if user.has_perm("shop.view_returnrequest"):
        tasks.append(("Đổi trả sắp hoặc đã quá 48 giờ", ReturnRequest.objects.filter(urgent_return()).count(),
                      reverse("admin:shop_returnrequest_changelist", query={"urgent": "yes"})))
    return result


@register.simple_tag
def store_sections(app_list):
    # Chỉ sắp xếp các mục Django đã cho phép người dùng xem.
    groups = {"Cửa hàng": [], "Cẩm nang": [], "Chăm sóc khách hàng": [], "Hệ thống": []}
    for app in app_list:
        for model in app["models"]:
            if app["app_label"] == "news":
                section = "Cẩm nang"
            elif model["object_name"] in ("Newsletter", "NewsletterDelivery", "ReturnRequest", "Contact", "Review", "CustomerProfile", "Subscriber", "StockAlert"):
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
