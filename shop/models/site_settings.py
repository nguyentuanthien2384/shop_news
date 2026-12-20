from django.conf import settings
from django.db import models
from django.templatetags.static import static


class SiteSettings(models.Model):
    name = models.CharField("Tên cửa hàng", max_length=50, default="Hiên Lá")
    logo = models.ImageField("Logo", upload_to="shop/images/logo/", blank=True)
    phone = models.CharField("Hotline", max_length=20, default="028 0000 6868")
    email = models.EmailField("Email liên hệ", blank=True, default=settings.DEMO_CONTACT_EMAIL)
    address = models.CharField(
        "Địa chỉ", max_length=250,
        default="Đường Thảo Điền, phường An Khánh, TP. Hồ Chí Minh",
    )
    hours = models.CharField("Giờ mở cửa", max_length=120, blank=True, default="08:00–18:00 hằng ngày")

    class Meta:
        verbose_name = verbose_name_plural = "Thông tin cửa hàng"

    def __str__(self):
        return self.name

    @property
    def logo_url(self):
        return self.logo.url if self.logo else static("ui/hien-la.svg")

    @classmethod
    def current(cls):
        return cls.objects.first() or cls()
