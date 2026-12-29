from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .define import SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX
from .models import Product


class NavigationResponseTests(TestCase):
    def test_store_swap_sends_metadata_once_and_reuses_assets(self):
        path = reverse("shop:about")
        full = self.client.get(path)
        self.assertContains(full, "site.js")
        self.assertNotContains(full, 'id="page-seo"')
        for header in ["HX-Request", "HX-History-Restore-Request"]:
            with self.subTest(header=header):
                page = self.client.get(path, headers={header: "true"})
                self.assertContains(page, 'id="page-seo"', count=1)
                self.assertContains(page, 'rel="canonical"', count=1)
                self.assertNotContains(page, "site.js")
                self.assertNotContains(page, "site.css")
                self.assertIn(header, page.headers["Vary"])
                self.assertIn(header, full.headers["Vary"])

    def test_admin_reuses_sidebar_only_for_content_navigation(self):
        user = get_user_model().objects.create_superuser(username="navigation", password=None)
        self.client.force_login(user)
        path = reverse("admin:shop_product_changelist")
        full = self.client.get(path)
        self.assertContains(full, "my_admin/js/navigation.js")
        for target in ["top", "content-start"]:
            with self.subTest(target=target):
                page = self.client.get(path, headers={"HX-Request": "true", "HX-Target": target})
                self.assertContains(page, f'id="admin-navigation" data-user="{user.pk}"')
                self.assertContains(page, 'id="content-start"')
                self.assertNotContains(page, "my_admin/js/navigation.js")
                self.assertIn("HX-Target", page.headers["Vary"])
                self.assertContains(page, 'id="nav-sidebar"', count=int(target == "top"))
                self.assertLess(len(page.content), len(full.content))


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
            self.assertContains(response, expected, count=4)
        response = self.update("delete")
        self.assertContains(response, "empty-cart.jpg")
        self.assertNotContains(response, "Tiến hành thanh toán")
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

    def test_drawer_refreshes_the_header_when_staff_unpublish_an_item(self):
        self.add(1)
        Product.objects.filter(pk=22).update(status="draft")
        fragment = self.client.get(reverse("shop:cart"), headers={"HX-Target": "cart-content"})
        self.assertContains(fragment, "đã ngừng bán")
        self.assertContains(fragment, 'hx-swap-oob="innerHTML:.cart-summary"')
        self.assertContains(fragment, 'aria-label="Giỏ hàng, 0 sản phẩm"')
        self.assertFalse(self.client.session["cart"])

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

    def test_history_keeps_recommendations_in_order_with_current_product_data(self):
        Product.objects.filter(pk=22).update(price_real=123000)
        Product.objects.filter(pk=24).update(status="draft")
        headers = {"HX-History-Restore-Request": "true", "X-Recommended-Products": "76,24,22,76"}
        response = self.client.get(reverse("shop:index"), headers=headers)
        items = [item for group in response.context["items_product_random"] for item in group]
        self.assertEqual([item.pk for item in items], [76, 22])
        self.assertEqual(items[1].price_real, 123000)

    def test_invalid_or_non_history_recommendations_use_the_normal_selection(self):
        for headers in [
            {"X-Recommended-Products": "22"},
            {"HX-History-Restore-Request": "true", "X-Recommended-Products": "22,invalid"},
            {"HX-History-Restore-Request": "true", "X-Recommended-Products": ",".join(["22"] * 10)},
        ]:
            with self.subTest(headers=headers):
                response = self.client.get(reverse("shop:index"), headers=headers)
                groups = response.context["items_product_random"]
                self.assertEqual(sum(map(len, groups)), SETTING_PRODUCT_TOTAL_ITEMS_RANDOM_INDEX)

    def test_live_suggestions(self):
        url = reverse("shop:shop")
        headers = {"HX-Request": "true", "HX-Target": "product-suggestions"}
        response = self.client.get(url, {"keyword": "Vạn"}, headers=headers)
        self.assertContains(response, "/san-pham/cay-van-loc/")
        self.assertContains(response, 'class="highlight"')
        self.assertContains(response, "Xem tất cả kết quả")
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

    def test_catalog_updates_only_render_the_requested_sections(self):
        url = reverse("shop:shop")
        params = {"order": "price", "inStock": "1", "page": "2"}
        full = self.client.get(url, params)
        for action in ("filters", "sort", "page"):
            with self.subTest(action=action):
                headers = {"HX-Request": "true", "HX-Target": "catalog-products"}
                if action != "filters":
                    headers.update({"HX-Target": "catalog", "X-Catalog-Update": action})
                response = self.client.get(url, params, headers=headers)
                self.assertIn("X-Catalog-Update", response.headers["Vary"])
                self.assertEqual(list(response.context["items_product"]), list(full.context["items_product"]))
                self.assertLess(len(response.content), len(full.content))
                self.assertContains(response, 'id="page-seo"', count=1)
                for name in ("catalog-count", "catalog-products"):
                    self.assertContains(response, f'id="{name}"', count=1)
                for name in ("catalog-heading", "catalog-tools", "filter-categories", "breadcrumbs"):
                    self.assertContains(response, f'id="{name}"', count=int(action == "filters"))
                for name in ("catalog-tags", "filter-reset"):
                    self.assertContains(response, f'id="{name}"', count=int(action != "page"))
                self.assertContains(response, 'id="filter-order"', count=int(action == "sort"))
                for unused in ("<html", "<header", "<footer", 'id="catalog-filters"', 'data-slider="latest"'):
                    self.assertNotContains(response, unused)

    def test_navigation_uses_the_same_base_for_both_themes(self):
        for url in ["/", "/cua-hang/", "/cam-nang/", "/cam-nang/tim-kiem/"]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertTemplateUsed(page, "base.html")
                self.assertContains(page, "htmx-2.0.11.min.js", count=1)
                self.assertNotContains(page, 'id="preloder"')
                self.assertNotContains(page, 'id="preloader-active"')
