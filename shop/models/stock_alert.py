from django.db import models

from shop.define import APP_VALUE_STATUS_ACTIVE

from .product import Product


class StockAlert(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_alerts",
        verbose_name="Sản phẩm",
    )
    email = models.EmailField("Email nhận thông báo", max_length=254)
    notified = models.BooleanField("Đã báo khách", default=False)
    last_attempt = models.DateTimeField("Lần gửi gần nhất", null=True, editable=False)
    last_error = models.CharField("Lỗi gửi", blank=True, max_length=120, editable=False)
    created = models.DateTimeField("Ngày đăng ký", auto_now_add=True)

    class Meta:
        verbose_name = "Đăng ký báo có hàng"
        verbose_name_plural = "Danh sách chờ có hàng"
        ordering = ("notified", "-created", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("product", "email"),
                name="unique_stock_alert_per_product",
            ),
        ]

    def __str__(self):
        return f"{self.email} · {self.product.name}"

    @property
    def product_visible(self):
        return self.product.status == APP_VALUE_STATUS_ACTIVE and self.product.category.status == APP_VALUE_STATUS_ACTIVE

    @property
    def ready(self):
        return not self.notified and self.product_visible and self.product.stock != 0

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

