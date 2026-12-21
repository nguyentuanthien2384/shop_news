from django.db import models

from shop.define import (
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_PLANTING_METHOD_SHOW,
)


class PlantingMethod(models.Model):
    name = models.CharField("Tên", unique=True, max_length=100)
    status = models.CharField(
        "Trạng thái", max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField("Thứ tự", default=0)

    class Meta:
        verbose_name = verbose_name_plural = TABLE_PLANTING_METHOD_SHOW

    def __str__(self):
        return self.name
