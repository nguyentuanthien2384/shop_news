from django.apps import AppConfig


class NewsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "news"
    verbose_name = "Cẩm nang"

    def ready(self):
        from mysite.public_cache import RECENT, TOPICS, invalidate_on_change
        from .models import Article, Category

        invalidate_on_change(Article, TOPICS, RECENT)
        invalidate_on_change(Category, TOPICS, RECENT)
