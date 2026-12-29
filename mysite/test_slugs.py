from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from news.models import Article
from news.models import Category as Topic
from shop.models import Category, Product


class SlugTests(TestCase):
    fixtures = ["demo.json"]

    def test_vietnamese_names_collisions_and_reserved_search(self):
        def topic(name):
            return Topic.objects.create(name=name, is_homepage=False)

        first = topic("Đất & ĐÁ _ để bàn!")
        self.assertEqual(first.slug, "dat-da-de-ban")
        self.assertEqual(topic("Dat da de ban").slug, "dat-da-de-ban-2")
        self.assertEqual(topic("Tìm kiếm").slug, "tim-kiem-2")
        self.assertEqual(topic("a" * 100).slug, "a" * 100)
        # Tên duy nhất trên MySQL có thể không phân biệt chữ hoa và chữ thường.
        self.assertEqual(Topic.new_slug("A" * 100), "a" * 98 + "-2")
        other = Topic.objects.create(name="Chuyên mục khác", slug="A" * 100, is_homepage=False)
        self.assertEqual(other.slug, "a" * 98 + "-2")
        with self.assertRaises(ValidationError):
            topic("---")
        first.name = "Tên mới"
        first.save()
        self.assertEqual(first.slug, "dat-da-de-ban")

    def test_admin_generates_or_accepts_a_slug_then_keeps_it_on_rename(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        data = {"status": "published", "ordering": 0, "is_homepage": "True"}
        for name, slug, expected in [
            ("Bộ sưu tập Đà Lạt", "", "bo-suu-tap-da-lat"),
            ("Cây để tặng", "Quà TẶNG", "qua-tang"),
        ]:
            url = reverse("admin:shop_category_add")
            result = self.client.post(url, {**data, "name": name, "slug": slug})
            self.assertEqual(result.status_code, 302)
            item = Category.objects.get(name=name)
            self.assertEqual(item.get_absolute_url(), f"/cua-hang/{expected}/")
            url = reverse("admin:shop_category_change", args=[item.pk])
            result = self.client.post(url, {**data, "name": name + " mới", "slug": "khac"})
            self.assertEqual(result.status_code, 302)
            item.refresh_from_db()
            self.assertEqual(item.slug, expected)

    def test_previous_addresses_reach_the_canonical_url_in_one_step(self):
        article = Article.objects.get(pk=31)
        self.assertEqual(article.get_absolute_url(), f"/cam-nang/cham-soc-cay/{article.slug}/")
        for old, new in [
            ("/cam-nang/cham-soc-cay.html", "/cam-nang/cham-soc-cay/"),
            ("/cam-nang/cham-soc-cay", "/cam-nang/cham-soc-cay/"),
            (f"/cam-nang/{article.slug}-a31.html", article.get_absolute_url()),
            (f"/news/{article.slug}-a31.html", article.get_absolute_url()),
            ("/cay-luoi-ho-a28.html", "/san-pham/cay-luoi-ho/"),
            ("/cay-van-phong.html?minPrice=100000", "/cua-hang/cay-van-phong/?minPrice=100000"),
            ("/cam-nang/tim-kiem.html?keyword=sen&page=1", "/cam-nang/tim-kiem/?keyword=sen&page=1"),
            ("/news/tin-tuc-tong-hop-vnexpress.html", "/news/nguon/vnexpress/"),
        ]:
            with self.subTest(old=old):
                self.assertRedirects(self.client.get(old), new, status_code=301)

    def test_article_follows_its_topic_and_does_not_link_to_itself(self):
        article = Article.objects.get(pk=31)
        old = article.get_absolute_url()
        article.category = Topic.objects.get(slug="kien-thuc-cay-canh")
        article.save()
        self.assertRedirects(self.client.get(old), article.get_absolute_url(), status_code=301)
        response = self.client.get(article.get_absolute_url())
        self.assertNotIn(article, response.context["items_article_sidebar_recent"])
        self.assertContains(response, f'rel="canonical" href="http://testserver{article.get_absolute_url()}"')

    def test_old_paths_do_not_expose_unpublished_items_or_wrong_ids(self):
        self.assertEqual(self.client.get("/cay-luoi-ho-a22.html").status_code, 404)
        Product.objects.filter(pk=28).update(status="draft")
        self.assertEqual(self.client.get("/cay-luoi-ho-a28.html").status_code, 404)
        article = Article.objects.get(pk=31)
        Topic.objects.filter(pk=article.category_id).update(status="draft")
        self.assertEqual(self.client.get(f"/cam-nang/{article.slug}-a31.html").status_code, 404)

    def test_old_form_keeps_post_data(self):
        result = self.client.post("/them-vao-gio-hang.html", {"id": 28, "quantity": 2}, follow=True)
        self.assertEqual(result.redirect_chain[0], (reverse("shop:add_to_cart"), 308))
        self.assertEqual(self.client.session["cart"], {"28": 2})
