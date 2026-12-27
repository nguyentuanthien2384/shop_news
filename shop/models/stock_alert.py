from django.db import models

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

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

