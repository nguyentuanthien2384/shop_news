from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_save


class ShopConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "shop"
    verbose_name = "Cửa hàng"

    def ready(self):
        from mysite.public_cache import CATEGORIES, STORE, invalidate_on_change
        from .models import Category, SiteSettings
        from .send_mail import notify_password_changed

        post_save.connect(notify_password_changed, sender=settings.AUTH_USER_MODEL)
        invalidate_on_change(Category, CATEGORIES)
        invalidate_on_change(SiteSettings, STORE)
