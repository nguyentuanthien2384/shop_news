from datetime import timedelta

from django.contrib import admin
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .define import LOW_STOCK_THRESHOLD
from .models import Order, PaymentAttempt, SiteSettings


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

ONLINE_METHODS = (Order.BANK, Order.VNPAY, Order.ZALOPAY)
REVIEW_ATTEMPT_Q = Q(status=PaymentAttempt.Status.REVIEW) | ~Q(review_reason="")
AWAITING_PAYMENT_Q = Q(payment_method__in=ONLINE_METHODS, paid_at__isnull=True) & ~Q(
    status__in=("cancel", "finish", "returned")
)
SANDBOX_ORDER_Q = Q(payment_profile__startswith="sandbox:")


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
        return [(key, label) for key, (label, _) in STOCK_LEVELS.items()]

    def queryset(self, request, queryset):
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


class OrderPaymentFilter(admin.SimpleListFilter):
    title = "Tình trạng thanh toán"
    parameter_name = "payment_state"

    def lookups(self, request, model_admin):
        return (
            ("review", "Cần đối soát"),
            ("awaiting", "Chờ thanh toán trực tuyến"),
            ("paid", "Đã thanh toán"),
            ("unpaid_cod", "COD chưa thu tiền"),
            ("refund", "Đã hủy nhưng đã thu tiền"),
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
                status__in=("cancel", "returned")
            )
        if value == "refund":
            return queryset.filter(status="cancel", paid_at__isnull=False)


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
            return queryset.exclude(order__payment_profile__startswith="sandbox:")
        if self.value() == "sandbox":
            return queryset.filter(order__payment_profile__startswith="sandbox:")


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
            ("valid", "Đang có hiệu lực"),
            ("expired", "Đã hết hạn"),
            ("inactive", "Đang tắt"),
        )

    def queryset(self, request, queryset):
        today = timezone.localdate()
        if self.value() == "valid":
            return queryset.filter(is_active=True).filter(
                Q(expires_on__isnull=True) | Q(expires_on__gte=today)
            )
        if self.value() == "expired":
            return queryset.filter(expires_on__lt=today)
        if self.value() == "inactive":
            return queryset.filter(is_active=False)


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
        return (("yes", "Đã gắn bài cẩm nang"), ("no", "Chưa gắn cẩm nang"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(articles__isnull=False).distinct()
        if self.value() == "no":
            return queryset.filter(articles__isnull=True)


class ContactStatusFilter(admin.SimpleListFilter):
    title = "Trạng thái phản hồi"
    parameter_name = "contacted__exact"

    def lookups(self, request, model_admin):
        return (("0", "Chưa liên hệ"), ("1", "Đã liên hệ"))

    def queryset(self, request, queryset):
        if self.value() in ("0", "1"):
            return queryset.filter(contacted=(self.value() == "1"))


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
    title = "Hiển thị ở giỏ hàng"
    parameter_name = "public"

    def lookups(self, request, model_admin):
        return (("1", "Gợi ý ở giỏ hàng"), ("0", "Mã riêng (nhập tay)"))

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
            ("notified", "Đã báo khách"),
        )

    def queryset(self, request, queryset):
        if self.value() == "ready":
            return queryset.filter(
                notified=False,
                product__status="published",
                product__category__status="published",
            ).filter(Q(product__stock__isnull=True) | Q(product__stock__gt=0))
        if self.value() == "waiting":
            return queryset.filter(notified=False, product__stock=0)
        if self.value() == "notified":
            return queryset.filter(notified=True)


class CustomerPurchaseFilter(admin.SimpleListFilter):
    title = "Lịch sử mua hàng"
    parameter_name = "orders"

    def lookups(self, request, model_admin):
        return (
            ("finished", "Đã có đơn hoàn tất"),
            ("ordered", "Đã từng đặt đơn"),
            ("none", "Chưa có đơn hàng"),
        )

    def queryset(self, request, queryset):
        if self.value() == "finished":
            return queryset.filter(total_spent__gt=0)
        if self.value() == "ordered":
            return queryset.filter(order_count__gt=0)
        if self.value() == "none":
            return queryset.filter(order_count=0)
