from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F
from django.utils.timezone import now

from shop.define import APP_VALUE_STATUS_ORDER_CHOICES, APP_VALUE_STATUS_ORDER_DEFAULT, TABLE_ORDER_SHOW
from shop.stock import restore_stock

from .product import Product


class Order(models.Model):
    COD = "cod"
    BANK = "bank"
    VNPAY = "vnpay"
    ZALOPAY = "zalopay"
    PAYMENT_METHODS = (
        (COD, "Thanh toán khi nhận hàng (COD)"),
        (BANK, "Chuyển khoản ngân hàng (VietQR)"),
        (VNPAY, "VNPAY"),
        (ZALOPAY, "ZaloPay"),
    )
    NEXT_STATUS = {
        "order": ("confirm", "cancel"),
        "confirm": ("delivery", "cancel"),
        "delivery": ("finish",),
        "returned": (),
        "finish": (),
        "cancel": (),
    }

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
        verbose_name="Tài khoản",
    )
    code = models.CharField("Mã đơn", max_length=10, unique=True)
    checkout_token = models.UUIDField(null=True, unique=True, editable=False)
    email = models.EmailField()
    name = models.CharField("Người nhận", max_length=100)
    address = models.TextField("Địa chỉ giao hàng")
    phone = models.CharField("Điện thoại", max_length=20)
    note = models.CharField("Ghi chú của khách", max_length=500, blank=True)
    admin_note = models.TextField("Ghi chú nội bộ", max_length=500, blank=True)
    cancel_reason = models.CharField("Lý do hủy", max_length=500, blank=True)
    # Các đơn trước khi áp dụng chính sách giao hàng không có dữ liệu này.
    payment_method = models.CharField("Thanh toán", max_length=12, choices=PAYMENT_METHODS, blank=True)
    payment_profile = models.CharField(max_length=100, blank=True, editable=False)
    paid_at = models.DateTimeField("Đã thanh toán lúc", null=True, editable=False)
    shipping_fee = models.DecimalField("Phí vận chuyển", max_digits=15, decimal_places=0, null=True)
    quantity = models.IntegerField("Số lượng", default=0)
    coupon_code = models.CharField("Mã giảm giá", max_length=32, blank=True)
    discount = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    status = models.CharField(
        "Trạng thái", max_length=20,
        choices=APP_VALUE_STATUS_ORDER_CHOICES,
        default=APP_VALUE_STATUS_ORDER_DEFAULT,
    )
    created = models.DateTimeField("Ngày đặt", default=now)
    updated = models.DateTimeField("Cập nhật gần nhất", auto_now=True, null=True)
    completed_at = models.DateTimeField("Giao thành công lúc", null=True, editable=False)
    cancelled_at = models.DateTimeField("Đã hủy lúc", null=True, editable=False)

    class Meta:
        indexes = [
            models.Index(fields=["customer", "-created", "-id"], name="shop_order_history_idx"),
        ]
        verbose_name = verbose_name_plural = TABLE_ORDER_SHOW

    @property
    def after_discount(self):
        return self.total - (self.shipping_fee or 0)

    @property
    def subtotal(self):
        return self.after_discount + self.discount

    @property
    def status_label(self):
        return self.get_status_display()

    @property
    def online_payment(self):
        return self.payment_method in (self.BANK, self.VNPAY, self.ZALOPAY)

    @property
    def awaiting_payment(self):
        return self.online_payment and not self.paid_at and self.status not in ("cancel", "finish", "returned")

    @property
    def payment_outcome(self):
        if self.paid_at:
            return "confirmed"
        if self.status == "cancel":
            return "cancelled"
        if self.status == "returned":
            return "failed"
        if self.pk and self.payment_method:
            attempts = self.payments.all()
            if any(attempt.status == "review" for attempt in attempts):
                return "review"
            latest = max(attempts, key=lambda attempt: attempt.pk, default=None)
            if latest and latest.status in ("failed", "cancelled", "expired"):
                return latest.status
            if latest and latest.status == "pending" and latest.expires_at and latest.expires_at <= now():
                return "checking"
        if self.online_payment:
            return "pending"
        return "cod" if self.payment_method == self.COD else "unknown"

    @property
    def payment_status(self):
        if self.status == "cancel":
            return "Đã thu tiền · Cần kiểm tra hoàn tiền" if self.paid_at else "Đã hủy · Chưa thu tiền"
        return {
            "confirmed": "Đã thanh toán",
            "cancelled": "Đã hủy giao dịch",
            "failed": "Chưa thu được tiền COD" if self.payment_method == self.COD else "Thanh toán thất bại",
            "review": "Cần đối soát",
            "checking": "Đang xác minh kết quả",
            "expired": "Phiên hết hạn, chưa xác nhận thanh toán",
            "pending": "Chờ thanh toán",
            "cod": "Thu khi giao hàng",
            "unknown": "Chưa ghi nhận",
        }[self.payment_outcome]

    def next_statuses(self, previous):
        if previous == "delivery" and self.payment_method == self.COD and not self.paid_at:
            return (*self.NEXT_STATUS[previous], "returned")
        return self.NEXT_STATUS[previous]

    def check_transition(self, previous):
        if previous == self.status:
            return
        if previous == "cancel":
            raise ValidationError("Đơn đã hủy không thể mở lại.")
        if self.status not in self.next_statuses(previous):
            if self.status == "cancel":
                raise ValidationError("Chỉ có thể hủy đơn đang chờ xác nhận hoặc đã xác nhận.")
            raise ValidationError("Hãy xử lý đơn theo đúng thứ tự xác nhận, giao hàng và hoàn tất.")
        if self.status == "cancel" and not self.cancel_reason.strip():
            raise ValidationError("Vui lòng nhập lý do hủy đơn.")
        if self.status in ("delivery", "finish") and self.online_payment and not self.paid_at:
            raise ValidationError("Chỉ giao hàng sau khi đã nhận được thanh toán trực tuyến.")

    def clean(self):
        super().clean()
        if not self._state.adding:
            previous = Order.objects.values_list("status", flat=True).get(pk=self.pk)
            self.check_transition(previous)

    @transaction.atomic
    def save(self, *args, actor=None, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is not None:
            if not fields:
                return
            kwargs["update_fields"] = set(fields) | {"updated"}
            if "status" not in fields:
                return super().save(*args, **kwargs)

        previous = ""
        if self._state.adding:
            if self.status != APP_VALUE_STATUS_ORDER_DEFAULT:
                raise ValidationError("Đơn mới phải ở trạng thái chờ xác nhận.")
        else:
            saved = Order.objects.select_for_update().only(
                "status", "completed_at", "cancelled_at", "cancel_reason",
                "payment_method", "payment_profile", "paid_at",
            ).get(pk=self.pk)
            previous = saved.status
            # Không để một bản lưu cũ ghi đè kết quả vừa nhận từ cổng thanh toán.
            self.payment_method = saved.payment_method
            self.payment_profile = saved.payment_profile
            self.paid_at = saved.paid_at
            self.check_transition(previous)
            # Một bản lưu cũ gửi lại cùng trạng thái không được xóa mốc đã chốt.
            self.completed_at = saved.completed_at
            self.cancelled_at = saved.cancelled_at
            if previous == "cancel":
                self.cancel_reason = saved.cancel_reason

        changed = previous != self.status
        if changed and self.status == "finish":
            self.completed_at = now()
            if self.payment_method == self.COD:
                self.paid_at = self.completed_at
            if fields is not None:
                kwargs["update_fields"].update(("completed_at", "paid_at"))
        if changed and self.status == "cancel":
            self.cancelled_at = now()
            if fields is not None:
                kwargs["update_fields"].update(("cancelled_at", "cancel_reason"))

        super().save(*args, **kwargs)
        if not changed:
            return
        if self.status == "cancel":
            self.payments.filter(status="pending").update(
                status="cancelled", active=None, next_check=None, payment_url="",
            )
        self.status_history.create(
            old_status=previous, new_status=self.status, changed_by=actor,
            note=self.cancel_reason if self.status == "cancel" else self.admin_note,
        )
        if self.status in ("finish", "cancel", "returned"):
            for item in self.orderitem_set.order_by("product_id"):
                if self.status == "finish":
                    Product.objects.filter(pk=item.product_id).update(total_sold=F("total_sold") + item.quantity)
                elif item.stock_deducted:
                    restore_stock(item, self, actor)

    def __str__(self):
        return self.code
