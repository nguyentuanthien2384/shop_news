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
    PAYMENT_METHODS = ((COD, "Thanh toán khi nhận hàng (COD)"),)
    NEXT_STATUS = {
        "order": ("confirm", "cancel"),
        "confirm": ("delivery", "cancel"),
        "delivery": ("finish",),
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

    def check_transition(self, previous):
        if previous == self.status:
            return
        if previous == "cancel":
            raise ValidationError("Đơn đã hủy không thể mở lại.")
        if self.status not in self.NEXT_STATUS[previous]:
            if self.status == "cancel":
                raise ValidationError("Chỉ có thể hủy đơn đang chờ xác nhận hoặc đã xác nhận.")
            raise ValidationError("Hãy xử lý đơn theo đúng thứ tự xác nhận, giao hàng và hoàn tất.")
        if self.status == "cancel" and not self.cancel_reason.strip():
            raise ValidationError("Vui lòng nhập lý do hủy đơn.")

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
                "status", "completed_at", "cancelled_at", "cancel_reason"
            ).get(pk=self.pk)
            previous = saved.status
            self.check_transition(previous)
            # Một bản lưu cũ gửi lại cùng trạng thái không được xóa mốc đã chốt.
            self.completed_at = saved.completed_at
            self.cancelled_at = saved.cancelled_at
            if previous == "cancel":
                self.cancel_reason = saved.cancel_reason

        changed = previous != self.status
        if changed and self.status == "finish":
            self.completed_at = now()
            if fields is not None:
                kwargs["update_fields"].add("completed_at")
        if changed and self.status == "cancel":
            self.cancelled_at = now()
            if fields is not None:
                kwargs["update_fields"].update(("cancelled_at", "cancel_reason"))

        super().save(*args, **kwargs)
        if not changed:
            return
        self.status_history.create(
            old_status=previous, new_status=self.status, changed_by=actor,
            note=self.cancel_reason if self.status == "cancel" else self.admin_note,
        )
        if self.status in ("finish", "cancel"):
            for item in self.orderitem_set.order_by("product_id"):
                if self.status == "finish":
                    Product.objects.filter(pk=item.product_id).update(total_sold=F("total_sold") + item.quantity)
                elif item.stock_deducted:
                    restore_stock(item, self, actor)

    def __str__(self):
        return self.code
