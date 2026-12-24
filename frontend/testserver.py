"""Serve an isolated demo database for the Playwright suite."""

import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import django
from django.conf import settings
from django.core.management import call_command


def main():
    with TemporaryDirectory(prefix="shopnews-e2e-") as data:
        os.environ.update(
            DJANGO_SETTINGS_MODULE="mysite.settings_development",
            DJANGO_DEBUG="1",
            DJANGO_DEBUG_TOOLBAR="0",
            DJANGO_ALLOWED_HOSTS="127.0.0.1",
            DJANGO_DATA_DIR=data,
            DB_ENGINE="sqlite",
            MAIL_MODE="console",
            PAYMENT_MODE="sandbox",
            PAYMENT_BASE_URL="http://localhost:8029",
            SEPAY_BANK_ID="MB",
            SEPAY_ACCOUNT_NUMBER="SBSEPAY1234",
            SEPAY_ACCOUNT_NAME="TEST SHOP",
            SEPAY_VIRTUAL_ACCOUNT="",
            SEPAY_API_KEY="test-sepay",
            VNPAY_TMN_CODE="SHOP1234",
            VNPAY_SECRET_KEY="test-vnpay",
            VNPAY_URL="https://sandbox.vnpayment.vn/paymentv2/vpcpay.html",
            VNPAY_QUERY_URL="https://sandbox.vnpayment.vn/merchant_webapi/api/transaction",
            ZALOPAY_APPID="1234",
            ZALOPAY_KEY1="test-create",
            ZALOPAY_KEY2="test-notify",
            ZALOPAY_DOMAIN="https://sb-openapi.zalopay.vn",
            LIVE_PRICES="0",
            LIVE_RSS="0",
        )
        settings.LOCAL_PAYMENT_SANDBOX = True
        django.setup()
        logging.getLogger("django.server").setLevel(logging.WARNING)
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.sqlite3" or db["NAME"] != Path(data) / "db.sqlite3":
            raise RuntimeError("Expected a temporary SQLite database.")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("init_demo", verbosity=0)
        from django.contrib.auth import get_user_model
        from shop.models import Coupon, Product, Review

        Product.objects.filter(pk=24).update(stock=2)
        for index in range(6):
            reader = get_user_model().objects.create_user(f"reader{index}")
            Review.objects.create(product_id=24, customer=reader, rating=5)
        Coupon.objects.create(code="XANH10", value=10)
        call_command("runserver", "127.0.0.1:8029", use_reloader=False)


if __name__ == "__main__":
    main()
