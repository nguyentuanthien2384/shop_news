from django.conf import settings
from django.db import models
from django.utils.timezone import now

from shop.define import (
    APP_VALUE_STATUS_ORDER_CHOICES,
    APP_VALUE_STATUS_ORDER_DEFAULT,
    TABLE_ORDER_SHOW,
)


class Order(models.Model):
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    code = models.CharField(max_length=10, unique=True)
    email = models.EmailField()
    name = models.CharField(max_length=100)
    address = models.TextField()
    phone = models.CharField(max_length=20)
    quantity = models.IntegerField(default=0)
    coupon_code = models.CharField(max_length=32, blank=True)
    discount = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    status = models.CharField(
        max_length=20,
        choices=APP_VALUE_STATUS_ORDER_CHOICES,
        default=APP_VALUE_STATUS_ORDER_DEFAULT,
    )
    created = models.DateTimeField(default=now)

    class Meta:
        indexes = [
            models.Index(fields=["customer", "-created", "-id"], name="shop_order_history_idx"),
        ]
        verbose_name_plural = TABLE_ORDER_SHOW

    @property
    def subtotal(self):
        return self.total + self.discount

    @property
    def status_label(self):
        return {
            "order": "Chờ xác nhận",
            "confirm": "Đã xác nhận",
            "delivery": "Đang giao hàng",
            "finish": "Giao thành công",
        }.get(self.status, self.get_status_display())

    def __str__(self):
        return self.name
