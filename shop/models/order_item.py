from django.db import models

from .order import Order
from .product import Product


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.IntegerField()
    stock_deducted = models.BooleanField(default=False, editable=False)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    total = models.DecimalField(max_digits=15, decimal_places=0)

    def __str__(self):
        return ""
