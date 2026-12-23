"""Chạy thử trên máy cá nhân."""

import mimetypes
import os
import sys

from django.core.management.utils import get_random_secret_key
from dotenv import dotenv_values

from .settings_base import *

DEBUG = True
# Một số máy Windows chưa có kiểu MIME cho ảnh WebP khi dùng runserver.
mimetypes.add_type("image/webp", ".webp")

SESSION_COOKIE_NAME = os.getenv("DJANGO_SESSION_COOKIE_NAME", "sessionid")
CSRF_COOKIE_NAME = os.getenv("DJANGO_CSRF_COOKIE_NAME", "csrftoken")
ALLOWED_HOSTS = ALLOWED_HOSTS or ["127.0.0.1", "localhost", "[::1]"]

# Chỉ bổ sung thanh toán vào cửa hàng hiện tại. Giữ nguyên dữ liệu và phiên đăng nhập.
_sandbox = BASE_DIR / ".env.sandbox"
if (DEVELOPMENT and "test" not in sys.argv and PAYMENT_MODE in ("", "sandbox")
        and not PAYMENT_BASE_URL and _sandbox.is_file()):
    LOCAL_PAYMENT_SANDBOX = True
    PAYMENT_MODE = "sandbox"
    # Tên miền riêng của cửa hàng thử. IPN vẫn dùng địa chỉ HTTPS công khai.
    ALLOWED_HOSTS = [*ALLOWED_HOSTS, "shopnews-django.localhost"]
    if DB_ENGINE == "sqlite":
        # Đặt đơn, truy vấn trạng thái và nhận kết quả có thể ghi cùng lúc.
        # Xin quyền ghi ngay khi vào atomic, trước khi đọc đơn để cập nhật.
        DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE"}
    PAYMENT_BASE_URL = f"http://localhost:{int(os.getenv('SHOPNEWS_PORT', '8000'))}"
    VNPAY_URL = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    VNPAY_QUERY_URL = "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
    ZALOPAY_DOMAIN = "https://sb-openapi.zalopay.vn"
    _keys = dotenv_values(_sandbox, interpolate=False)
    for _name in (
        "VNPAY_TMN_CODE", "VNPAY_SECRET_KEY", "ZALOPAY_APPID", "ZALOPAY_KEY1", "ZALOPAY_KEY2",
        "SEPAY_API_KEY", "SEPAY_BANK_ID", "SEPAY_ACCOUNT_NUMBER", "SEPAY_ACCOUNT_NAME", "SEPAY_VIRTUAL_ACCOUNT",
    ):
        globals()[_name] = (_keys.get(_name) or "").strip()
    del _keys
    SEPAY_CLI = BASE_DIR / ".sandbox" / "bin" / ("sepay.exe" if os.name == "nt" else "sepay")
    SEPAY_CONFIG_DIR = BASE_DIR / ".sandbox" / "sepay-config"
    MIDDLEWARE = ["mysite.redirects.local_payment_host", *MIDDLEWARE]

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
