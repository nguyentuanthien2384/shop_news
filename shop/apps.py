from django.apps import AppConfig


class ShopConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "shop"
    verbose_name = "Cửa hàng"

    def ready(self):
        from mysite.public_cache import CATEGORIES, STORE, invalidate_on_change
        from .models import Category, SiteSettings

        invalidate_on_change(Category, CATEGORIES)
        invalidate_on_change(SiteSettings, STORE)
