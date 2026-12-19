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
