from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import models
from django.urls import reverse

from mysite.slugs import SlugModel
from news.define import (
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_FEED_SHOW,
)


class Feed(SlugModel):
    status = models.CharField(
        "Trạng thái", max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField("Thứ tự", default=0)
    link = models.CharField("Liên kết RSS", max_length=250)

    class Meta:
        verbose_name = verbose_name_plural = TABLE_FEED_SHOW

    def clean(self):
        super().clean()
        try:
            URLValidator(schemes=["http", "https"])(self.link)
        except ValidationError as error:
            raise ValidationError({"link": "Hãy nhập địa chỉ RSS bắt đầu bằng http hoặc https."}) from error

    def get_absolute_url(self):
        return reverse("feed", kwargs={"feed_slug": self.slug})
