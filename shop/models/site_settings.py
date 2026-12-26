from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.templatetags.static import static

from shop.define import DELIVERY_DAYS, FREE_SHIPPING_FROM, LOW_STOCK_THRESHOLD, SHIPPING_FEE


class SiteSettings(models.Model):
    name = models.CharField("Tên cửa hàng", max_length=50, default="Nopiko")
    logo = models.ImageField("Logo", upload_to="shop/images/logo/", blank=True)
    phone = models.CharField("Hotline", max_length=20, default="028 0000 6868")
    email = models.EmailField("Email liên hệ", blank=True, default=settings.DEMO_CONTACT_EMAIL)
    address = models.CharField(
        "Địa chỉ", max_length=250,
        default="Đường Thảo Điền, phường An Khánh, TP. Hồ Chí Minh",
    )
    hours = models.CharField("Giờ mở cửa", max_length=120, blank=True, default="08:00–18:00 hằng ngày")
    shipping_fee = models.PositiveIntegerField(
        "Phí vận chuyển mặc định",
        default=SHIPPING_FEE,
        help_text="Áp dụng khi tiền hàng sau giảm dưới mức miễn phí vận chuyển (đồng).",
    )
    free_shipping_from = models.PositiveIntegerField(
        "Miễn phí vận chuyển từ",
        default=FREE_SHIPPING_FROM,
        help_text="Nhập 0 để miễn phí giao hàng cho mọi đơn (đồng).",
    )
    delivery_days = models.PositiveSmallIntegerField(
        "Số ngày giao dự kiến",
        default=DELIVERY_DAYS,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )
    low_stock_threshold = models.PositiveSmallIntegerField(
        "Ngưỡng cảnh báo sắp hết hàng",
        default=LOW_STOCK_THRESHOLD,
        validators=[MinValueValidator(1), MaxValueValidator(999)],
    )

    class Meta:
        verbose_name = verbose_name_plural = "Thông tin cửa hàng"

    def __str__(self):
        return self.name

    @property
    def logo_url(self):
        return self.logo.url if self.logo else static("ui/nopiko.svg")

    @classmethod
    def current(cls):
        return cls.objects.first() or cls()

    @classmethod
    def cached(cls):
        from mysite.public_cache import STORE, public_data

        return public_data(STORE, cls.current, 1800)

    @classmethod
    def for_request(cls, request):
        if not hasattr(request, "_site_settings"):
            request._site_settings = cls.cached()
        return request._site_settings
