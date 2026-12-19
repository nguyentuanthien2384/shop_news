from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Favorite, Product


class FavoriteTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("an")
        cls.other = get_user_model().objects.create_user("binh")
        cls.product = Product.objects.get(pk=22)
        cls.url = reverse("shop:favorites")
        cls.update_url = reverse("shop:update_favorite")
        cls.data = {"product_id": cls.product.pk, "action": "add"}

    def test_requires_customer_post_and_csrf(self):
        response = self.client.get(self.product.get_absolute_url())
        self.assertContains(response, "Đăng nhập để lưu sản phẩm")
        self.assertRedirects(self.client.get(self.url), reverse("shop:login") + "?next=" + self.url)
        login_url = reverse("shop:login", query={"next": self.product.get_absolute_url()})
        self.assertRedirects(self.client.post(self.update_url, self.data), login_url)
        response = self.client.post(self.update_url, self.data, headers={"HX-Request": "true"})
        self.assertEqual(response.headers["HX-Location"], login_url)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.get(self.update_url).status_code, 405)
        self.assertEqual(client.post(self.update_url, self.data).status_code, 403)
        self.assertFalse(Favorite.objects.exists())

    def test_add_once_and_remove_only_from_own_list(self):
        self.client.force_login(self.user)
        for _ in range(2):
            response = self.client.post(self.update_url, {**self.data, "customer": self.other.pk})
            self.assertRedirects(response, self.product.get_absolute_url())
        self.assertEqual(Favorite.objects.get().customer, self.user)
        self.assertContains(self.client.get(self.url), self.product.name)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(self.url), self.product.name)
        remove = {**self.data, "action": "remove", "favorite_page": 1}
        self.client.post(self.update_url, remove)
        self.assertTrue(Favorite.objects.filter(customer=self.user).exists())
        self.client.force_login(self.user)
        response = self.client.post(self.update_url, remove, follow=True)
        self.assertRedirects(response, self.url)
        self.assertContains(response, "Bạn chưa có sản phẩm yêu thích nào.")
        self.assertFalse(Favorite.objects.exists())

    def test_htmx_replaces_heart_and_filtered_catalog_keeps_state(self):
        self.client.force_login(self.user)
        headers = {"HX-Request": "true"}
        response = self.client.post(self.update_url, self.data, headers=headers)
        self.assertContains(response, 'aria-pressed="true"')
        self.assertNotContains(response, "<html")
        catalog = self.client.get(
            reverse("shop:shop"),
            {"keyword": self.product.name},
            headers={**headers, "HX-Target": "catalog"},
        )
        self.assertContains(catalog, 'aria-pressed="true"')
        self.assertContains(catalog, 'class="highlight"')
        response = self.client.post(self.update_url, {**self.data, "action": "remove"}, headers=headers)
        self.assertContains(response, 'aria-pressed="false"')

    def test_newest_favorites_first_and_remove_last_item_on_page(self):
        self.client.force_login(self.user)
        products = list(Product.objects.order_by("pk")[:10])
        for item in products:
            Favorite.objects.create(customer=self.user, product=item)
        Favorite.objects.create(customer=self.other, product=products[0])
        page = self.client.get(self.url).context["favorite_page"]
        self.assertEqual(list(page), list(reversed(products[1:])))
        response = self.client.post(
            self.update_url,
            {"action": "remove", "product_id": products[0].pk, "favorite_page": 2},
            follow=True,
        )
        self.assertEqual(response.context["favorite_page"].number, 1)
        self.assertNotContains(response, products[0].get_absolute_url())

    def test_invalid_actions_and_unpublished_products(self):
        self.client.force_login(self.user)
        response = self.client.post(self.update_url, {**self.data, "action": "invalid"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Favorite.objects.exists())
        Favorite.objects.create(customer=self.user, product=self.product)
        for obj in (self.product, self.product.category):
            with self.subTest(obj=obj):
                obj.status = "draft"
                obj.save(update_fields=["status"])
                self.assertNotContains(self.client.get(self.url), self.product.name)
                self.assertEqual(self.client.post(self.update_url, self.data).status_code, 404)
                obj.status = "published"
                obj.save(update_fields=["status"])
