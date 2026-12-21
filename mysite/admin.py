from django import forms
from django.contrib import admin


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
        return [
            (None, {"fields": fields}),
            ("Thông tin SEO", {"fields": seo_fields, "classes": ("collapse",)}),
        ]
