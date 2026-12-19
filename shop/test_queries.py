from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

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

    def test_homepages_query_all_categories_together(self):
        for model, url, attr, limit in [
            (Category, reverse("shop:index"), "product_filter", SETTING_PRODUCT_TOTAL_ITEMS_SPECIAL_INDEX),
            (Topic, reverse("index"), "article_filter", 4),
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
                for category in self.client.get(url).context["items_category"]:
                    items = getattr(category, attr)
                    self.assertLessEqual(len(items), limit)
                    for item in items:
                        self.assertEqual(item.category_id, category.pk)
                        self.assertEqual(item.status, "published")

    def test_admin_product_list_does_not_query_methods_per_row(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        self.assertLessEqual(self.count_queries(reverse("admin:shop_product_changelist")), 10)

    def test_cart_and_checkout_read_products_once_per_request(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 1})
        for name in ("shop:cart", "shop:checkout"):
            with self.subTest(page=name), CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse(name))
                self.assertContains(response, "190.000đ")
                product_queries = [q for q in queries if "shop_product" in q["sql"]]
                self.assertEqual(len(product_queries), 1)
