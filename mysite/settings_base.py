"""Cấu hình chung cho cửa hàng và tin tức."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", interpolate=False)
LOCAL_PAYMENT_SANDBOX = False

DATA_DIR = Path(os.getenv("DJANGO_DATA_DIR") or BASE_DIR)
DEVELOPMENT = os.getenv("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
ALLOWED_HOSTS = [
    host.strip() for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",") if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sitemaps",
    "django.contrib.messages",
    "news.apps.NewsConfig",
    # Django ưu tiên lệnh runserver của shop khi shop đứng trước staticfiles.
    "shop.apps.ShopConfig",
    "django.contrib.staticfiles",
    "tinymce",
    "django_cleanup.apps.CleanupConfig",
    "django.contrib.humanize",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "mysite.navigation.vary_navigation",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "mysite.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "news.my_context.items_category_sidebar_menu",
                "shop.my_context.items_category_menu",
                "shop.my_context.item_cart_info",
            ],
        },
    },
]

WSGI_APPLICATION = "mysite.wsgi.application"


MAIL_MODE = os.getenv("MAIL_MODE", "console")
if MAIL_MODE not in {"console", "smtp"}:
    raise ImproperlyConfigured("MAIL_MODE phải là console hoặc smtp.")
EMAIL_BACKEND = f"django.core.mail.backends.{MAIL_MODE}.EmailBackend"
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "1") == "1"
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
DEMO_CONTACT_EMAIL = "chao@nopiko.example"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL") or EMAIL_HOST_USER or DEMO_CONTACT_EMAIL
ADMIN_EMAIL_RECEIVE = os.getenv("ADMIN_EMAIL_RECEIVE", "")
EMAIL_TIMEOUT = 6
LIVE_RSS = os.getenv("LIVE_RSS", "0") == "1"
LIVE_PRICES = os.getenv("LIVE_PRICES", "0") == "1"

# Chỉ bật từng phương thức khi đã có đủ thông tin của môi trường đang chạy.
PAYMENT_MODE = os.getenv("PAYMENT_MODE", "").strip()
PAYMENT_BASE_URL = os.getenv("PAYMENT_BASE_URL", "").strip().rstrip("/")
VNPAY_TMN_CODE = os.getenv("VNPAY_TMN_CODE", "").strip()
VNPAY_SECRET_KEY = os.getenv("VNPAY_SECRET_KEY", "").strip()
VNPAY_URL = os.getenv("VNPAY_URL", "").strip()
VNPAY_QUERY_URL = os.getenv("VNPAY_QUERY_URL", "").strip()
ZALOPAY_APPID = os.getenv("ZALOPAY_APPID", "").strip()
ZALOPAY_KEY1 = os.getenv("ZALOPAY_KEY1", "").strip()
ZALOPAY_KEY2 = os.getenv("ZALOPAY_KEY2", "").strip()
ZALOPAY_DOMAIN = os.getenv("ZALOPAY_DOMAIN", "").strip().rstrip("/")
SEPAY_PREFIX = "SEPAY_LIVE_" if PAYMENT_MODE == "live" else "SEPAY_"
SEPAY_API_KEY = os.getenv(SEPAY_PREFIX + "API_KEY", "").strip()
SEPAY_BANK_ID = os.getenv(SEPAY_PREFIX + "BANK_ID", "").strip()
SEPAY_ACCOUNT_NUMBER = os.getenv(SEPAY_PREFIX + "ACCOUNT_NUMBER", "").strip()
SEPAY_ACCOUNT_NAME = os.getenv(SEPAY_PREFIX + "ACCOUNT_NAME", "").strip()
SEPAY_VIRTUAL_ACCOUNT = os.getenv(SEPAY_PREFIX + "VIRTUAL_ACCOUNT", "").strip()

DB_ENGINE = os.getenv("DB_ENGINE", "sqlite")
if DB_ENGINE == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.getenv("DB_NAME", "shop_news"),
            "USER": os.environ["DB_USER"],
            "PASSWORD": os.environ["DB_PASSWORD"],
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
        }
    }
elif DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DATA_DIR / "db.sqlite3",
        }
    }
else:
    raise ImproperlyConfigured("DB_ENGINE phải là sqlite hoặc mysql.")

LOGIN_URL = "shop:login"
PASSWORD_RESET_TIMEOUT = 60 * 60  # Một giờ
REGISTRATION_TIMEOUT = 24 * 60 * 60

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


LANGUAGE_CODE = "vi"
TIME_ZONE = "Asia/Ho_Chi_Minh"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"
FIXTURE_DIRS = [BASE_DIR / "fixtures"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
