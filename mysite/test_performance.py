from datetime import timedelta
from time import time
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from news.models import Article
from shop.models import Category, Product, SiteSettings


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class PerformanceTests(TransactionTestCase):
    """Giao dịch thật để kiểm tra cache sau commit và rollback."""

    fixtures = ["demo.json"]

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_homepage_and_catalog_budgets(self):
        for path in ("/", "/cua-hang/", "/cam-nang/"):
            cache.clear()
            with self.subTest(path=path), CaptureQueriesContext(connection) as queries:
                page = self.client.get(path)
                self.assertEqual(page.status_code, 200)
                self.assertLessEqual(len(queries), 10)
                if path == "/":
                    self.assertLess(len(page.content), 70_000)
                    self.assertContains(page, 'class="plant"', count=8)
                    self.assertContains(page, 'class="product-grid"', count=1)
                    self.assertContains(page, "garden-720.webp")
                if path == "/cua-hang/":
                    self.assertContains(page, 'fetchpriority="high"', count=1)
            with CaptureQueriesContext(connection) as warm:
                self.client.get(path)
            self.assertLess(len(warm), len(queries))

    def test_public_data_refreshes_after_save_and_ignores_rollback(self):
        store = SiteSettings.current()
        category = Category.objects.order_by("ordering", "pk").first()
        self.client.get("/")
        with transaction.atomic():
            store.name = "Tên tạm"
            store.save()
            transaction.set_rollback(True)
        self.assertNotContains(self.client.get("/"), "Tên tạm")
        store.name = "Cây bên thềm"
        store.save()
        category.name = "Góc phòng khách"
        category.save()
        page = self.client.get("/gioi-thieu/")
        self.assertContains(page, store.name)
        self.assertContains(page, category.name)

    def test_scheduled_article_refreshes_recent_articles(self):
        # Giữ cố định bài Đáng chú ý để bài hẹn giờ xuất hiện trong danh sách gần đây.
        article, pinned = Article.published().filter(special=False)[:2]
        pinned.noteworthy = True
        pinned.save()
        now = timezone.now()
        article.publish_date = now + timedelta(seconds=60)
        article.save()

        def recent():
            page = self.client.get("/cam-nang/")
            return list(page.context["items_article_sidebar_recent"])

        self.assertNotIn(article, recent())
        with patch("time.time", return_value=time() + 61), patch(
            "django.utils.timezone.now", return_value=now + timedelta(seconds=61)
        ):
            self.assertIn(article, recent())
            self.assertNotIn(article, self.client.get(article.get_absolute_url()).context["items_article_sidebar_recent"])
            article.status = "draft"
            article.save()
            self.assertNotIn(article, recent())

    def test_unpublishing_a_topic_updates_menu_and_recent_articles(self):
        article = Article.published().filter(special=False)[1]
        topic = article.category
        page = self.client.get("/cam-nang/")
        self.assertIn(topic, page.context["items_category_sidebar_menu"])
        self.assertIn(article, page.context["items_article_sidebar_recent"])
        topic.status = "draft"
        topic.save()
        page = self.client.get("/cam-nang/")
        self.assertNotIn(topic, page.context["items_category_sidebar_menu"])
        self.assertNotIn(article, page.context["items_article_sidebar_recent"])

    def test_featured_tab_is_a_partial_with_fresh_prices_and_stock(self):
        tab = Category.objects.get(slug="cay-an-qua")
        path = tab.get_absolute_url()
        headers = {"HX-Request": "true", "HX-Target": "featured-products"}
        page = self.client.get(path, headers=headers)
        self.assertContains(page, 'data-category="cay-an-qua"')
        self.assertNotContains(page, "page-seo")
        self.assertIn("HX-Target", page.headers["Vary"])
        plant = page.context["featured_items"][0]
        Product.objects.filter(pk=plant.pk).update(price_real=123456, stock=0)
        page = self.client.get(path, headers=headers)
        self.assertContains(page, "123.456đ")
        self.assertNotContains(page, f"Thêm {plant.name} vào giỏ hàng")
        self.assertContains(self.client.get(path), 'rel="canonical"')
        restore = {"HX-History-Restore-Request": "true", "X-Featured-Category": tab.slug}
        self.assertEqual(self.client.get("/", headers=restore).context["featured_category"], tab)
        tab.status = "draft"
        tab.save()
        self.assertNotEqual(self.client.get("/", headers=restore).context["featured_category"], tab)
        self.assertEqual(self.client.get(path, headers=headers).status_code, 404)

    def test_private_pages_and_cart_fragments_are_not_stored(self):
        for path in ("/gio-hang/", "/thong-bao/"):
            for headers in ({}, {"HX-Request": "true", "HX-Target": "cart-content"}):
                self.assertIn("no-store", self.client.get(path, headers=headers).headers["Cache-Control"])
