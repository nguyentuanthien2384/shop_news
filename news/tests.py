from datetime import timedelta
from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Article
from .templatetags.highlight import highlight


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class NewsTests(TestCase):
    fixtures = ["demo.json"]

    def test_search_and_pagination(self):
        self.assertContains(self.client.get("/news/search.html", {"keyword": "Phật"}), "highlight")
        self.assertEqual(
            self.client.get("/news/search.html?page=2").context["items_article"].number, 2
        )
        self.assertEqual(
            str(highlight("<a> & b", "b")), '&lt;a&gt; &amp; <span class="highlight">b</span>'
        )

    def test_unpublished_and_future_articles(self):
        article = Article.objects.first()
        for changes in [
            {"status": "draft"},
            {"status": "published", "publish_date": timezone.now() + timedelta(days=1)},
        ]:
            Article.objects.filter(pk=article.pk).update(**changes)
            self.assertEqual(self.client.get(article.get_absolute_url()).status_code, 404)
            self.assertNotContains(self.client.get("/news/"), article.get_absolute_url())

    @patch("requests.get")
    def test_offline(self, get):
        for url in [
            "/",
            "/news/",
            "/news/tin-tuc-tong-hop-vnexpress.html",
            "/news/tin-tuc-tong-hop-thanh-nien.html",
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
        response = self.client.get("/news/tin-tuc-tong-hop-vnexpress.html")
        self.assertContains(response, "Dữ liệu mẫu")
        self.assertTrue(get.called)
        cache.clear()
