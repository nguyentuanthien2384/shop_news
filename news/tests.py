from datetime import timedelta
from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from shop.models import Product

from .models import Article
from .templatetags.highlight import highlight


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class NewsTests(TestCase):
    fixtures = ["demo.json"]

    def test_search_and_pagination(self):
        self.assertContains(self.client.get("/cam-nang/tim-kiem/", {"keyword": "Lưỡi Hổ"}), "highlight")
        self.assertEqual(
            self.client.get("/cam-nang/tim-kiem/?page=2").context["items_article"].number, 2
        )
        self.assertEqual(
            str(highlight("<a> & b", "b")), '&lt;a&gt; &amp; <span class="highlight">b</span>'
        )

    def test_back_keeps_the_featured_article_only_while_published(self):
        article = Article.published().first()
        headers = {"HX-History-Restore-Request": "true", "X-Featured-Article": str(article.pk)}
        page = self.client.get("/cam-nang/", headers=headers)
        self.assertContains(page, f'data-article-id="{article.pk}"')
        self.assertIn("X-Featured-Article", page.headers["Vary"])

        Article.objects.filter(pk=article.pk).update(status="draft")
        for saved in [str(article.pk), "invalid"]:
            headers["X-Featured-Article"] = saved
            page = self.client.get("/cam-nang/", headers=headers)
            self.assertContains(page, 'class="ticker"')
            self.assertNotContains(page, article.get_absolute_url())

    def test_article_still_opens_if_the_cover_file_is_missing(self):
        article = Article.published().first()
        Article.objects.filter(pk=article.pk).update(image="news/images/missing-cover.jpg")
        page = self.client.get(article.get_absolute_url())
        self.assertContains(page, article.name)
        self.assertContains(page, 'class="article-cover"')
        self.assertContains(page, 'src="/static/ui/plant-care.webp"')
        self.assertNotContains(page, "missing-cover.jpg")

    def test_unpublished_and_future_articles(self):
        article = Article.objects.first()
        for changes in [
            {"status": "draft"},
            {"status": "published", "publish_date": timezone.now() + timedelta(days=1)},
        ]:
            Article.objects.filter(pk=article.pk).update(**changes)
            self.assertEqual(self.client.get(article.get_absolute_url()).status_code, 404)
            self.assertNotContains(self.client.get("/cam-nang/"), article.get_absolute_url())

    def test_guides_and_plants_only_link_to_public_pages(self):
        plant = Product.objects.get(pk=28)
        guide = plant.articles.latest("publish_date")
        self.assertContains(self.client.get(plant.get_absolute_url()), guide.get_absolute_url())
        self.assertContains(self.client.get(guide.get_absolute_url()), plant.get_absolute_url())
        plant.category.status = "draft"
        plant.category.save()
        self.assertNotContains(self.client.get(guide.get_absolute_url()), plant.get_absolute_url())
        self.assertNotContains(self.client.get("/lien-he/?product=28"), plant.name)
        plant.category.status = "published"
        plant.category.save()
        guide.publish_date = timezone.now() + timedelta(days=1)
        guide.save()
        self.assertNotContains(self.client.get(plant.get_absolute_url()), guide.get_absolute_url())
        self.assertNotContains(self.client.get("/"), guide.get_absolute_url())

    @override_settings(LIVE_RSS=True, LIVE_PRICES=True)
    @patch("requests.get")
    def test_guide_does_not_request_external_news_or_prices(self, get):
        for url in ["/", "/cam-nang/", Article.objects.first().get_absolute_url()]:
            page = self.client.get(url)
            self.assertNotContains(page, "Tin tổng hợp")
            self.assertNotContains(page, "tin-tuc-tong-hop")
        get.assert_not_called()

    @patch("requests.get")
    def test_offline(self, get):
        for url in [
            "/",
            "/cam-nang/",
            "/news/nguon/vnexpress/",
            "/news/nguon/thanh-nien/",
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            if "vnexpress" in url:
                self.assertContains(response, "Dữ liệu mẫu")
        get.assert_not_called()

    @override_settings(LIVE_RSS=True, LIVE_PRICES=True)
    @patch("requests.get", side_effect=requests.Timeout)
    def test_timeout_fallback(self, get):
        cache.clear()
        response = self.client.get("/news/nguon/vnexpress/")
        self.assertContains(response, "Dữ liệu mẫu")
        self.assertTrue(get.called)
        cache.clear()
