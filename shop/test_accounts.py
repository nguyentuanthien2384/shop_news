from secrets import token_urlsafe
from unittest.mock import patch
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from shop.models import PendingRegistration
from shop.rate_limit import RATE_LIMIT_MESSAGE

User = get_user_model()


class LoginTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe()
        cls.user = User.objects.create_user("khach", "khach@example.invalid", cls.password)

    def login(self, **overrides):
        data = {"username": self.user.username, "password": self.password, **overrides}
        return self.client.post(reverse("shop:login"), data)

    def test_login_preserves_cart_and_returns_to_checkout(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 2})
        response = self.login(next=reverse("shop:checkout"))
        self.assertRedirects(response, reverse("shop:checkout"))
        self.assertEqual(self.client.session["cart"], {"22": 2})
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        page = self.client.get(reverse("shop:index"))
        self.assertContains(page, "Đăng xuất")
        self.assertContains(page, self.user.username)
        self.assertRedirects(self.client.get(reverse("shop:login")), reverse("shop:index"))

    def test_external_next_is_ignored(self):
        response = self.login(next="https://example.invalid/elsewhere")
        self.assertRedirects(response, reverse("shop:index"))

    def test_invalid_login_and_staff_login(self):
        response = self.login(password=token_urlsafe())
        self.assertContains(response, "Tên đăng nhập hoặc mật khẩu chưa đúng.")
        self.assertNotIn("_auth_user_id", self.client.session)
        User.objects.create_superuser("staff", "staff@example.invalid", self.password)
        self.assertContains(self.login(username="staff"), "Tên đăng nhập hoặc mật khẩu chưa đúng.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_and_csrf(self):
        self.client.force_login(self.user)
        url = reverse("shop:logout")
        self.assertEqual(self.client.get(url).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url).status_code, 403)
        self.assertRedirects(self.client.post(url), reverse("shop:index"))
        self.assertNotIn("_auth_user_id", self.client.session)


