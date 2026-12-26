from django import forms
from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html

from .images import photo_info


def short_datetime(value):
    if not value:
        return "—"
    date = timezone.localtime(value)
    return format_html("{}<br><small>{}</small>", date.strftime("%d/%m/%Y"), date.strftime("%H:%M"))


def thumbnail(item, width=50, height=50):
    info = photo_info(item)
    return format_html(
        '<img class="stock-photo" src="{}" alt="{}" width="{}" height="{}" loading="lazy">',
        next(iter(info["sources"].values())), info["alt"], width, height,
    )


def image_preview(item):
    if not item or not item.pk:
        return "—"
    info = photo_info(item)
    img = format_html('<img class="admin-preview" src="{}" alt="{}">', info["url"], info["alt"])
    if getattr(item, "is_illustration", False):
        return format_html(
            '{}<p class="admin-preview-note">Ảnh minh họa · nên thay bằng ảnh thật trước khi mở bán.</p>', img
        )
    return img


class SlugForm(forms.ModelForm):
    slug = forms.CharField(
        label="Đường dẫn", required=False, max_length=100,
        help_text="Để trống để tạo từ tên. Đường dẫn được giữ nguyên sau lần lưu đầu tiên.",
    )

    def clean_slug(self):
        text = self.cleaned_data["slug"] or self.cleaned_data.get("name", "")
        return self._meta.model.new_slug(text)


class SlugAdmin(admin.ModelAdmin):
    form = SlugForm

    def get_readonly_fields(self, request, obj=None):
        return ("slug",) if obj else ()


class SEOAdmin(SlugAdmin):
    def get_fieldsets(self, request, obj=None):
        seo_fields = ("seo_title", "seo_description")
        fields = [name for name in self.get_fields(request, obj) if name not in seo_fields]
        if "image" in fields and "image_preview" in fields:
            fields.remove("image_preview")
            fields.insert(fields.index("image") + 1, "image_preview")
        return [
            (None, {"fields": fields}),
            ("Thông tin SEO", {"fields": seo_fields, "classes": ("collapse",)}),
        ]
