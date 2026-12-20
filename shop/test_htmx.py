from django.test import Client, TestCase
from django.urls import reverse


class CartFragmentTests(TestCase):
    fixtures = ["demo.json"]

    def setUp(self):
        self.client = Client(headers={"HX-Request": "true"})

    def add(self, quantity):
        return self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": quantity})

    def update(self, action):
        return self.client.post(
            reverse("shop:update_cart"), {"productId": "22", "action": action}
        )

    def test_cart_summary_and_items(self):
        response = self.add(2)
        self.assertEqual(response.headers["HX-Trigger-After-Swap"], "cartAdded")
        self.assertContains(response, "Đã thêm 2 × Cây Vạn Lộc")
        self.assertContains(response, 'hx-swap-oob="innerHTML:.cart-summary"')
        self.assertContains(response, "380.000đ")
        self.assertNotContains(response, "<html")
        self.assertNotContains(response, "#cart-content")

        for action, expected in [("increase", "570.000đ"), ("decrease", "380.000đ")]:
            response = self.update(action)
            self.assertContains(response, 'hx-swap-oob="innerHTML:#cart-content"')
            self.assertContains(response, expected, count=3)
        response = self.update("delete")
        self.assertContains(response, "empty-cart.jpg")
        self.assertNotContains(response, "Tiến Hành Đặt Hàng")
        self.assertFalse(self.client.session["cart"])

    def test_drawer_uses_cart_fragment_and_news_shows_same_count(self):
        self.add(2)
        fragment = self.client.get(reverse("shop:cart"), headers={"HX-Target": "cart-content"})
        self.assertContains(fragment, "380.000đ")
        self.assertNotContains(fragment, "<html")
        self.assertIn("HX-Target", fragment.headers["Vary"])
        for url in (reverse("shop:cart"), reverse("index")):
            response = self.client.get(url)
            self.assertContains(response, 'aria-label="Giỏ hàng, 2 sản phẩm"')
            self.assertContains(response, 'id="cart-content"', count=1)
            self.assertNotContains(response, "bootstrap.min.css")

    def test_limit_and_csrf(self):
        self.add(999)
        for response in [self.add(1), self.update("increase")]:
            self.assertContains(response, "tối đa 999")
            self.assertNotIn("HX-Trigger-After-Swap", response.headers)
        self.assertEqual(self.client.session["cart"], {"22": 999})
        client = Client(enforce_csrf_checks=True, headers={"HX-Request": "true"})
        self.assertEqual(client.post(reverse("shop:add_to_cart")).status_code, 403)
        self.assertEqual(client.post(reverse("shop:update_cart")).status_code, 403)


class CatalogFragmentTests(TestCase):
    fixtures = ["demo.json"]

    def test_live_suggestions(self):
        url = reverse("shop:shop")
        headers = {"HX-Request": "true", "HX-Target": "product-suggestions"}
        response = self.client.get(url, {"keyword": "Vạn"}, headers=headers)
        self.assertContains(response, "/cay-van-loc-a22.html")
        self.assertContains(response, 'class="highlight"')
        self.assertNotContains(response, "<html")
        self.assertIn("HX-Target", response.headers["Vary"])
        self.assertFalse(self.client.get(url, headers=headers).content.strip())
        self.assertNotContains(
            self.client.get(url, {"keyword": "<script>"}, headers=headers), "<script>"
        )

    def test_filters_and_direct_links(self):
        url = reverse("shop:shop")
        params = {"minPrice": 70000, "maxPrice": 300000, "planting": 1, "order": "price", "page": 2}
        response = self.client.get(url, params, headers={"HX-Request": "true", "HX-Target": "catalog"})
        self.assertNotContains(response, "<header")
        self.assertContains(response, 'id="sort-product"')
        self.assertEqual(response.context["items_product"].number, 2)
        self.assertContains(response, "planting=1")
        full = self.client.get(url, params)
        self.assertContains(full, '<body hx-boost="true"')
        self.assertContains(full, 'id="catalog"')
        self.assertEqual(list(full.context["items_product"]), list(response.context["items_product"]))

    def test_navigation_uses_the_same_base_for_both_themes(self):
        for url in ["/", "/shop.html", "/news/", "/news/search.html"]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertTemplateUsed(page, "base.html")
                self.assertContains(page, "htmx-2.0.11.min.js", count=1)
                self.assertNotContains(page, 'id="preloder"')
                self.assertNotContains(page, 'id="preloader-active"')
