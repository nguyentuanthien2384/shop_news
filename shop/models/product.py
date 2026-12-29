from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.urls import reverse
from tinymce.models import HTMLField

from mysite.images import ImagePage
from shop.custom_field import CustomBooleanField
from shop.define import (
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    MAX_QUANTITY,
    TABLE_PRODUCT_SHOW,
)

from .category import Category
from .planting_method import PlantingMethod
from .site_settings import SiteSettings


class Supplier(models.Model):
    name = models.CharField("Tên nhà cung cấp", max_length=120, unique=True)
    phone = models.CharField("Điện thoại", max_length=20, blank=True)
    address = models.CharField("Địa chỉ", max_length=250, blank=True)
    note = models.TextField("Ghi chú", blank=True)

    class Meta:
        verbose_name = verbose_name_plural = "Nhà cung cấp"

    def __str__(self):
        return self.name


class Product(ImagePage):
    status = models.CharField(
        "Trạng thái", max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField("Thứ tự", default=0)
    special = CustomBooleanField("Nổi bật")
    price = models.DecimalField("Giá niêm yết", max_digits=10, decimal_places=0)
    price_sale = models.DecimalField("Giá khuyến mãi", max_digits=10, decimal_places=0, null=True, blank=True)
    price_real = models.DecimalField("Giá bán", max_digits=10, decimal_places=0, editable=False)
    stock = models.PositiveIntegerField(
        "Tồn kho", null=True, blank=True, help_text="Để trống nếu chưa theo dõi tồn kho. Nhập 0 khi hết hàng."
    )
    light = models.CharField("Ánh sáng", max_length=100, blank=True)
    watering = models.CharField("Lượng nước và cách tưới", max_length=160, blank=True)
    difficulty = models.CharField("Độ khó", max_length=10, blank=True, choices=(
        ("easy", "Dễ chăm"), ("medium", "Trung bình"), ("hard", "Cần kinh nghiệm"),
    ))
    care_days = models.PositiveSmallIntegerField(
        "Nhắc chăm cây sau (ngày)", blank=True, null=True, validators=[MinValueValidator(1)],
        help_text="Nhắc một lần sau khi giao nếu khách đăng ký. Để trống nếu không cần nhắc.",
    )
    variant_group = models.CharField(
        "Nhóm biến thể", max_length=80, blank=True, db_index=True,
        help_text="Dùng cùng tên nhóm cho các kích thước, loại chậu của một cây. Mỗi sản phẩm có giá và tồn riêng.",
    )
    size = models.CharField("Kích thước", max_length=80, blank=True)
    pot = models.CharField("Loại chậu", max_length=80, blank=True)
    health = models.CharField("Sức khỏe cây", max_length=12, blank=True, choices=(
        ("healthy", "Khỏe mạnh"), ("care", "Cần chăm sóc"), ("damaged", "Hư hỏng"),
    ))
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True, verbose_name="Nhà cung cấp")
    cost_price = models.DecimalField("Giá nhập mỗi cây", max_digits=10, decimal_places=0, blank=True, null=True,
                                     validators=[MinValueValidator(0)])
    total_sold = models.IntegerField("Đã bán", default=0, editable=False)
    summary = models.TextField("Mô tả ngắn")
    content = HTMLField("Nội dung")
    category = models.ForeignKey(Category, verbose_name="Danh mục", on_delete=models.CASCADE)
    planting_methods = models.ManyToManyField(PlantingMethod, verbose_name="Phương pháp trồng")

    class Meta:
        permissions = [("manage_stock", "Nhập hàng và kiểm kê")]
        indexes = [
            models.Index(fields=["status", "-price_real", "id"], name="shop_product_price_idx"),
        ]
        verbose_name = verbose_name_plural = TABLE_PRODUCT_SHOW

    def get_absolute_url(self):
        return reverse("shop:product", kwargs={"product_slug": self.slug})

    @property
    def variant_label(self):
        return " · ".join(filter(None, (self.size, self.pot)))

    @property
    def low_stock(self):
        return self.stock is not None and 0 < self.stock <= SiteSettings.cached().low_stock_threshold

    @property
    def quantity_limit(self):
        return MAX_QUANTITY if self.stock is None else min(self.stock, MAX_QUANTITY)

    def clean(self):
        super().clean()
        if self.health in ("care", "damaged") and self.status != APP_VALUE_STATUS_DEFAULT:
            raise ValidationError({"status": "Chuyển cây cần chăm sóc hoặc hư hỏng về bản nháp trước khi lưu."})
        if self.price is not None and self.price <= 0:
            raise ValidationError({"price": "Giá sản phẩm phải lớn hơn 0."})
        if self.price_sale is not None and self.price is not None:
            if not 0 < self.price_sale < self.price:
                raise ValidationError({"price_sale": "Giá khuyến mãi phải lớn hơn 0 và thấp hơn giá gốc."})

    def save(self, *args, **kwargs):
        if self.price_sale:
            self.price_real = self.price_sale
        else:
            self.price_real = self.price

        super().save(*args, **kwargs)
