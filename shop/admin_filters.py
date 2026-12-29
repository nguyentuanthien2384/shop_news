from datetime import datetime, time, timedelta, timezone as dt_timezone

from django.contrib import admin
from django.db import connection
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from .define import APP_VALUE_STATUS_ACTIVE, LOW_STOCK_THRESHOLD
from .models import Order, PaymentAttempt, Review, SiteSettings


def low_stock_threshold():
    return SiteSettings.cached().low_stock_threshold


def stock_levels(threshold=None):
    limit = low_stock_threshold() if threshold is None else threshold
    return {
        "empty": ("Hết hàng", Q(stock=0)),
        "low": ("Sắp hết hàng", Q(stock__range=(1, limit))),
        "available": ("Còn hàng", Q(stock__gt=limit)),
        "unknown": ("Chưa theo dõi", Q(stock__isnull=True)),
    }


STOCK_LEVELS = stock_levels(LOW_STOCK_THRESHOLD)

REVIEW_ATTEMPT_Q = Q(reviewed_at=None) & (Q(status=PaymentAttempt.Status.REVIEW) | ~Q(review_reason=""))
AWAITING_PAYMENT_Q = Order.AWAITING_PAYMENT
SANDBOX_ORDER_Q = Q(is_test=True)


def order_needs_review_subquery():
    return PaymentAttempt.objects.filter(REVIEW_ATTEMPT_Q, order_id=OuterRef("pk"))


def stock_level(stock, threshold=None):
    limit = low_stock_threshold() if threshold is None else threshold
    if stock is None:
        return "unknown"
    if stock == 0:
        return "empty"
    return "low" if stock <= limit else "available"


class StockFilter(admin.SimpleListFilter):
    title = "Tình trạng kho"
    parameter_name = "inventory"

    def lookups(self, request, model_admin):
        return [(key, label) for key, (label, _) in STOCK_LEVELS.items()] + [
            ("wanted", "Hết hàng có người yêu thích"),
        ]

    def queryset(self, request, queryset):
        if self.value() == "wanted":
            return queryset.filter(stock=0, favorite_count__gt=0)
        if self.value() in STOCK_LEVELS:
            levels = stock_levels(SiteSettings.for_request(request).low_stock_threshold)
            return queryset.filter(levels[self.value()][1])


class SaleFilter(admin.SimpleListFilter):
    title = "Giá khuyến mãi"
    parameter_name = "sale"

    def lookups(self, request, model_admin):
        return (("yes", "Đang giảm giá"), ("no", "Giá thường"))

    def queryset(self, request, queryset):
        if self.value() in ("yes", "no"):
            return queryset.filter(price_sale__isnull=self.value() == "no")


def order_date_range(field, start, end):
    # Lọc theo giờ Việt Nam, không phụ thuộc bảng múi giờ của MySQL.
    first = timezone.make_aware(datetime.combine(start, time.min))
    stop = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    return Q(**{f"{field}__gte": first, f"{field}__lt": stop})


def completion_day(field="completed_at"):
    if connection.vendor == "mysql" and not connection.features.has_zoneinfo_database:
        # MySQL lưu giờ UTC. Việt Nam dùng cùng một độ lệch quanh năm.
        local_time = F(field) + timezone.localtime().utcoffset()
        return TruncDate(local_time, tzinfo=dt_timezone.utc)
    return TruncDate(field)


def order_period(value):
    today = timezone.localdate()
    if value in ("7", "30", "90"):
        return order_date_range("created", today - timedelta(days=int(value) - 1), today)
    if value in ("finished_today", "finished_month"):
        start = today if value == "finished_today" else today.replace(day=1)
        return Q(status="finish") & order_date_range("completed_at", start, today)
    starts = {"today": today, "week": today - timedelta(days=today.weekday()), "month": today.replace(day=1)}
    return order_date_range("created", starts[value], today) if value in starts else Q()


def order_attention(key):
    return {
        "late": Q(status__in=("order", "confirm", "delivery", "failed_delivery")) & (
            Q(expected_delivery__lt=timezone.localdate()) |
            Q(expected_delivery=None, initial_delivery__lt=timezone.localdate())
        ),
        "held": AWAITING_PAYMENT_Q & Q(created__lt=timezone.now() - timedelta(hours=24), orderitem__stock_deducted=True),
        "refund": Q(status__in=("cancel", "paid_return"), paid_at__isnull=False, refunded__lt=F("total")),
        "retry": Q(status="failed_delivery"),
    }[key]


class AttentionFilter(admin.SimpleListFilter):
    title = "Cần xử lý"
    parameter_name = "attention"
    options = {
        "late": "Quá hẹn giao", "held": "Giữ kho quá 24 giờ",
        "refund": "Chờ hoàn tiền", "retry": "Giao chưa thành công",
    }

    def lookups(self, request, model_admin):
        return list(self.options.items())

    def queryset(self, request, queryset):
        if self.value() in self.options:
            return queryset.filter(order_attention(self.value())).distinct()


