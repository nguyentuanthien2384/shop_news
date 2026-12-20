from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from tinymce.models import HTMLField

from shop.custom_field import CustomBooleanField
from shop.define import (
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    MAX_QUANTITY,
    TABLE_PRODUCT_SHOW,
)
from shop.helpers import get_file_path

from .category import Category
from .planting_method import PlantingMethod


class Product(models.Model):
    name = models.CharField(unique=True, max_length=100)
    slug = models.SlugField(unique=True, max_length=100)
    status = models.CharField(
        max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField(default=0)
    special = CustomBooleanField()
    price = models.DecimalField(max_digits=10, decimal_places=0)
    price_sale = models.DecimalField(max_digits=10, decimal_places=0, null=True, blank=True)
    price_real = models.DecimalField(max_digits=10, decimal_places=0, editable=False)
    stock = models.PositiveIntegerField(
        null=True, blank=True, help_text="Để trống nếu chưa theo dõi tồn kho. Nhập 0 khi hết hàng."
    )
    total_sold = models.IntegerField(default=0, editable=False)
    summary = models.TextField()
    content = HTMLField()
    image = models.ImageField(upload_to=get_file_path)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    planting_methods = models.ManyToManyField(PlantingMethod)

    class Meta:
        indexes = [
            models.Index(fields=["status", "-price_real", "id"], name="shop_product_price_idx"),
        ]
        verbose_name_plural = TABLE_PRODUCT_SHOW

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("shop:product", kwargs={"product_slug": self.slug, "product_id": self.id})

    @property
    def quantity_limit(self):
        return MAX_QUANTITY if self.stock is None else min(self.stock, MAX_QUANTITY)

    def clean(self):
        super().clean()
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
