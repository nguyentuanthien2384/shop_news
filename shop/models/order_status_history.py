from django.conf import settings
from django.db import models

from shop.define import APP_VALUE_STATUS_ORDER_CHOICES


class OrderStatusHistory(models.Model):
    order = models.ForeignKey("shop.Order", on_delete=models.CASCADE, related_name="status_history")
    old_status = models.CharField("Từ trạng thái", max_length=20, choices=APP_VALUE_STATUS_ORDER_CHOICES, blank=True)
    new_status = models.CharField("Sang trạng thái", max_length=20, choices=APP_VALUE_STATUS_ORDER_CHOICES)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    note = models.CharField("Ghi chú", max_length=500, blank=True)
    created = models.DateTimeField("Thời gian", auto_now_add=True)

    class Meta:
        ordering = ("-pk",)
        verbose_name = verbose_name_plural = "Lịch sử trạng thái"

    def __str__(self):
        return self.get_new_status_display()
