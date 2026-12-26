from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from news.define import SETTING_ARTICLE_TOTAL_ITEMS_CATEGORY_INDEX
from news.models import Category as Topic

from .define import SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX
from .models import Category


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class QueryTests(TestCase):
    fixtures = ["demo.json"]

    def count_queries(self, url):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return len(queries)

    def test_homepage_query_count_does_not_grow_with_the_number_of_categories(self):
        for model, url, limit in [
            (Category, reverse("shop:index"), SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX),
            (Topic, reverse("index"), SETTING_ARTICLE_TOTAL_ITEMS_CATEGORY_INDEX),
        ]:
            with self.subTest(url=url):
                visible = model.objects.filter(is_homepage=True)
                first = visible.order_by("pk").first()
                others = list(visible.exclude(pk=first.pk).values_list("pk", flat=True))
                self.assertTrue(others)
                model.objects.filter(pk__in=others).update(is_homepage=False)
                one = self.count_queries(url)
                model.objects.filter(pk__in=others).update(is_homepage=True)
                self.assertEqual(self.count_queries(url), one)
                page = self.client.get(url)
                for category in page.context["items_category"]:
                    if model is Category:
                        tab = self.client.get(category.get_absolute_url(), headers={
                            "HX-Request": "true", "HX-Target": "featured-products",
                        })
                        items = tab.context["featured_items"]
                        self.assertEqual(tab.context["featured_category"], category)
                        self.assertNotContains(tab, "<head>")
                        self.assertTrue(all(item.special for item in items))
                    else:
                        items = category.article_filter
                    self.assertLessEqual(len(items), limit)
                    for item in items:
                        self.assertEqual(item.category_id, category.pk)
                        self.assertEqual(item.status, "published")

    def test_admin_product_list_does_not_query_methods_per_row(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        self.assertLessEqual(self.count_queries(reverse("admin:shop_product_changelist")), 10)
        for name in ("admin:shop_review_changelist", "admin:shop_coupon_changelist", "admin:shop_customerprofile_changelist"):
            with self.subTest(name=name):
                self.assertLessEqual(self.count_queries(reverse(name)), 12)

    def test_cart_and_checkout_read_products_once_per_request(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        for name in ("shop:cart", "shop:checkout"):
            with self.subTest(page=name), CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse(name))
                self.assertContains(response, "190.000đ")
                product_queries = [q for q in queries if "shop_product" in q["sql"]]
                self.assertEqual(len(product_queries), 1)
