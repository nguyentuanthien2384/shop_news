from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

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


class RegistrationTests(TestCase):
    def setUp(self):
        self.url = reverse("shop:register")
        password = token_urlsafe()
        self.data = {
            "username": "khach_hang",
            "email": "Khach@example.invalid",
            "password1": password,
            "password2": password,
        }

    def test_registration_creates_an_ordinary_customer(self):
        response = self.client.post(
            self.url, {**self.data, "is_superuser": "1", "is_staff": "1"}, follow=True
        )
        self.assertRedirects(response, reverse("shop:login"))
        self.assertContains(response, "Đăng ký thành công")
        user = User.objects.get(username=self.data["username"])
        self.assertEqual(user.email, "khach@example.invalid")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(self.data["password1"]))

    def test_duplicate_username_and_email(self):
        User.objects.create_user("KHACH_HANG", "khach@example.invalid")
        response = self.client.post(self.url, self.data)
        self.assertIn("username", response.context["form"].errors)
        self.assertContains(response, "Email này đã được sử dụng.")
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_registration_preserves_no_password(self):
        for changes, field in [
            ({"email": ""}, "email"),
            ({"email": "sai"}, "email"),
            ({"password2": token_urlsafe()}, "password2"),
            ({"password1": "123", "password2": "123"}, "password2"),
        ]:
            with self.subTest(field=field):
                response = self.client.post(self.url, {**self.data, **changes})
                self.assertIn(field, response.context["form"].errors)
                self.assertNotContains(response, self.data["password1"])
        self.assertFalse(User.objects.exists())

    def test_existing_session_cannot_register_another_customer(self):
        self.client.force_login(User.objects.create_user("already_signed_in"))
        self.assertRedirects(self.client.post(self.url, self.data), reverse("shop:index"))
        self.assertEqual(User.objects.count(), 1)
