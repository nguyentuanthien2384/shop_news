from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone


class StockMovement(models.Model):
    RECEIVE = "receive"
    SALE = "sale"
    CANCEL = "cancel"
    RETURN = "return"
    AFTER_SALE = "after_sale"
    ADJUST = "adjust"
    TYPES = (
        (RECEIVE, "Nhập hàng"), (SALE, "Đặt hàng"),
        (CANCEL, "Hủy đơn"), (RETURN, "Nhận lại hàng giao thất bại"), (AFTER_SALE, "Đổi trả sau giao"), (ADJUST, "Kiểm kê"),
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


class StockInspection(models.Model):
    item = models.OneToOneField("shop.OrderItem", on_delete=models.PROTECT, verbose_name="Dòng hàng")
    good = models.PositiveIntegerField("Bán lại được", default=0)
    care = models.PositiveIntegerField("Cần chăm sóc", default=0)
    damaged = models.PositiveIntegerField("Hư hỏng", default=0)
    checked_at = models.DateTimeField("Đã kiểm tra lúc", null=True, editable=False)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                   editable=False, verbose_name="Người kiểm tra")

    class Meta:
        verbose_name = verbose_name_plural = "Kiểm tra kiện hoàn"
        default_permissions = ()

    def __str__(self):
        return f"{self.item.order.code} · {self.item.display_name}"

    def clean(self):
        super().clean()
        if self.pk and None not in (self.good, self.care, self.damaged):
            if self.good + self.care + self.damaged != self.item.quantity:
                raise ValidationError(f"Cần phân loại đủ {self.item.quantity} cây.")
            self.check_stock(self.item.product.stock)

    def check_stock(self, stock):
        if self.good:
            if stock is None:
                raise ValidationError("Cần kiểm kê tồn kho trước.")
            if stock + self.good > 2147483647:
                raise ValidationError("Tồn kho sau khi nhận lại vượt giới hạn.")

    @transaction.atomic
    def complete(self, actor):
        from .product import Product

        locked = StockInspection.objects.select_for_update().get(pk=self.pk)
        if locked.checked_at or locked.item_id != self.item_id:
            raise ValidationError("Kiện đã được xử lý.")
        self.full_clean()
        order = self.item.order
        if (not self.item.stock_deducted or order.is_test or not order.hold_return_stock
                or order.status not in ("returned", "paid_return")):
            raise ValidationError("Đơn không thuộc danh sách chờ kiểm tra.")
        if self.good:
            product = Product.objects.select_for_update().get(pk=self.item.product_id)
            self.check_stock(product.stock)
            StockMovement.objects.create(
                order=order, product=product, movement_type=StockMovement.RETURN, quantity=self.good,
                stock_before=product.stock, stock_after=product.stock + self.good, created_by=actor,
                note=f"Nhập sau kiểm tra kiện hoàn #{self.pk}",
            )
            Product.objects.filter(pk=product.pk).update(stock=product.stock + self.good)
        self.checked_by, self.checked_at = actor, timezone.now()
        self.save(update_fields=["good", "care", "damaged", "checked_at", "checked_by"])
