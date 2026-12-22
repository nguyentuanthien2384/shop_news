"""Giữ tương thích với lệnh cũ, dùng chung cửa hàng mặc định trên localhost."""

from .settings_development import *

if not LOCAL_PAYMENT_SANDBOX:
    raise ImproperlyConfigured("Hãy cấu hình .env.sandbox cho cửa hàng trên localhost.")
