from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.urls import reverse

from news.define import (
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_FEED_SHOW,
)


class Feed(models.Model):
    name = models.CharField(unique=True, max_length=100)
    slug = models.SlugField(unique=True, max_length=100)
    status = models.CharField(
        max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField(default=0)
    link = models.CharField(max_length=250)

    class Meta:
        verbose_name_plural = TABLE_FEED_SHOW

    def clean(self):
        super().clean()
        try:
            URLValidator(schemes=["http", "https"])(self.link)
        except ValidationError as error:
            raise ValidationError({"link": "Hãy nhập địa chỉ RSS bắt đầu bằng http hoặc https."}) from error

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("feed", kwargs={"feed_slug": self.slug})
