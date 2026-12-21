"""Chạy thử trên máy cá nhân."""

import mimetypes
import os
import sys

from django.core.management.utils import get_random_secret_key

from .settings_base import *

DEBUG = True
# Một số máy Windows chưa có kiểu MIME cho ảnh WebP khi dùng runserver.
mimetypes.add_type("image/webp", ".webp")

# Hai máy chủ cùng tên miền nhưng khác cổng vẫn dùng chung cookie của trình duyệt.
SESSION_COOKIE_NAME = os.getenv("DJANGO_SESSION_COOKIE_NAME", "sessionid")
CSRF_COOKIE_NAME = os.getenv("DJANGO_CSRF_COOKIE_NAME", "csrftoken")
ALLOWED_HOSTS = ALLOWED_HOSTS or ["127.0.0.1", "localhost", "[::1]"]

if not SECRET_KEY:
    key_file = DATA_DIR / ".local-key"
    if not key_file.exists():
        key_file.write_text(get_random_secret_key(), encoding="utf-8")
        key_file.chmod(0o600)
    SECRET_KEY = key_file.read_text(encoding="utf-8").strip()

if os.getenv("DJANGO_DEBUG_TOOLBAR") == "1" and "test" not in sys.argv:
    INSTALLED_APPS = [*INSTALLED_APPS, "debug_toolbar"]
    MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware", *MIDDLEWARE]
    INTERNAL_IPS = ["127.0.0.1", "::1"]
