from django.shortcuts import redirect
from django.urls import reverse


def moved(request, url):
    """Giữ bộ lọc, phân trang và nội dung biểu mẫu từ các liên kết cũ."""
    query = request.META.get("QUERY_STRING")
    if query:
        url += "?" + query
    return redirect(url, permanent=True, preserve_request=request.method not in ("GET", "HEAD"))


def old_page(request, target, **kwargs):
    return moved(request, reverse(target, kwargs=kwargs))
