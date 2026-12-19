from django.db import models
from django.utils.timezone import now

from shop.define import (
    APP_VALUE_STATUS_ORDER_CHOICES,
    APP_VALUE_STATUS_ORDER_DEFAULT,
    TABLE_ORDER_SHOW,
)


class Order(models.Model):
    code = models.CharField(max_length=10, unique=True)
    email = models.EmailField()
    name = models.CharField(max_length=100)
    address = models.TextField()
    phone = models.CharField(max_length=20)
    quantity = models.IntegerField(default=0)
    total = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    status = models.CharField(
        max_length=20,
        choices=APP_VALUE_STATUS_ORDER_CHOICES,
        default=APP_VALUE_STATUS_ORDER_DEFAULT,
    )
    created = models.DateTimeField(default=now)

    class Meta:
        verbose_name_plural = TABLE_ORDER_SHOW

    def __str__(self):
        return self.name
