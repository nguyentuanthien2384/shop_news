"""Giới hạn tần suất gọn nhẹ cho các biểu mẫu công khai bằng cache của Django."""

from hashlib import sha256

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


def email_rate_limited(request, scope, email, *, limit=5):
    """Giới hạn theo IP trong 10 phút và cách nhau 1 phút cho cùng địa chỉ."""
    if is_rate_limited(request, scope, limit=limit, window=600):
        return True
    if not getattr(settings, "PUBLIC_FORM_RATE_LIMIT", True):
        return False
    address = sha256(email.casefold().encode()).hexdigest()
    return not cache.add(f"shop:mail:{scope}:{address}", 1, timeout=60)

