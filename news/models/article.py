from django.db import models
from django.urls import reverse
from django.utils import timezone
from tinymce.models import HTMLField

from mysite.images import ImagePage
from news.custom_field import CustomBooleanField
from news.define import (
    APP_VALUE_STATUS_ACTIVE,
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_ARTICLE_SHOW,
)

from .category import Category


class Article(ImagePage):
    status = models.CharField(
        "Trạng thái", max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField("Thứ tự", default=0)
    special = CustomBooleanField("Nổi bật")
    noteworthy = CustomBooleanField(
        "Đáng chú ý", default=False,
        help_text="Ưu tiên bài có thứ tự nhỏ hơn và chưa xuất hiện trong phần Nổi bật.",
    )
    publish_date = models.DateTimeField("Ngày xuất bản")
    content = HTMLField("Nội dung")
    category = models.ForeignKey(Category, verbose_name="Chuyên mục", on_delete=models.CASCADE)
    products = models.ManyToManyField(
        "shop.Product", related_name="articles", blank=True, verbose_name="Cây liên quan"
    )

    @classmethod
    def published(cls):
        return cls.objects.select_related("category").filter(
            status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE,
            publish_date__lte=timezone.now(),
        ).order_by("-publish_date", "-pk")

    class Meta:
        indexes = [
            models.Index(fields=["status", "-publish_date"], name="news_article_date_idx"),
        ]
        verbose_name = verbose_name_plural = TABLE_ARTICLE_SHOW

    def get_absolute_url(self):
        return reverse("article", kwargs={"category_slug": self.category.slug, "article_slug": self.slug})
