from django.contrib import admin
from django.db import models

from mysite.admin import SlugAdmin
from mysite.forms import AdminImageField

from .define import ADMIN_HEADER_NAME, ADMIN_SRC_CSS, ADMIN_SRC_JS
from .models import Article, Category, Feed


class CategoryAdmin(SlugAdmin):
    list_display = ("name", "status", "is_homepage", "layout", "ordering")
    list_filter = ["is_homepage", "status", "layout"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS


class ArticleAdmin(SlugAdmin):
    filter_horizontal = ("products",)
    formfield_overrides = {models.ImageField: {"form_class": AdminImageField}}
    list_display = ("name", "category", "status", "ordering", "special")
    list_filter = ["status", "special", "category"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS
        css = ADMIN_SRC_CSS


class FeedAdmin(SlugAdmin):
    list_display = ("name", "status", "ordering")
    list_filter = ["status"]
    search_fields = ["name"]

    class Media:
        js = ADMIN_SRC_JS


admin.site.register(Category, CategoryAdmin)
admin.site.register(Article, ArticleAdmin)
admin.site.register(Feed, FeedAdmin)

admin.site.site_header = ADMIN_HEADER_NAME
