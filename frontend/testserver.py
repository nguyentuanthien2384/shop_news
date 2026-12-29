"""Serve an isolated demo database for the Playwright suite."""

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import django
from django.conf import settings
from django.core.management import call_command


def run_mysql_tests():
    """Only a brand new local database. Never migrate or reset a configured shop database."""
    import MySQLdb

    name = "test_shop_e2e_" + secrets.token_hex(8)
    options = {
        "host": "127.0.0.1", "port": int(os.environ["SHOP_E2E_MYSQL_PORT"]),
        "user": os.environ["SHOP_E2E_MYSQL_USER"], "passwd": os.environ["SHOP_E2E_MYSQL_PASSWORD"],
    }
    def execute(sql):
        db = MySQLdb.connect(**options)
        try:
            db.cursor().execute(sql)
        finally:
            db.close()

    execute(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4")
    # Playwright dừng tiến trình runserver khi kết thúc, nên dọn DB ở tiến trình cha.
    try:
        print(f"Playwright · MySQL {name}", flush=True)
        return subprocess.call(
            ["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[2:]],
            env={**os.environ, "SHOP_E2E_DB": name},
        )
    finally:
        execute(f"DROP DATABASE `{name}`")


def main():
    with TemporaryDirectory(prefix="shopnews-e2e-") as data:
        os.environ.update(
            DJANGO_SETTINGS_MODULE="mysite.settings_development",
            DJANGO_DEBUG="1",
            DJANGO_DEBUG_TOOLBAR="0",
            DJANGO_ALLOWED_HOSTS="127.0.0.1",
            DJANGO_DATA_DIR=data,
            DJANGO_SECRET_KEY="",
            DB_ENGINE="sqlite",
            MAIL_MODE="console",
            EMAIL_HOST_USER="",
            EMAIL_HOST_PASSWORD="",
            ADMIN_EMAIL_RECEIVE="",
            DEFAULT_FROM_EMAIL="store@example.invalid",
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
        mysql_name = os.environ.get("SHOP_E2E_DB")
        if mysql_name:
            if not re.fullmatch(r"test_shop_e2e_[0-9a-f]{16}", mysql_name):
                raise RuntimeError("Only a generated test database is allowed.")
            os.environ.update(DB_ENGINE="mysql", DB_NAME=mysql_name, DB_HOST="127.0.0.1",
                              DB_USER=os.environ["SHOP_E2E_MYSQL_USER"], DB_PORT=os.environ["SHOP_E2E_MYSQL_PORT"],
                              DB_PASSWORD=os.environ["SHOP_E2E_MYSQL_PASSWORD"])
        # Upload, replace and delete files only in this test run's media tree.
        media = settings.MEDIA_ROOT
        settings.MEDIA_ROOT = Path(data) / "media"
        fixtures = json.loads((settings.BASE_DIR / "fixtures/demo.json").read_text(encoding="utf-8"))
        for folder in {Path(row["fields"]["image"]).parent for row in fixtures if row["fields"].get("image")}:
            shutil.copytree(media / folder, settings.MEDIA_ROOT / folder)
        settings.LOCAL_PAYMENT_SANDBOX = True
        settings.EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
        settings.EMAIL_FILE_PATH = Path("test-results") / "outbox"
        django.setup()
        logging.getLogger("django.server").setLevel(logging.WARNING)
        db = settings.DATABASES["default"]
        if mysql_name:
            if (db["ENGINE"] != "django.db.backends.mysql" or db["NAME"] != mysql_name
                    or db["HOST"] != "127.0.0.1" or str(db["PORT"]) != os.environ["SHOP_E2E_MYSQL_PORT"]):
                raise RuntimeError("Expected the new local test database.")
            from django.db import connection
            if connection.introspection.table_names():
                raise RuntimeError("Expected an empty Playwright database.")
        elif db["ENGINE"] != "django.db.backends.sqlite3" or db["NAME"] != Path(data) / "db.sqlite3":
            raise RuntimeError("Expected a temporary SQLite database.")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("init_demo", verbosity=0)
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Permission
        from shop.models import Coupon, Product, Review

        get_user_model().objects.create_user("staff_e2e", password="staff-test-only", is_staff=True)
        get_user_model().objects.create_superuser("admin_e2e", password="admin-test-only")
        editor = get_user_model().objects.create_user("editor_e2e", password="editor-test-only", is_staff=True)
        editor.user_permissions.add(Permission.objects.get(content_type__app_label="shop", codename="change_subscriber"))
        Product.objects.filter(pk=24).update(stock=2)
        for index in range(6):
            reader = get_user_model().objects.create_user(f"reader{index}")
            Review.objects.create(product_id=24, customer=reader, rating=5)
        Coupon.objects.create(code="XANH10", value=10)
        call_command("runserver", "127.0.0.1:8029", use_reloader=False)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--mysql"]:
        sys.exit(run_mysql_tests())
    main()
