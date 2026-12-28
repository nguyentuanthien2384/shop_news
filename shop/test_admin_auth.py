from secrets import token_urlsafe
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .rate_limit import RATE_LIMIT_MESSAGE

User = get_user_model()


class AdminPasswordResetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe()
        cls.staff = User.objects.create_user("staff_reset", "staff@example.invalid", cls.password, is_staff=True)
        cls.url = reverse("admin_password_reset")
        cls.done = reverse("admin_password_reset_done")

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def request_link(self, user=None):
        user = user or self.staff
        response = self.client.post(self.url, {"email": user.email.upper()}, secure=True, follow=True)
        self.assertRedirects(response, self.done)
        self.assertContains(response, "Nếu email khớp")
        self.assertNotContains(response, user.email)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [user.email])
        self.assertFalse(message.cc or message.bcc)
        self.assertIn("Đặt lại mật khẩu quản trị", message.subject)
        self.assertIn(user.username, message.body)
        self.assertIn("60 phút", message.body)
        self.assertNotIn(self.password, message.body)
        link = next(line for line in message.body.splitlines() if line.startswith("https://"))
        self.assertTrue(link.startswith("https://testserver/admin/reset/"))
        html, mime_type = message.alternatives[0]
        self.assertEqual(mime_type, "text/html")
        self.assertEqual(BeautifulSoup(html, "html.parser").select_one("a")["href"], link)
        return urlsplit(link).path

    def assert_invalid(self, url):
        response = self.client.get(url)
        self.assertContains(response, "Liên kết không hợp lệ")
        self.assertContains(response, self.url)
        self.assertNotContains(response, 'name="new_password1"')

    def test_staff_resets_once_and_signs_in_through_admin(self):
        link = self.request_link()
        page = self.client.get(link, follow=True)
        self.assertTrue(page.context["validlink"])
        self.assertIn("no-store", page.headers["Cache-Control"])
        form_url = page.request["PATH_INFO"]
        self.assertTrue(form_url.endswith("/set-password/"))
        self.assertNotContains(page, link)
        password = token_urlsafe()
        mismatch = self.client.post(form_url, {"new_password1": password, "new_password2": "other"})
        self.assertIn("new_password2", mismatch.context["form"].errors)
        weak = self.client.post(form_url, {"new_password1": "123", "new_password2": "123"})
        self.assertTrue(weak.context["form"].errors)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(form_url, {"new_password1": password, "new_password2": password}, follow=True)
        self.assertRedirects(response, reverse("admin_password_reset_complete"))
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[-1].to, [self.staff.email])
        self.assertIn("Mật khẩu đã được thay đổi", mail.outbox[-1].subject)
        self.assertNotIn(password, mail.outbox[-1].body)
        self.assertNotIn(link, mail.outbox[-1].alternatives[0].content)
        self.assertContains(response, reverse("admin:login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assert_invalid(link)
        self.assert_invalid(form_url)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.check_password(self.password))
        login = self.client.post(reverse("admin:login"), {
            "username": self.staff.username, "password": password, "next": reverse("admin:index"),
        })
        self.assertRedirects(login, reverse("admin:index"))

    def test_superuser_and_customer_sharing_address_receive_only_admin_link(self):
        admin = User.objects.create_superuser("owner", "owner@example.invalid", token_urlsafe())
        User.objects.create_user("shopper", admin.email, token_urlsafe())
        link = self.request_link(admin)
        self.assertTrue(self.client.get(link, follow=True).context["validlink"])
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assert_invalid(link)

    @override_settings(ADMIN_EMAIL_RECEIVE="copy@example.invalid")
    def test_admin_change_sends_one_private_notice_without_any_password(self):
        self.client.force_login(self.staff)
        new = token_urlsafe()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse("admin:password_change"), {
                "old_password": self.password, "new_password1": new, "new_password2": new,
            })
        self.assertRedirects(response, reverse("admin:password_change_done"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.recipients(), [self.staff.email])
        self.assertIn("quản trị", message.body)
        self.assertNotIn(self.password, message.body)
        self.assertNotIn(new, message.alternatives[0].content)

    def test_unknown_customer_inactive_and_unusable_get_same_response_without_mail(self):
        User.objects.create_user("shopper", "shopper@example.invalid", token_urlsafe())
        User.objects.create_user("disabled", "disabled@example.invalid", token_urlsafe(), is_staff=True, is_active=False)
        User.objects.create_user("external", "external@example.invalid", is_staff=True)
        for name in ("unknown", "shopper", "disabled", "external"):
            with self.subTest(name=name):
                email = f"{name}@example.invalid"
                response = self.client.post(self.url, {"email": email}, follow=True)
                self.assertRedirects(response, self.done)
                self.assertContains(response, "Nếu email khớp")
                self.assertNotContains(response, email)
        self.assertFalse(mail.outbox)

    def test_link_rechecks_access_before_saving(self):
        link = self.request_link()
        form_url = self.client.get(link).url
        staff = User.objects.filter(pk=self.staff.pk)
        staff.update(is_active=False)
        self.assert_invalid(link)
        staff.update(is_active=True, is_staff=False)
        response = self.client.post(form_url, {"new_password1": "changed-123", "new_password2": "changed-123"})
        self.assertFalse(response.context["validlink"])
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(self.password))

    def test_customer_link_cannot_be_reused_in_admin_after_promotion(self):
        customer = User.objects.create_user("shopper", "shopper@example.invalid", token_urlsafe())
        self.client.post(reverse("shop:password_reset"), {"email": customer.email})
        link = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        uid, token = urlsplit(link).path.rstrip("/").split("/")[-2:]
        User.objects.filter(pk=customer.pk).update(is_staff=True)
        self.assert_invalid(reverse("admin_password_reset_confirm", args=[uid, token]))

    def test_csrf_validation_and_request_limit(self):
        self.assertContains(self.client.get(reverse("admin:login")), self.url)
        self.assertIn("no-store", self.client.get(self.url).headers["Cache-Control"])
        data = {"email": self.staff.email}
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.url, data).status_code, 403)
        self.assertIn("email", self.client.post(self.url, {"email": "bad"}).context["form"].errors)
        for _ in range(5):
            self.assertRedirects(self.client.post(self.url, {"email": "unknown@example.invalid"}), self.done)
        self.assertContains(self.client.post(self.url, data), RATE_LIMIT_MESSAGE)
        self.assertFalse(mail.outbox)

    @override_settings(DEBUG=False, EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_console_backend_never_prints_admin_links_in_production(self):
        response = self.client.post(self.url, {"email": self.staff.email})
        self.assertContains(response, "Chưa cấu hình gửi email")
