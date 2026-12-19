"""Chạy thử trên máy cá nhân."""

from django.core.management.utils import get_random_secret_key

from .settings_base import *

DEBUG = True
ALLOWED_HOSTS = ALLOWED_HOSTS or ["127.0.0.1", "localhost", "[::1]"]

if not SECRET_KEY:
    key_file = BASE_DIR / ".local-key"
    if not key_file.exists():
        key_file.write_text(get_random_secret_key(), encoding="utf-8")
        key_file.chmod(0o600)
    SECRET_KEY = key_file.read_text(encoding="utf-8").strip()
