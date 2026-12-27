"""Giới hạn tần suất gọn nhẹ cho các biểu mẫu công khai bằng cache của Django."""

from django.conf import settings
from django.core.cache import cache

RATE_LIMIT_MESSAGE = "Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút."


def client_ip(request):
    if getattr(settings, "SECURE_PROXY_SSL_HEADER", None):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or "unknown"
    return request.META.get("REMOTE_ADDR") or "unknown"


def is_rate_limited(request, scope, limit, window):
    if not getattr(settings, "PUBLIC_FORM_RATE_LIMIT", True):
        return False
    key = f"shop:rl:{scope}:{client_ip(request)}"
    if cache.add(key, 1, timeout=window):
        return False
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window)
        return False
    return count > limit

