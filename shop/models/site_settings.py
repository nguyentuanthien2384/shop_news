from django.db import models


class SiteSettings(models.Model):
    name = models.CharField("Tên cửa hàng", max_length=50, default="ZendVN")
    logo = models.ImageField("Logo", upload_to="shop/images/logo/", blank=True)
    phone = models.CharField("Hotline", max_length=20, default="0383 308 983")
    email = models.EmailField("Email liên hệ", default="training@zendvn.com")
    address = models.CharField(
        "Địa chỉ", max_length=250,
        default="Số 01, Khối A1, Tòa nhà Đạt Gia, 43 Cây Keo, Tam Phú, Thủ Đức, TP. Hồ Chí Minh",
    )
    hours = models.CharField("Giờ mở cửa", max_length=120, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Thông tin cửa hàng"

    def __str__(self):
        return self.name

    @classmethod
    def current(cls):
        return cls.objects.first() or cls()
