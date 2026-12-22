from django.db import models
from django.utils.timezone import now

from .order import Order


class PaymentAttempt(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Đang chờ"
        CONFIRMED = "confirmed", "Đã thanh toán"
        FAILED = "failed", "Không thành công"
        CANCELLED = "cancelled", "Đã hủy giao dịch"
        EXPIRED = "expired", "Phiên hết hạn, chưa xác nhận thanh toán"
        REVIEW = "review", "Cần đối soát"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments", verbose_name="Đơn hàng")
    reference = models.CharField("Mã thanh toán", max_length=40, unique=True)
    method = models.CharField("Phương thức", max_length=12, choices=Order.PAYMENT_METHODS)
    amount = models.DecimalField("Số tiền", max_digits=15, decimal_places=0)
    status = models.CharField("Trạng thái", max_length=12, choices=Status.choices, default=Status.PENDING)
    # True cho phiên hiện tại, NULL cho các phiên đã đóng (cả SQLite và MySQL).
    active = models.BooleanField(null=True, default=True)
    transaction_id = models.CharField("Mã giao dịch", max_length=36, null=True)
    payment_url = models.TextField(blank=True)
    created = models.DateTimeField("Khởi tạo", default=now)
    expires_at = models.DateTimeField("Hết hạn", null=True)
    next_check = models.DateTimeField(null=True, db_index=True)
    review_reason = models.CharField("Lý do đối soát", max_length=160, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Giao dịch thanh toán"
        constraints = [
            models.UniqueConstraint(fields=["order", "active"], name="one_active_payment"),
            models.UniqueConstraint(fields=["method", "transaction_id"], name="unique_gateway_transaction"),
        ]

    @classmethod
    def status_prefetch(cls):
        return models.Prefetch("payments", queryset=cls.objects.only("order_id", "status", "expires_at"))

    def __str__(self):
        return self.reference
