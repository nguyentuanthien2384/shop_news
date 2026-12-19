from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import CustomerProfile


class ProfileTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("an", "an@example.invalid")
        cls.url = reverse("shop:profile")
        cls.details = {"name": "Nguyễn An", "phone": "0912345678", "address": "12 phố Huế"}

    def test_only_customers_can_open_profile(self):
        self.assertRedirects(self.client.get(self.url), reverse("shop:login") + "?next=" + self.url)
        staff = get_user_model().objects.create_user("staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.post(self.url, self.details).status_code, 403)
        self.assertFalse(CustomerProfile.objects.exists())

    def test_edit_own_contact_details_only(self):
        other = get_user_model().objects.create_user("other")
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), self.user.email)
        self.assertFalse(CustomerProfile.objects.exists())
        data = {**self.details, "user": other.pk, "username": "other", "email": "fake@example.invalid"}
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, "Đã cập nhật hồ sơ cá nhân.")
        self.assertContains(response, self.details["address"])
        self.client.post(self.url, {**self.details, "address": "Đà Nẵng"})
        profile = CustomerProfile.objects.get()
        self.assertEqual(profile.user, self.user)
        self.assertEqual(profile.user.email, "an@example.invalid")
        self.assertEqual(profile.address, "Đà Nẵng")
        self.client.force_login(other)
        self.assertNotContains(self.client.get(self.url), self.details["phone"])

    def test_invalid_phone_preserves_saved_details(self):
        self.client.force_login(self.user)
        CustomerProfile.objects.create(user=self.user, **self.details)
        response = self.client.post(self.url, {"phone": "not-a-phone"})
        self.assertIn("phone", response.context["form"].errors)
        self.assertEqual(CustomerProfile.objects.get().phone, self.details["phone"])

    def test_checkout_uses_profile_as_defaults_only(self):
        self.client.force_login(self.user)
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        url = reverse("shop:checkout")
        self.assertContains(self.client.get(url), self.user.email)
        CustomerProfile.objects.create(user=self.user, **self.details)
        response = self.client.get(url)
        for value in self.details.values():
            self.assertContains(response, value)
        response = self.client.post(url, {"name": "Người nhận khác", "address": ""})
        self.assertContains(response, "Người nhận khác")
        self.assertNotContains(response, self.details["address"])
