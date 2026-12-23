from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse


def local_payment_host(get_response):
    """Dùng cùng tên miền cho giỏ hàng và URL quay về từ cổng thanh toán."""
    base = settings.PAYMENT_BASE_URL
    port = base.rsplit(":", 1)[1]
    aliases = {f"127.0.0.1:{port}", f"[::1]:{port}", f"shopnews-django.localhost:{port}"}

    def middleware(request):
        if request.method in ("GET", "HEAD") and request.get_host().lower() in aliases:
            return redirect(base + request.get_full_path())
        return get_response(request)

    return middleware


def moved(request, url):
    """Giữ bộ lọc, phân trang và nội dung biểu mẫu từ các liên kết cũ."""
    query = request.META.get("QUERY_STRING")
    if query:
        url += "?" + query
    return redirect(url, permanent=True, preserve_request=request.method not in ("GET", "HEAD"))


def old_page(request, target, **kwargs):
    return moved(request, reverse(target, kwargs=kwargs))