@override_settings(ADMIN_EMAIL_RECEIVE="copy@example.invalid")
class RegistrationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.url = reverse("shop:register")
        self.sent = reverse("shop:registration_sent")
        self.finish = reverse("shop:finish_registration")
        password = token_urlsafe()
        self.data = {
            "username": "khach_hang",
            "email": "Khach@example.invalid",
            "password1": password,
            "password2": password,
        }

    def request_link(self):
        response = self.client.post(self.url, {"email": self.data["email"]}, secure=True)
        self.assertRedirects(response, self.sent)
        self.assertFalse(User.objects.exists())
        message = mail.outbox[-1]
        self.assertEqual(message.to, ["khach@example.invalid"])
        self.assertFalse(message.bcc or message.cc)
        self.assertIn("24 giờ", message.body)
        self.assertIn("Xác minh email", message.subject)
        url = next(line for line in message.body.splitlines() if line.startswith("https://"))
        self.assertTrue(url.startswith("https://testserver/dang-ky/xac-minh/"))
        self.data["registration_id"] = str(PendingRegistration.objects.get().pk)
        html = BeautifulSoup(message.alternatives[0].content, "html.parser")
        self.assertEqual(html.find("a")["href"], url)
        return urlsplit(url).path

    def test_registration_creates_an_ordinary_customer_only_after_verification(self):
        self.assertNotContains(self.client.get(self.url), 'name="password1"')
        self.assertRedirects(self.client.post(self.finish, self.data), self.url)
        self.assertFalse(User.objects.exists())
        link = self.request_link()
        self.assertRedirects(self.client.get(link), self.finish)
        self.assertFalse(User.objects.exists())
        self.assertIn("no-store", self.client.get(self.finish).headers["Cache-Control"])
        self.assertRedirects(Client().post(self.finish, self.data), self.url)
        response = self.client.post(
            self.finish, {**self.data, "email": "fake@example.invalid", "is_superuser": "1", "is_staff": "1"}, follow=True
        )
        self.assertRedirects(response, reverse("shop:login"))
        self.assertContains(response, "Đăng ký thành công")
        user = User.objects.get(username=self.data["username"])
        self.assertEqual(user.email, "khach@example.invalid")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(self.data["password1"]))
        self.assertFalse(PendingRegistration.objects.exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertRedirects(Client().get(link), self.url)
        self.assertRedirects(self.client.post(self.finish, self.data), self.url)
        self.assertEqual(User.objects.count(), 1)

    def test_same_account_help_for_new_and_existing_emails(self):
        User.objects.create_user("member", "member@example.invalid")
        panels = []
        for email in ("member@example.invalid", "new@example.invalid"):
            response = self.client.post(self.url, {"email": email}, follow=True)
            self.assertRedirects(response, self.sent)
            self.assertNotContains(response, email)
            panel = BeautifulSoup(response.content, "html.parser").select_one(".account")
            panels.append(str(panel))
            self.assertIn("sẽ không gửi thư xác minh mới", panel.get_text())
            actions = {a.get_text(strip=True): a["href"] for a in panel.select("a.btn")}
            self.assertEqual(actions, {
                "Đăng nhập": reverse("shop:login"),
                "Quên mật khẩu": reverse("shop:password_reset"),
            })
            self.assertEqual(panel.select_one(".text-link")["href"], self.url)
        self.assertHTMLEqual(*panels)
        self.assertEqual([message.to for message in mail.outbox], [["new@example.invalid"]])

    def test_duplicate_username_and_email(self):
        link = self.request_link()
        self.client.get(link)
        User.objects.create_user("KHACH_HANG", "other@example.invalid")
        response = self.client.post(self.finish, self.data)
        self.assertIn("username", response.context["form"].errors)
        self.assertRedirects(self.client.post(self.url, {"email": "OTHER@example.invalid"}), self.sent)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_registration_preserves_no_password(self):
        for email in ("", "sai"):
            response = self.client.post(self.url, {"email": email})
            self.assertIn("email", response.context["form"].errors)
        self.client.get(self.request_link())
        for changes, field in [
            ({"password2": token_urlsafe()}, "password2"),
            ({"password1": "123", "password2": "123"}, "password2"),
        ]:
            with self.subTest(field=field):
                response = self.client.post(self.finish, {**self.data, **changes})
                self.assertIn(field, response.context["form"].errors)
                self.assertNotContains(response, self.data["password1"])
        self.assertFalse(User.objects.exists())

    def test_expiry_before_and_after_opening_and_tampered_link(self):
        link = self.request_link()
        self.assertRedirects(self.client.get(link[:-1] + "x/"), self.url)
        self.assertRedirects(self.client.get(link), self.finish)
        with override_settings(REGISTRATION_TIMEOUT=-1):
            self.assertRedirects(Client().get(link), self.url)
            self.assertRedirects(self.client.post(self.finish, self.data), self.url)
        self.assertFalse(User.objects.exists())

    def test_second_tab_cannot_redirect_the_registration_to_another_email(self):
        self.client.get(self.request_link())
        token = PendingRegistration.issue("other@example.invalid")
        self.client.get(reverse("shop:verify_registration", args=[token]))
        self.assertRedirects(self.client.post(self.finish, self.data), self.url)
        self.assertFalse(User.objects.exists())

    def test_failed_send_and_retry_never_lock_an_account(self):
        with patch("shop.send_mail.EmailMultiAlternatives.send", side_effect=OSError), self.assertLogs("shop.send_mail"):
            response = self.client.post(self.url, {"email": self.data["email"]})
        self.assertContains(response, "Chưa gửi được thư xác minh")
        self.assertContains(self.client.post(self.url, self.data), RATE_LIMIT_MESSAGE)
        self.assertFalse(User.objects.exists())
        cache.clear()
        self.assertRedirects(self.client.get(self.request_link()), self.finish)
        self.assertEqual(PendingRegistration.objects.count(), 1)

    def test_verification_does_not_enable_existing_inactive_or_staff_accounts(self):
        User.objects.create_user("locked", "khach@example.invalid", is_active=False)
        User.objects.create_user("operator", "staff@example.invalid", is_staff=True)
        for email in ("khach@example.invalid", "staff@example.invalid"):
            self.assertRedirects(self.client.post(self.url, {"email": email}), self.sent)
        self.assertFalse(mail.outbox)
        self.assertFalse(PendingRegistration.objects.exists())

    def test_existing_session_cannot_register_another_customer(self):
        self.client.force_login(User.objects.create_user("already_signed_in"))
        self.assertRedirects(self.client.post(self.url, self.data), reverse("shop:index"))
        self.assertEqual(User.objects.count(), 1)

    def test_resend_and_opening_on_two_devices_still_creates_only_one_customer(self):
        old_link = self.request_link()
        cache.clear()
        new_link = self.request_link()
        other = Client()
        self.assertRedirects(self.client.get(new_link), self.finish)
        self.assertRedirects(other.get(old_link), self.finish)
        self.assertRedirects(self.client.post(self.finish, self.data), reverse("shop:login"))
        self.assertRedirects(other.post(self.finish, {**self.data, "username": "another"}), self.url)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(DEBUG=False, EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_production_does_not_print_customer_links_in_the_console(self):
        for url in (self.url, reverse("shop:password_reset")):
            response = self.client.post(url, {"email": self.data["email"]})
            self.assertContains(response, "Chưa cấu hình gửi email")
        self.assertFalse(PendingRegistration.objects.exists())


class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe()
        cls.user = User.objects.create_user("khach", "khach@example.invalid", cls.password)
        cls.url = reverse("shop:password_reset")

    def request_link(self):
        response = self.client.post(self.url, {"email": self.user.email.upper()})
        self.assertRedirects(response, reverse("shop:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.user.email])
        self.assertFalse(message.bcc)
        self.assertNotIn(self.password, message.body)
        self.assertIn("028 0000 6868 · chao@nopiko.example", message.body)
        link = next(line for line in message.body.splitlines() if line.startswith("http"))
        html = BeautifulSoup(message.alternatives[0].content, "html.parser")
        self.assertEqual(html.find("a")["href"], link)
        return urlsplit(link).path

    def test_email_cooldown_and_ip_limit_apply_to_existing_and_unknown_accounts(self):
        self.request_link()
        repeat = self.client.post(self.url, {"email": self.user.email}, REMOTE_ADDR="192.0.2.21")
        self.assertContains(repeat, RATE_LIMIT_MESSAGE)
        for n in range(4):
            response = self.client.post(self.url, {"email": f"user{n}@example.invalid"})
            self.assertRedirects(response, reverse("shop:password_reset_done"))
        self.assertContains(self.client.post(self.url, {"email": "other@example.invalid"}), RATE_LIMIT_MESSAGE)
        self.assertEqual(len(mail.outbox), 1)

    def test_reset_changes_password_and_prevents_link_reuse(self):
        link = self.request_link()
        response = self.client.get(link, follow=True)
        self.assertTrue(response.context["validlink"])
        form_url = response.request["PATH_INFO"]
        self.assertNotEqual(form_url, link)
        new_password = token_urlsafe()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                form_url, {"new_password1": new_password, "new_password2": new_password}
            )
        self.assertRedirects(response, reverse("shop:password_reset_complete"))
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("Mật khẩu đã được thay đổi", mail.outbox[-1].subject)
        self.assertNotIn(new_password, mail.outbox[-1].body)
        self.assertNotIn(link, mail.outbox[-1].body)
        self.assertFalse(self.client.login(username=self.user.username, password=self.password))
        self.assertTrue(self.client.login(username=self.user.username, password=new_password))
        self.assert_invalid_link(link)

    def assert_invalid_link(self, link):
        response = self.client.get(link)
        self.assertContains(response, "Liên kết không hợp lệ")
        self.assertNotContains(response, 'name="new_password1"')

    def test_expired_and_invalid_links(self):
        link = self.request_link()
        with override_settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assert_invalid_link(link)
        self.assert_invalid_link("/dat-lai-mat-khau/invalid/invalid/")

    def test_privilege_change_invalidates_link(self):
        link = self.request_link()
        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assert_invalid_link(link)

    def test_unknown_inactive_and_staff_emails_receive_the_same_page(self):
        User.objects.create_user("inactive", "inactive@example.invalid", token_urlsafe(), is_active=False)
        User.objects.create_superuser("admin", "admin@example.invalid", token_urlsafe())
        for email in ["unknown@example.invalid", "inactive@example.invalid", "admin@example.invalid"]:
            with self.subTest(email=email):
                response = self.client.post(self.url, {"email": email}, follow=True)
                self.assertRedirects(response, reverse("shop:password_reset_done"))
                self.assertContains(response, "Nếu email khớp")
                self.assertNotContains(response, email)
        self.assertFalse(mail.outbox)


class PasswordChangeTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe()
        cls.user = User.objects.create_user("khach_doi", "doi@example.invalid", cls.password)
        cls.url = reverse("shop:password_change")

    def test_access_control_and_noindex(self):
        self.assertRedirects(self.client.get(self.url), reverse("shop:login") + "?next=" + self.url)
        self.client.force_login(User.objects.create_user("staff_doi", is_staff=True))
        denied = self.client.get(self.url)
        self.assertEqual(denied.status_code, 403)
        self.assertContains(denied, "Không có quyền truy cập", status_code=403)

        self.client.force_login(self.user)
        page = self.client.get(self.url)
        self.assertContains(page, "Đổi mật khẩu")
        self.assertContains(page, 'name="robots" content="noindex, follow"')

    def test_invalid_and_valid_password_change_keeps_session(self):
        self.client.force_login(self.user)
        wrong = self.client.post(self.url, {
            "old_password": "wrong-password",
            "new_password1": "MatKhauMoi2026!",
            "new_password2": "MatKhauMoi2026!",
        })
        self.assertIn("old_password", wrong.context["form"].errors)
        self.assertNotContains(wrong, "MatKhauMoi2026!")

        weak = self.client.post(self.url, {
            "old_password": self.password,
            "new_password1": "123",
            "new_password2": "123",
        })
        self.assertIn("new_password2", weak.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.password))

        new_password = token_urlsafe()
        self.assertFalse(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url, {
                "old_password": self.password,
                "new_password1": new_password,
                "new_password2": new_password,
            }, follow=True)
        self.assertEqual(len(mail.outbox), 1)
        notice = mail.outbox[0]
        self.assertEqual(notice.to, [self.user.email])
        self.assertFalse(notice.cc or notice.bcc)
        self.assertIn("Mật khẩu đã được thay đổi", notice.subject)
        self.assertNotIn(new_password, notice.body)
        self.assertNotIn(new_password, notice.alternatives[0].content)
        self.assertIn("Nếu bạn không thực hiện", notice.body)
        self.assertRedirects(response, reverse("shop:profile"))
        self.assertContains(response, "Đã đổi mật khẩu thành công.")
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertFalse(self.user.check_password(self.password))

    def test_no_notice_on_rollback_or_profile_save(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.user.first_name = "An"
            self.user.save()
            with transaction.atomic():
                self.user.set_password(token_urlsafe())
                self.user.save()
                transaction.set_rollback(True)
        self.assertFalse(mail.outbox)

    def test_smtp_failure_does_not_undo_a_valid_change(self):
        self.client.force_login(self.user)
        new = token_urlsafe()
        with patch("shop.send_mail.EmailMultiAlternatives.send", side_effect=OSError), self.assertLogs("shop.send_mail"):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url, {
                    "old_password": self.password, "new_password1": new, "new_password2": new,
                })
        self.assertRedirects(response, reverse("shop:profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))
