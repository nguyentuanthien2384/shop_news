from datetime import timedelta
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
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
        headers = {"HX-Request": "true", "HX-Target": "article-suggestions"}
        live = self.client.get("/cam-nang/tim-kiem/", {"keyword": "Lưỡi Hổ"}, headers=headers)
        self.assertContains(live, 'class="highlight"')
        self.assertContains(live, "Xem tất cả bài viết")
        self.assertNotContains(live, "<html")
        self.assertIn("HX-Target", live.headers["Vary"])
        self.assertFalse(self.client.get("/cam-nang/tim-kiem/", headers=headers).content.strip())
        self.assertNotContains(
            self.client.get("/cam-nang/tim-kiem/", {"keyword": "<script>"}, headers=headers), "<script>"
        )

    def test_recent_articles_skip_only_the_visible_page(self):
        published = list(Article.published())
        for path in [
            "/cam-nang/cham-soc-cay/", "/cam-nang/tim-kiem/?keyword=cây",
            "/cam-nang/tim-kiem/", "/cam-nang/tim-kiem/?page=2",
        ]:
            with self.subTest(path=path):
                page = self.client.get(path)
                visible = set(page.context["items_article"])
                expected = [item for item in published if item not in visible][:5]
                self.assertEqual(page.context["items_article_sidebar_recent"], expected)

    def test_related_articles_rank_shared_plants_then_groups_then_topic(self):
        article = Article.objects.get(pk=26)  # Thay chậu cho sen đá
        # Bài 17 cùng hai cây, bài 22 cùng danh mục, bài 31 và 28 cùng chuyên mục.
        Article.objects.get(pk=17).products.add(40)
        page = self.client.get(article.get_absolute_url())
        related = list(page.context["items_article_related"])
        self.assertEqual([item.pk for item in related], [17, 22, 31, 28])
        skipped = {article, *related}
        expected = [item for item in Article.published() if item not in skipped][:5]
        self.assertEqual(page.context["items_article_sidebar_recent"], expected)

    def test_related_articles_fall_back_to_topic_without_public_plants(self):
        article = Article.objects.get(pk=31)
        plant = article.products.get()
        plant.category.status = "draft"
        plant.category.save()
        page = self.client.get(article.get_absolute_url())
        self.assertEqual([item.pk for item in page.context["items_article_related"]], [28, 26, 21])

    def test_related_articles_prefer_same_topic_when_product_groups_match(self):
        article = Article.objects.get(pk=20)  # Chậu treo bên cửa sổ
        page = self.client.get(article.get_absolute_url())
        related = list(page.context["items_article_related"])
        # Bài 29 có chung Cỏ Lan Chi, bài 32 cùng nhóm chậu treo và cùng chuyên mục.
        self.assertEqual([item.pk for item in related], [29, 32, 31, 28])

    def test_article_sections_hide_when_no_other_articles_are_available(self):
        article = Article.objects.get(pk=26)
        Article.objects.exclude(pk__in=[26, 17, 31]).update(status="draft")
        Article.objects.filter(pk=31).update(publish_date=timezone.now() + timedelta(days=1))
        topic = Article.objects.get(pk=17).category
        topic.status = "draft"
        topic.save()
        page = self.client.get(article.get_absolute_url())
        self.assertNotContains(page, "Bài viết liên quan")
        self.assertNotContains(page, "Bài viết gần đây")

    def test_homepage_prioritizes_editor_choices_without_duplicates(self):
        Article.objects.filter(pk__in=[30, 31]).update(ordering=1, noteworthy=True)
        Article.objects.filter(pk__in=[20, 21]).update(ordering=2, noteworthy=True)
        Article.objects.filter(pk=26).update(noteworthy=True, ordering=3)
        page = self.client.get("/cam-nang/")
        featured = page.context["items_article_special"]
        self.assertEqual([item.pk for item in featured], [31, 30, 27, 28, 29])
        self.assertEqual(page.context["noteworthy_article"].pk, 21)
        recent = page.context["items_article_sidebar_recent"]
        self.assertEqual([item.pk for item in recent], [26, 25, 24, 23, 22])

    def test_homepage_reserves_noteworthy_before_filling_featured_by_date(self):
        Article.objects.update(special=False)
        Article.objects.filter(pk=31).update(noteworthy=True)
        Article.objects.filter(pk=17).update(special=True)
        page = self.client.get("/cam-nang/")
        self.assertEqual([a.pk for a in page.context["items_article_special"]], [17, 30, 29, 28, 27])
        self.assertEqual(page.context["noteworthy_article"].pk, 31)
        self.assertEqual([a.pk for a in page.context["items_article_sidebar_recent"]], [26, 25, 24, 23, 22])

    def test_homepage_topics_prefer_unseen_articles_then_fill_by_date(self):
        def stories():
            page = self.client.get("/cam-nang/")
            return {
                topic.slug: [article.pk for article in topic.article_filter]
                for topic in page.context["items_category"]
            }

        topics = stories()
        self.assertEqual(topics["kien-thuc-cay-canh"], [19, 33])
        self.assertEqual(topics["cham-soc-cay"], [31, 28])
        self.assertEqual(topics["khuyen-mai-su-kien"], [17, 22])

        # Khi bài 19 chuyển lên Đáng chú ý, giữ bài 33 và bổ sung bài mới nhất cùng chuyên mục.
        Article.objects.filter(pk=19).update(noteworthy=True)
        self.assertEqual(stories()["kien-thuc-cay-canh"], [33, 29])

    def test_homepage_topics_skip_empty_sections_and_count_only_published_articles(self):
        topic = Article.objects.get(pk=29).category
        Article.objects.filter(category=topic).exclude(pk__in=[29, 24]).update(status="draft")
        Article.objects.filter(pk=24).update(publish_date=timezone.now() + timedelta(days=1))
        page = self.client.get("/cam-nang/")
        section = next(item for item in page.context["items_category"] if item == topic)
        self.assertEqual([item.pk for item in section.article_filter], [29])
        self.assertFalse(section.has_more_articles)

        Article.objects.filter(pk=29).update(status="draft")
        page = self.client.get("/cam-nang/")
        self.assertNotIn(topic, page.context["items_category"])
        self.assertNotContains(page, "Không có bài viết phù hợp.")

    def test_homepage_fills_empty_slots_and_hides_unavailable_sections(self):
        Article.objects.update(special=False)
        for count in [11, 6, 5, 4, 3, 2, 1, 0]:
            with self.subTest(count=count):
                keep = list(Article.published().values_list("pk", flat=True)[:count])
                Article.objects.exclude(pk__in=keep).update(status="draft")
                page = self.client.get("/cam-nang/")
                self.assertContains(page, 'class="headline"', count=min(count, 5))
                self.assertContains(page, 'class="side-stories"', count=int(count >= 3))
                self.assertContains(page, 'fetchpriority="high"', count=int(count > 0))
                self.assertContains(page, 'class="ticker"', count=int(count > 5))
                self.assertContains(page, 'class="recent-articles"', count=int(count > 6))
                if count > 5:
                    self.assertEqual(page.context["noteworthy_article"].pk, keep[5])
                self.assertEqual([a.pk for a in page.context["items_article_sidebar_recent"]], keep[6:11])

    def test_admin_can_choose_and_filter_noteworthy_articles(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        article = Article.objects.get(pk=20)
        url = reverse("admin:news_article_change", args=[article.pk])
        self.assertContains(self.client.get(url), 'name="noteworthy"')
        date = timezone.localtime(article.publish_date)
        response = self.client.post(url, {
            "name": article.name, "category": article.category_id, "status": article.status,
            "ordering": article.ordering, "special": False, "noteworthy": True,
            "publish_date_0": date.date(), "publish_date_1": date.time(), "content": article.content,
            "products": list(article.products.values_list("pk", flat=True)),
        })
        self.assertEqual(response.status_code, 302)
        filtered = self.client.get(reverse("admin:news_article_changelist"), {"noteworthy__exact": "1"})
        self.assertEqual(list(filtered.context["cl"].result_list), [article])
        self.assertEqual(self.client.get("/cam-nang/").context["noteworthy_article"], article)

    def test_admin_publish_date_filter_without_mysql_time_zone_tables(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        Article.objects.update(publish_date=start - timedelta(seconds=1))
        Article.objects.filter(pk=20).update(publish_date=start)
        url = reverse("admin:news_article_changelist")
        with patch.object(connection.features, "has_zoneinfo_database", False):
            listing = self.client.get(url)
            self.assertContains(listing, "publish_date__gte")
            self.assertIsNone(listing.context["cl"].date_hierarchy)
            filtered = self.client.get(url, {
                "publish_date__gte": start.isoformat(), "publish_date__lt": (start + timedelta(days=1)).isoformat(),
            })
            self.assertEqual([row.pk for row in filtered.context["cl"].result_list], [20])

    def test_admin_article_filters_counts_and_bulk_actions(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        live = Article.published().first()
        draft = Article.objects.exclude(pk=live.pk).first()
        draft.status = "draft"
        draft.save(update_fields=["status"])
        scheduled = Article.published().exclude(pk=live.pk).first()
        scheduled.publish_date = timezone.now() + timedelta(days=2)
        scheduled.save(update_fields=["publish_date"])
        hidden = Article.published().exclude(pk__in=[live.pk, scheduled.pk]).first()
        hidden.category.status = "draft"
        hidden.category.save(update_fields=["status"])
        no_plant = Article.published().exclude(pk__in=[live.pk, scheduled.pk, hidden.pk]).first()
        no_plant.products.clear()

        url = reverse("admin:news_article_changelist")
        with CaptureQueriesContext(connection) as queries:
            changelist = self.client.get(url)
        self.assertEqual(changelist.status_code, 200)
        self.assertLessEqual(len(queries), 10)
        self.assertContains(changelist, "Đang hiển thị")
        self.assertContains(changelist, "Hẹn giờ đăng")
        self.assertContains(changelist, "Chuyên mục nháp")
        self.assertContains(changelist, "Bản nháp")
        self.assertContains(changelist, "Chưa gắn")

        self.assertIn(live, self.client.get(url, {"visibility": "live"}).context["cl"].result_list)
        self.assertEqual(
            list(self.client.get(url, {"visibility": "scheduled"}).context["cl"].result_list), [scheduled]
        )
        self.assertIn(hidden, self.client.get(url, {"visibility": "hidden_category"}).context["cl"].result_list)
        self.assertEqual(list(self.client.get(url, {"visibility": "draft"}).context["cl"].result_list), [draft])
        self.assertIn(no_plant, self.client.get(url, {"has_products": "no"}).context["cl"].result_list)
        self.assertNotIn(no_plant, self.client.get(url, {"has_products": "yes"}).context["cl"].result_list)

        # Kiểm tra bulk action cập nhật trạng thái và làm mới cache RECENT.
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"action": "publish_selected", "_selected_action": [draft.pk]})
        draft.refresh_from_db()
        self.assertEqual(draft.status, "published")
        cache.clear()
        self.assertIn(live, self.client.get("/cam-nang/").context["items_article_sidebar_recent"] +
                      self.client.get("/cam-nang/").context["items_article_special"] +
                      [self.client.get("/cam-nang/").context["noteworthy_article"]])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"action": "draft_selected", "_selected_action": [live.pk]})
        live.refresh_from_db()
        self.assertEqual(live.status, "draft")
        self.assertNotContains(self.client.get("/cam-nang/"), live.get_absolute_url())

        # Cột đếm trên CategoryAdmin (shop & news) và chế độ đọc trên FeedAdmin.
        self.assertContains(self.client.get(reverse("admin:news_category_changelist")), "Bài viết (đăng / tổng)")
        self.assertContains(self.client.get(reverse("admin:shop_category_changelist")), "Sản phẩm (đăng / tổng)")
        feed_list = self.client.get(reverse("admin:news_feed_changelist"))
        self.assertContains(feed_list, "Dữ liệu mẫu")
        self.assertContains(feed_list, "vnexpress.net")
        self.assertContains(self.client.get(reverse("admin:news_article_change", args=[live.pk])), 'class="admin-preview"')

    def test_back_keeps_the_ticker_only_while_available(self):
        article = Article.published().filter(special=False)[1]
        headers = {"HX-History-Restore-Request": "true", "X-Featured-Article": str(article.pk)}
        page = self.client.get("/cam-nang/", headers=headers)
        self.assertContains(page, f'data-article-id="{article.pk}"')
        self.assertIn("X-Featured-Article", page.headers["Vary"])
        self.assertNotIn(article, page.context["items_article_sidebar_recent"])

        Article.objects.filter(pk=article.pk).update(special=True, ordering=0)
        page = self.client.get("/cam-nang/", headers=headers)
        self.assertIn(article, page.context["items_article_special"])
        self.assertNotEqual(page.context["noteworthy_article"], article)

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

    def test_topic_suggestions_favor_recent_articles_without_repeating_plants(self):
        latest = Article.objects.get(pk=29)
        earlier = Article.objects.get(pk=24)
        earlier.products.add(*latest.products.all())
        page = self.client.get(latest.category.get_absolute_url())
        items = set(page.context["suggested_plants"])
        self.assertEqual(len(items), 3)
        self.assertTrue(items.issubset(latest.products.all()))

    def test_suggestions_favor_other_published_guides_in_the_same_topic(self):
        article = Article.objects.get(pk=31)
        topic = article.category
        Article.objects.filter(category=topic).exclude(pk=article.pk).update(status="draft")
        other = Article.objects.get(pk=28)
        other.status = "published"
        other.publish_date = timezone.now() + timedelta(days=1)
        other.save()
        suggestion = other.products.get()
        Product.objects.filter(pk=suggestion.pk).update(special=False, ordering=999)
        plant = article.products.get()
        self.assertEqual(list(self.client.get(topic.get_absolute_url()).context["suggested_plants"]), [plant])
        items = self.client.get(article.get_absolute_url()).context["suggested_plants"]
        self.assertNotIn(suggestion, items)
        self.assertTrue(all(item.category_id == plant.category_id for item in items))

        other.publish_date = timezone.now() - timedelta(days=1)
        other.save()
        page = self.client.get(article.get_absolute_url())
        self.assertEqual(page.context["suggested_plants"][0], suggestion)
        self.assertNotIn(plant, page.context["suggested_plants"])
        self.assertContains(page, suggestion.get_absolute_url())
        self.assertContains(page, plant.get_absolute_url())

    def test_suggestions_follow_the_plants_in_each_article(self):
        for article in Article.published():
            with self.subTest(article=article.slug):
                page = self.client.get(article.get_absolute_url())
                plants = list(page.context["plants"])
                groups = {plant.category_id for plant in plants}
                items = list(page.context["suggested_plants"])
                self.assertTrue(0 < len(items) <= 3)
                self.assertFalse(set(plants).intersection(items))
                self.assertTrue(all(item.category_id in groups for item in items))
                if "sen-da" in article.slug:
                    self.assertTrue(all(item.name.startswith("Cây Sen ") for item in items))

    def test_no_suggestions_without_similar_plants(self):
        article = Article.objects.get(pk=31)
        group = article.products.get().category
        group.product_set.exclude(articles=article).update(stock=0)
        self.assertNotContains(self.client.get(article.get_absolute_url()), "Cây gợi ý")
        article.products.clear()
        self.assertNotContains(self.client.get(article.get_absolute_url()), "Cây gợi ý")

    def test_promotion_suggestions_prioritize_discounted_plants(self):
        guide = Article.objects.get(pk=22)
        for path in (guide.category.get_absolute_url(), guide.get_absolute_url()):
            items = self.client.get(path).context["suggested_plants"]
            self.assertEqual(len(items), 3)
            self.assertTrue(all(item.price_sale for item in items))

    def test_search_suggests_only_plants_linked_to_matching_articles(self):
        path = "/cam-nang/tim-kiem/"
        page = self.client.get(path, {"keyword": "lưỡi hổ"})
        plant = Product.objects.get(slug="cay-luoi-ho")
        self.assertEqual(list(page.context["suggested_plants"]), [plant])
        Product.objects.filter(pk=plant.pk).update(stock=0)
        self.assertNotContains(self.client.get(path, {"keyword": "Lưỡi Hổ"}), "Cây gợi ý")
        self.assertNotContains(self.client.get(path, {"keyword": "không có bài này"}), "Cây gợi ý")

    def test_suggestions_use_current_stock_and_prices(self):
        path = "/cam-nang/"
        items = self.client.get(path).context["suggested_plants"]
        self.assertEqual(len(items), 3)
        Product.objects.filter(pk=items[0].pk).update(stock=0)
        Product.objects.filter(pk=items[1].pk).update(status="draft")
        Product.objects.filter(pk=items[2].pk).update(price_real=123456)
        page = self.client.get(path)
        self.assertNotContains(page, items[0].get_absolute_url())
        self.assertNotContains(page, items[1].get_absolute_url())
        self.assertContains(page, "123.456đ")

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
