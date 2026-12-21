from django.db import models
from django.urls import reverse

from mysite.slugs import SEOModel
from news.custom_field import CustomBooleanField
from news.define import (
    APP_VALUE_LAYOUT_CHOICES,
    APP_VALUE_LAYOUT_DEFAULT,
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_CATEGORY_SHOW,
)


class Category(SEOModel):
    reserved_slugs = ("tim-kiem",)

    description = models.CharField("Giới thiệu chuyên mục", max_length=255, blank=True)
    is_homepage = CustomBooleanField("Hiện ở trang chủ")
    layout = models.CharField(
        "Bố cục", max_length=10, choices=APP_VALUE_LAYOUT_CHOICES, default=APP_VALUE_LAYOUT_DEFAULT
    )
    status = models.CharField(
        "Trạng thái", max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField("Thứ tự", default=0)

    class Meta:
        verbose_name = verbose_name_plural = TABLE_CATEGORY_SHOW

    def get_absolute_url(self):
        return reverse("category", kwargs={"category_slug": self.slug})
