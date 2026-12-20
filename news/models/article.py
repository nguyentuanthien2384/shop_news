from django.db import models
from django.urls import reverse
from django.utils import timezone
from tinymce.models import HTMLField

from mysite.slugs import SlugModel
from news.custom_field import CustomBooleanField
from news.define import (
    APP_VALUE_STATUS_ACTIVE,
    APP_VALUE_STATUS_CHOICES,
    APP_VALUE_STATUS_DEFAULT,
    TABLE_ARTICLE_SHOW,
)
from news.helpers import get_file_path

from .category import Category


class Article(SlugModel):
    status = models.CharField(
        max_length=10, choices=APP_VALUE_STATUS_CHOICES, default=APP_VALUE_STATUS_DEFAULT
    )
    ordering = models.IntegerField(default=0)
    special = CustomBooleanField()
    publish_date = models.DateTimeField()
    content = HTMLField()
    image = models.ImageField(upload_to=get_file_path)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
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
        verbose_name_plural = TABLE_ARTICLE_SHOW

    def get_absolute_url(self):
        return reverse("article", kwargs={"category_slug": self.category.slug, "article_slug": self.slug})
