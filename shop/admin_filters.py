from datetime import timedelta

from django.contrib import admin
from django.db.models import Q
from django.utils import timezone

from .define import LOW_STOCK_THRESHOLD


STOCK_LEVELS = {
    "empty": ("Hết hàng", Q(stock=0)),
    "low": ("Sắp hết hàng", Q(stock__range=(1, LOW_STOCK_THRESHOLD))),
    "available": ("Còn hàng", Q(stock__gt=LOW_STOCK_THRESHOLD)),
    "unknown": ("Chưa theo dõi", Q(stock__isnull=True)),
}


def stock_level(stock):
    if stock is None:
        return "unknown"
    if stock == 0:
        return "empty"
    return "low" if stock <= LOW_STOCK_THRESHOLD else "available"


class StockFilter(admin.SimpleListFilter):
    title = "Tình trạng kho"
    parameter_name = "inventory"

    def lookups(self, request, model_admin):
        return [(key, label) for key, (label, _) in STOCK_LEVELS.items()]

    def queryset(self, request, queryset):
        if self.value() in STOCK_LEVELS:
            return queryset.filter(STOCK_LEVELS[self.value()][1])


class SaleFilter(admin.SimpleListFilter):
    title = "Giá khuyến mãi"
    parameter_name = "sale"

    def lookups(self, request, model_admin):
        return (("yes", "Đang giảm giá"), ("no", "Giá thường"))

    def queryset(self, request, queryset):
        if self.value() in ("yes", "no"):
            return queryset.filter(price_sale__isnull=self.value() == "no")


def order_period(value):
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    return {
        "today": Q(created__date=today),
        "week": Q(created__date__range=(monday, today)),
        "month": Q(created__date__range=(first, today)),
        "finished_today": Q(status="finish", completed_at__date=today),
        "finished_month": Q(status="finish", completed_at__date__range=(first, today)),
    }.get(value, Q())


class OrderPeriodFilter(admin.SimpleListFilter):
    title = "Thời gian"
    parameter_name = "period"

    def lookups(self, request, model_admin):
        return (
            ("today", "Đặt hôm nay"), ("week", "Đặt tuần này"), ("month", "Đặt tháng này"),
            ("finished_today", "Giao xong hôm nay"), ("finished_month", "Giao xong tháng này"),
        )

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(order_period(self.value()))
