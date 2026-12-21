from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F
from django.utils.timezone import now

from shop.define import (
    APP_VALUE_STATUS_ORDER_CHOICES,
    APP_VALUE_STATUS_ORDER_DEFAULT,
    TABLE_ORDER_SHOW,
)

from .product import Product


class Order(models.Model):
    COD = "cod"
    PAYMENT_METHODS = ((COD, "Thanh toán khi nhận hàng (COD)"),)

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    code = models.CharField(max_length=10, unique=True)
    checkout_token = models.UUIDField(null=True, unique=True, editable=False)
    email = models.EmailField()
    name = models.CharField(max_length=100)
    address = models.TextField()
    phone = models.CharField(max_length=20)
    note = models.CharField("Ghi chú", max_length=500, blank=True)
    # Các đơn trước khi áp dụng chính sách giao hàng không có dữ liệu này.
    payment_method = models.CharField("Thanh toán", max_length=12, choices=PAYMENT_METHODS, blank=True)
    shipping_fee = models.DecimalField("Phí vận chuyển", max_digits=15, decimal_places=0, null=True)
    quantity = models.IntegerField(default=0)
    coupon_code = models.CharField(max_length=32, blank=True)
    discount = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    status = models.CharField(
        "Trạng thái", max_length=20,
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
    def after_discount(self):
        return self.total - (self.shipping_fee or 0)

    @property
    def subtotal(self):
        return self.after_discount + self.discount

    @property
    def status_label(self):
        return self.get_status_display()

    def check_transition(self, previous):
        if previous == self.status:
            return
        if previous == "cancel":
            raise ValidationError("Đơn đã hủy không thể mở lại.")
        if previous in ("delivery", "finish") and self.status in ("order", "confirm"):
            raise ValidationError("Đơn đã giao cho bên vận chuyển không thể quay về bước xác nhận.")
        if self.status == "cancel" and previous not in ("order", "confirm"):
            raise ValidationError("Chỉ có thể hủy đơn đang chờ xác nhận hoặc đã xác nhận.")

    def clean(self):
        super().clean()
        if self.pk and not self._state.adding:
            previous = Order.objects.values_list("status", flat=True).get(pk=self.pk)
            self.check_transition(previous)

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if self._state.adding or (fields is not None and "status" not in fields):
            return super().save(*args, **kwargs)

        with transaction.atomic():
            previous = Order.objects.select_for_update().get(pk=self.pk).status
            self.check_transition(previous)
            super().save(*args, **kwargs)
            if previous == self.status:
                return
            delta = int(self.status == "finish") - int(previous == "finish")
            if not delta and self.status != "cancel":
                return
            for item in self.orderitem_set.order_by("product_id"):
                product = Product.objects.filter(pk=item.product_id)
                if self.status == "cancel" and item.stock_deducted:
                    product.filter(stock__isnull=False).update(stock=F("stock") + item.quantity)
                elif delta:
                    product.update(total_sold=F("total_sold") + delta * item.quantity)

    def __str__(self):
        return self.name
