from django.db import models
from django.urls import reverse

from news.custom_field import CustomBooleanField
from news.define import (
    APP_VALUE_LAYOUT_CHOICES,
    APP_VALUE_LAYOUT_DEFAULT,
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_CATEGORY_SHOW,
)


class Category(models.Model):
    name = models.CharField(unique=True, max_length=100)
    slug = models.SlugField(unique=True, max_length=100)
    is_homepage = CustomBooleanField()
    layout = models.CharField(
        max_length=10, choices=APP_VALUE_LAYOUT_CHOICES, default=APP_VALUE_LAYOUT_DEFAULT
    )
    status = models.CharField(
        max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField(default=0)

    class Meta:
        verbose_name_plural = TABLE_CATEGORY_SHOW

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("category", kwargs={"category_slug": self.slug})
