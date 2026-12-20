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
            LIVE_PRICES="0",
            LIVE_RSS="0",
        )
        django.setup()
        logging.getLogger("django.server").setLevel(logging.WARNING)
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.sqlite3" or db["NAME"] != Path(data) / "db.sqlite3":
            raise RuntimeError("Expected a temporary SQLite database.")
        call_command("migrate", interactive=False, verbosity=0)
        call_command("init_demo", verbosity=0)
        from shop.models import Coupon, Product

        Product.objects.filter(pk=24).update(stock=2)
        Coupon.objects.create(code="XANH10", value=10)
        call_command("runserver", "127.0.0.1:8029", use_reloader=False)


if __name__ == "__main__":
    main()
