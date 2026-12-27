from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, URLValidator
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
    promo_text = models.CharField(
        "Thông báo ưu đãi đầu trang",
        max_length=140,
        blank=True,
        default="",
        help_text="Để trống để hiển thị chính sách miễn phí giao hàng mặc định.",
    )
    facebook_url = models.URLField(
        "Trang Facebook",
        max_length=250,
        blank=True,
        default="",
        help_text="Ví dụ: https://www.facebook.com/ten-cua-hang",
    )
    zalo_url = models.URLField(
        "Liên kết Zalo",
        max_length=250,
        blank=True,
        default="",
        help_text="Ví dụ: https://zalo.me/02800006868",
    )
    tiktok_url = models.URLField(
        "Kênh TikTok",
        max_length=250,
        blank=True,
        default="",
        help_text="Ví dụ: https://www.tiktok.com/@ten-cua-hang",
    )

    class Meta:
        verbose_name = verbose_name_plural = "Thông tin cửa hàng"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        validator = URLValidator(schemes=["http", "https"])
        errors = {}
        for field in ("facebook_url", "zalo_url", "tiktok_url"):
            value = (getattr(self, field) or "").strip()
            setattr(self, field, value)
            if value:
                try:
                    validator(value)
                except ValidationError:
                    errors[field] = "Liên kết phải bắt đầu bằng http:// hoặc https://."
        if errors:
            raise ValidationError(errors)

    @property
    def social_links(self):
        return [url for url in (self.facebook_url, self.zalo_url, self.tiktok_url) if url]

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