class OrderPeriodFilter(admin.SimpleListFilter):
    title = "Thời gian"
    parameter_name = "period"

    def lookups(self, request, model_admin):
        return (
            ("7", "Đặt trong 7 ngày"), ("30", "Đặt trong 30 ngày"), ("90", "Đặt trong 90 ngày"),
            ("today", "Đặt hôm nay"), ("week", "Đặt tuần này"), ("month", "Đặt tháng này"),
            ("finished_today", "Giao xong hôm nay"), ("finished_month", "Giao xong tháng này"),
        )

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(order_period(self.value()))


class OrderPaymentFilter(admin.SimpleListFilter):
    title = "Tình trạng thanh toán"
    parameter_name = "payment_state"

    def lookups(self, request, model_admin):
        return (
            ("review", "Cần đối soát"),
            ("awaiting", "Chờ thanh toán trực tuyến"),
            ("paid", "Đã thanh toán"),
            ("unpaid_cod", "COD chưa thu tiền"),
            ("refund", "Chờ hoàn tiền sau hủy hoặc giao thất bại"),
        )

    def queryset(self, request, queryset):
        value = self.value()
        if value == "review":
            return queryset.filter(Exists(order_needs_review_subquery()))
        if value == "awaiting":
            return queryset.filter(AWAITING_PAYMENT_Q)
        if value == "paid":
            return queryset.filter(paid_at__isnull=False)
        if value == "unpaid_cod":
            return queryset.filter(payment_method=Order.COD, paid_at__isnull=True).exclude(
                status__in=("cancel", "returned", "paid_return")
            )
        if value == "refund":
            return queryset.filter(order_attention("refund"))


class OrderEnvironmentFilter(admin.SimpleListFilter):
    title = "Môi trường"
    parameter_name = "env"

    def lookups(self, request, model_admin):
        return (("live", "Đơn thực tế"), ("sandbox", "Đơn thử nghiệm"))

    def queryset(self, request, queryset):
        if self.value() == "live":
            return queryset.exclude(SANDBOX_ORDER_Q)
        if self.value() == "sandbox":
            return queryset.filter(SANDBOX_ORDER_Q)


class PaymentReviewFilter(admin.SimpleListFilter):
    title = "Đối soát"
    parameter_name = "review"

    def lookups(self, request, model_admin):
        return (("1", "Cần đối soát"), ("0", "Không cần đối soát"))

    def queryset(self, request, queryset):
        if self.value() == "1":
            return queryset.filter(REVIEW_ATTEMPT_Q)
        if self.value() == "0":
            return queryset.exclude(REVIEW_ATTEMPT_Q)


class PaymentEnvironmentFilter(admin.SimpleListFilter):
    title = "Môi trường"
    parameter_name = "env"

    def lookups(self, request, model_admin):
        return (("live", "Thực tế"), ("sandbox", "Thử nghiệm"))

    def queryset(self, request, queryset):
        if self.value() == "live":
            return queryset.exclude(order__is_test=True)
        if self.value() == "sandbox":
            return queryset.filter(order__is_test=True)


class IllustrationFilter(admin.SimpleListFilter):
    title = "Loại ảnh"
    parameter_name = "photo"

    def lookups(self, request, model_admin):
        return (("illustration", "Ảnh minh họa"), ("real", "Ảnh thật"))

    def queryset(self, request, queryset):
        if self.value() == "illustration":
            return queryset.filter(image__contains="-illustration-original.")
        if self.value() == "real":
            return queryset.exclude(image__contains="-illustration-original.")


class CouponStatusFilter(admin.SimpleListFilter):
    title = "Hiệu lực"
    parameter_name = "validity"

    def lookups(self, request, model_admin):
        return (
            ("valid", "Đang có hiệu lực"), ("future", "Sắp áp dụng"), ("used", "Hết lượt"),
            ("expired", "Đã hết hạn"),
            ("inactive", "Đang tắt"), ("hidden", "Danh mục đang ẩn"),
        )

    def queryset(self, request, queryset):
        # Mỗi mã chỉ thuộc một nhóm, cùng thứ tự với CouponAdmin.validity_badge.
        if self.value() == "inactive":
            return queryset.filter(is_active=False)
        today = timezone.localdate()
        active = queryset.filter(is_active=True)
        if self.value() == "future":
            return active.filter(starts_on__gt=today)
        started = active.exclude(starts_on__gt=today)
        if self.value() == "used":
            return started.filter(usage_limit__lte=F("used_count"))
        remaining = started.exclude(usage_limit__lte=F("used_count"))
        if self.value() == "expired":
            return remaining.filter(expires_on__lt=today)
        current = remaining.exclude(expires_on__lt=today)
        visible = Q(category__isnull=True) | Q(category__status=APP_VALUE_STATUS_ACTIVE)
        if self.value() == "hidden":
            return current.exclude(visible)
        if self.value() == "valid":
            return current.filter(visible)


