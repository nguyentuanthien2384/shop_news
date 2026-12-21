import re
from unicodedata import normalize

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify


class SlugModel(models.Model):
    """Tên và đường dẫn dùng chung cho sản phẩm, bài viết và danh mục."""

    name = models.CharField("Tên", unique=True, max_length=100)
    slug = models.SlugField("Đường dẫn", unique=True, max_length=100)
    reserved_slugs = ()

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

    @classmethod
    def new_slug(cls, text):
        text = normalize("NFC", text).lower().replace("đ", "d")
        limit = cls._meta.get_field("slug").max_length
        base = slugify(re.sub(r"[\W_]+", "-", text))[:limit].rstrip("-")
        if not base:
            raise ValidationError("Đường dẫn cần ít nhất một chữ cái hoặc chữ số.")

        candidate = base
        number = 2
        while candidate in cls.reserved_slugs or cls.objects.filter(slug=candidate).exists():
            suffix = f"-{number}"
            candidate = base[:limit - len(suffix)].rstrip("-") + suffix
            number += 1
        return candidate

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.slug = self.new_slug(self.slug or self.name)
        super().save(*args, **kwargs)


class SEOModel(SlugModel):
    seo_title = models.CharField(
        "Tiêu đề SEO", max_length=120, blank=True,
        help_text="Để trống để dùng tên hiện tại. Hệ thống tự thêm tên cửa hàng.",
    )
    seo_description = models.CharField(
        "Mô tả SEO", max_length=255, blank=True,
        help_text="Viết một đoạn ngắn giới thiệu trang hoặc để trống để tạo từ nội dung.",
    )

    class Meta:
        abstract = True
