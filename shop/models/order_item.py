from django.db import models

from .order import Order
from .product import Product


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    product_name = models.CharField("Sản phẩm khi đặt", max_length=100, blank=True)
    quantity = models.IntegerField("Số lượng")
    stock_deducted = models.BooleanField(default=False, editable=False)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    total = models.DecimalField(max_digits=15, decimal_places=0)

    class Meta:
        verbose_name = verbose_name_plural = "Chi tiết đơn hàng"

    @property
    def display_name(self):
        return self.product_name or self.product.name

    def __str__(self):
        return self.display_name
