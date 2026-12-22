from django.conf import settings
from django.db import models


class StockMovement(models.Model):
    RECEIVE = "receive"
    SALE = "sale"
    CANCEL = "cancel"
    RETURN = "return"
    ADJUST = "adjust"
    TYPES = (
        (RECEIVE, "Nhập hàng"), (SALE, "Đặt hàng"),
        (CANCEL, "Hủy đơn"), (RETURN, "Nhận lại hàng COD"), (ADJUST, "Kiểm kê"),
    )

    product = models.ForeignKey("shop.Product", on_delete=models.PROTECT, verbose_name="Sản phẩm")
    order = models.ForeignKey("shop.Order", on_delete=models.PROTECT, null=True, verbose_name="Đơn hàng")
    movement_type = models.CharField("Thao tác", max_length=12, choices=TYPES)
    quantity = models.IntegerField("Thay đổi")
    stock_before = models.PositiveIntegerField("Tồn trước", null=True)
    stock_after = models.PositiveIntegerField("Tồn sau")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, verbose_name="Người thực hiện"
    )
    note = models.CharField("Lý do", max_length=500, blank=True)
    created = models.DateTimeField("Thời gian", auto_now_add=True)

    class Meta:
        ordering = ("-pk",)
        verbose_name = verbose_name_plural = "Biến động tồn kho"

    def __str__(self):
        return f"{self.get_movement_type_display()} · {self.quantity:+d}"
