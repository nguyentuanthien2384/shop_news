"""Cấu hình triển khai cho máy chủ đã bật HTTPS."""

import os

from django.core.exceptions import ImproperlyConfigured

from .settings_base import *

DEBUG = False
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
}
if not SECRET_KEY.strip():
    raise ImproperlyConfigured("Hãy đặt DJANGO_SECRET_KEY riêng cho máy chủ.")
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Hãy khai báo tên miền cụ thể trong DJANGO_ALLOWED_HOSTS.")

# Only enable this behind a proxy that replaces the client's forwarding header.
if os.getenv("DJANGO_BEHIND_HTTPS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Bắt đầu với một giờ. Chỉ mở rộng khi đã kiểm tra HTTPS trên tên miền thật.
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "3600"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv("DJANGO_HSTS_INCLUDE_SUBDOMAINS") == "1"
SECURE_HSTS_PRELOAD = os.getenv("DJANGO_HSTS_PRELOAD") == "1"
