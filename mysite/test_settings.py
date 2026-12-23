import os
import secrets
import subprocess
import sys

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from .redirects import local_payment_host


class LocalCheckoutTests(SimpleTestCase):
    @override_settings(
        PAYMENT_BASE_URL="http://localhost:8000",
        ALLOWED_HOSTS=["127.0.0.1", "localhost", "shopnews-django.localhost"],
    )
    def test_browser_starts_on_same_host_as_payment_return(self):
        handler = local_payment_host(lambda request: HttpResponse())
        factory = RequestFactory()
        path = "/thanh-toan/?mau=1"
        response = handler(factory.get(path, HTTP_HOST="127.0.0.1:8000"))
        self.assertEqual(response.url, "http://localhost:8000" + path)
        for request in (factory.get, factory.head):
            response = handler(request(path, HTTP_HOST="shopnews-django.localhost:8000"))
            self.assertEqual(response.url, "http://localhost:8000" + path)
        with self.assertRaises(DisallowedHost):
            handler(factory.get(path, HTTP_HOST="other.localhost:8000"))
        self.assertEqual(handler(factory.get(path, HTTP_HOST="localhost:8000")).status_code, 200)
        self.assertEqual(handler(factory.post(path, HTTP_HOST="127.0.0.1:8000")).status_code, 200)


class ProductionSettingsTests(SimpleTestCase):
    def run_check(self, **overrides):
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "mysite.settings",
            "DJANGO_DEBUG": "0",
            "DJANGO_ALLOWED_HOSTS": "shop.example.invalid",
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(55),
            "DB_ENGINE": "sqlite",
            "MAIL_MODE": "smtp",
            "DJANGO_HSTS_SECONDS": "31536000",
            "DJANGO_HSTS_INCLUDE_SUBDOMAINS": "1",
            "DJANGO_HSTS_PRELOAD": "1",
            **overrides,
        }
        return subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
            cwd=settings.BASE_DIR, env=env, capture_output=True, encoding="utf-8",
        )

    def test_https_configuration_passes_deployment_checks(self):
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_key_and_wildcard_host_are_rejected(self):
        for key, value in [("DJANGO_SECRET_KEY", ""), ("DJANGO_ALLOWED_HOSTS", "*")]:
            with self.subTest(setting=key):
                result = self.run_check(**{key: value})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
