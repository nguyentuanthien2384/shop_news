from django.conf import settings
from django.db import models


class CustomerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="Tài khoản", on_delete=models.CASCADE, related_name="customer_profile"
    )
    name = models.CharField("Họ tên", max_length=100, blank=True)
    phone = models.CharField("Điện thoại", max_length=20, blank=True)
    address = models.TextField("Địa chỉ", blank=True)

    note = models.TextField("Ghi chú chăm sóc nội bộ", max_length=1000, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Hồ sơ khách hàng"

    def __str__(self):
        return self.user.get_username()