class UserRoleFilter(admin.SimpleListFilter):
    title = "Vai trò"
    parameter_name = "role"

    def lookups(self, request, model_admin):
        return (
            ("superuser", "Quản trị viên"),
            ("staff", "Nhân viên"),
            ("customer", "Khách hàng"),
        )

    def queryset(self, request, queryset):
        if self.value() == "superuser":
            return queryset.filter(is_superuser=True)
        if self.value() == "staff":
            return queryset.filter(is_staff=True, is_superuser=False)
        if self.value() == "customer":
            return queryset.filter(is_staff=False, is_superuser=False)


class OrderPaymentMethodFilter(admin.SimpleListFilter):
    title = "Phương thức thanh toán"
    parameter_name = "payment_method"

    def lookups(self, request, model_admin):
        return (
            ("cod", "COD · Khi nhận hàng"),
            ("bank", "Chuyển khoản (VietQR)"),
            ("vnpay", "VNPAY"),
            ("zalopay", "ZaloPay"),
        )

    def queryset(self, request, queryset):
        if self.value() in ("cod", "bank", "vnpay", "zalopay"):
            return queryset.filter(payment_method=self.value())


class CouponUseFilter(admin.SimpleListFilter):
    title = "Đơn áp mã còn hiệu lực"
    parameter_name = "used_code"

    def lookups(self, request, model_admin):
        code = request.GET.get(self.parameter_name)
        return [(code, code)] if code else []

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(coupon_code=self.value()).exclude(status__in=("cancel", "returned", "paid_return"))


class OrderCouponFilter(admin.SimpleListFilter):
    title = "Mã giảm giá"
    parameter_name = "coupon"

    def lookups(self, request, model_admin):
        return (("used", "Có dùng mã"), ("none", "Không dùng mã"))

    def queryset(self, request, queryset):
        if self.value() == "used":
            return queryset.exclude(coupon_code="")
        if self.value() == "none":
            return queryset.filter(coupon_code="")


class ProductVisibilityFilter(admin.SimpleListFilter):
    title = "Hiển thị trên cửa hàng"
    parameter_name = "public_product"

    def lookups(self, request, model_admin):
        return (("yes", "Khách xem được"), ("no", "Đang ẩn"))

    def queryset(self, request, queryset):
        visible = Q(status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE)
        if self.value() == "yes":
            return queryset.filter(visible)
        if self.value() == "no":
            return queryset.exclude(visible)


