"""Cache dữ liệu công khai dùng chung giữa các trang, không lưu HTML hoặc phiên."""

from django.core.cache import cache
from django.db import connection, transaction
from django.db.models.signals import post_delete, post_save
from django.utils import timezone


STORE = "shop:store"
CATEGORIES = "shop:menu"
TOPICS = "news:menu"
RECENT = "news:recent"


def public_data(key, load, seconds=900):
    # Không chia sẻ dữ liệu chưa commit, kể cả khi giao dịch bị hủy.
    if connection.in_atomic_block:
        return load()
    data = cache.get(key)
    if data is not None:
        return data

    upcoming = None
    if key in (TOPICS, RECENT):
        from news.define import APP_VALUE_STATUS_ACTIVE
        from news.models import Article

        # Số bài và danh sách mới nhất phải đổi ngay khi đến giờ đăng.
        upcoming = Article.objects.filter(
            status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE,
            publish_date__gt=timezone.now(),
        ).order_by("publish_date").values_list("publish_date", flat=True).first()
    data = load()
    if upcoming:
        seconds = min(seconds, (upcoming - timezone.now()).total_seconds())
    if seconds > 0:
        cache.set(key, data, seconds)
    return data


def invalidate_on_change(model, *keys):
    def invalidate(sender, using, **kwargs):
        transaction.on_commit(lambda: cache.delete_many(keys), using=using)

    for signal in (post_save, post_delete):
        signal.connect(invalidate, sender=model, weak=False, dispatch_uid="clear_public_data")