class ProductSpecialFilter(admin.SimpleListFilter):
    title = "Hiển thị nổi bật"
    parameter_name = "special"

    def lookups(self, request, model_admin):
        return (("1", "Sản phẩm nổi bật"), ("0", "Sản phẩm thường"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(special=(self.value() == "1"))


class ProductGuideFilter(admin.SimpleListFilter):
    title = "Cẩm nang chăm cây"
    parameter_name = "has_guides"

    def lookups(self, request, model_admin):
        return (("yes", "Đã gắn bài cẩm nang"), ("no", "Chưa gắn cẩm nang"),
                ("live", "Có bài công khai"), ("missing", "Chưa có bài công khai"))

    def queryset(self, request, queryset):
        if self.value() in ("live", "missing"):
            return queryset.filter(has_live_guide=self.value() == "live")
        if self.value() == "yes":
            return queryset.filter(articles__isnull=False).distinct()
        if self.value() == "no":
            return queryset.filter(articles__isnull=True)


class ContactWorkFilter(admin.SimpleListFilter):
    title = "Lịch tư vấn"
    parameter_name = "work"
    options = {"today": "Đến hẹn hôm nay", "late": "Quá hẹn", "free": "Chưa phân công", "mine": "Của tôi"}

    def lookups(self, request, model_admin):
        return self.options.items()

    @staticmethod
    def condition(key, user):
        today = timezone.localdate()
        return Q(contacted=False) & {
            "today": Q(follow_up=today), "late": Q(follow_up__lt=today),
            "free": Q(assigned_to=None), "mine": Q(assigned_to=user),
        }[key]

    def queryset(self, request, queryset):
        if self.value() in self.options:
            return queryset.filter(self.condition(self.value(), request.user))


class ContactStatusFilter(admin.SimpleListFilter):
    title = "Trạng thái phản hồi"
    parameter_name = "contacted__exact"

    def lookups(self, request, model_admin):
        return (("0", "Chưa liên hệ"), ("1", "Đã liên hệ"))

    def queryset(self, request, queryset):
        if self.value() in ("0", "1"):
            return queryset.filter(contacted=(self.value() == "1"))


class LowRatingFilter(admin.SimpleListFilter):
    title = "Cần phản hồi"
    parameter_name = "low_rating"

    def lookups(self, request, model_admin):
        return [("yes", "1–2 sao chưa phản hồi hoặc khách đã sửa")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(Review.needs_reply())


def urgent_return():
    return Q(status="open", order__is_test=False, order__completed_at__lte=timezone.now() - timedelta(hours=42))


class RefundDayFilter(admin.SimpleListFilter):
    title = "Ngày hoàn tiền"
    parameter_name = "refund_day"

    def lookups(self, request, model_admin):
        day = self.value()
        return [(day, day)] if day else []

    def queryset(self, request, queryset):
        if self.value():
            try:
                day = datetime.strptime(self.value(), "%Y-%m-%d").date()
                return queryset.filter(order_date_range("closed_at", day, day), status="done", resolution="refund")
            except (ValueError, OverflowError):
                return queryset.none()


class ReturnDeadlineFilter(admin.SimpleListFilter):
    title = "Hạn đổi trả"
    parameter_name = "urgent"

    def lookups(self, request, model_admin):
        return [("yes", "Còn dưới 6 giờ hoặc đã quá mốc 48 giờ")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(urgent_return())


class ReviewVisibilityFilter(admin.SimpleListFilter):
    title = "Hiển thị công khai"
    parameter_name = "visible"

    def lookups(self, request, model_admin):
        return (("1", "Đang hiển thị"), ("0", "Đang ẩn"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(is_visible=(self.value() == "1"))


class VerifiedBuyerFilter(admin.SimpleListFilter):
    title = "Xác thực mua hàng"
    parameter_name = "verified"

    def lookups(self, request, model_admin):
        return (("yes", "Đã mua tại cửa hàng"), ("no", "Chưa có đơn hoàn tất"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(has_purchased=True)
        if self.value() == "no":
            return queryset.filter(has_purchased=False)


class CouponPublicFilter(admin.SimpleListFilter):
    title = "Hiển thị mã ưu đãi"
    parameter_name = "public"

    def lookups(self, request, model_admin):
        return (("1", "Gợi ý ở giỏ hàng và tài khoản"), ("0", "Mã riêng (nhập tay)"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(is_public=(self.value() == "1"))


class SubscriberStatusFilter(admin.SimpleListFilter):
    title = "Trạng thái nhận tin"
    parameter_name = "active"

    def lookups(self, request, model_admin):
        return (("1", "Đang nhận tin"), ("0", "Đã tạm dừng"))

    def queryset(self, request, queryset):
        if self.value() in ("1", "0"):
            return queryset.filter(is_active=(self.value() == "1"))


def ready_alerts():
    return Q(notified=False, product__status="published", product__category__status="published") & (
        Q(product__stock__isnull=True) | Q(product__stock__gt=0)
    )


class StockAlertStateFilter(admin.SimpleListFilter):
    title = "Tình trạng xử lý"
    parameter_name = "state"

    def lookups(self, request, model_admin):
        return (
            ("ready", "Đã có hàng lại · Chờ báo"),
            ("waiting", "Sản phẩm vẫn hết hàng"),
            ("paused", "Tạm ngừng bán"),
            ("notified", "Đã báo khách"),
        )

    def queryset(self, request, queryset):
        if self.value() == "ready":
            return queryset.filter(ready_alerts())
        visible = Q(product__status=APP_VALUE_STATUS_ACTIVE, product__category__status=APP_VALUE_STATUS_ACTIVE)
        if self.value() == "paused":
            return queryset.filter(notified=False).exclude(visible)
        if self.value() == "waiting":
            return queryset.filter(visible, notified=False, product__stock=0)
        if self.value() == "notified":
            return queryset.filter(notified=True)


class CustomerPurchaseFilter(admin.SimpleListFilter):
    title = "Lịch sử mua hàng"
    parameter_name = "orders"

    def lookups(self, request, model_admin):
        return (
            ("new", "Khách mới · dưới 2 đơn đã giao"), ("repeat", "Quay lại · 2 đơn đã giao"),
            ("loyal", "Thân thiết · từ 3 đơn đã giao"),
            ("finished", "Đã có đơn hoàn tất"),
            ("ordered", "Đã từng đặt đơn"),
            ("none", "Chưa có đơn hàng"),
        )

    def queryset(self, request, queryset):
        if self.value() == "finished":
            return queryset.filter(purchases__gt=0)
        if self.value() == "new":
            return queryset.filter(purchases__lt=2)
        if self.value() == "repeat":
            return queryset.filter(purchases=2)
        if self.value() == "loyal":
            return queryset.filter(purchases__gte=3)
        if self.value() == "ordered":
            return queryset.filter(order_count__gt=0)
        if self.value() == "none":
            return queryset.filter(order_count=0)
