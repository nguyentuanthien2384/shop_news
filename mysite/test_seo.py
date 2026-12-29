import json
import re
from datetime import timedelta
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from mysite.images import photo_info
from news.models import Article, Category as Topic
from shop.models import Category, Product, Review, SiteSettings


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class SEOTests(TestCase):
    fixtures = ["demo.json"]

    def schema(self, response):
        scripts = re.findall(
            r'<script type="application/ld\+json"[^>]*>(.*?)</script>', response.content.decode(), re.S,
        )
        self.assertEqual(len(scripts), 1)
        data = json.loads(scripts[0])
        self.assertEqual(data["@context"], "https://schema.org")
        return {node["@type"]: node for node in data["@graph"]}

    def test_admin_fields_are_optional_and_keep_slug_and_visible_name(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        for model in (Product, Article, Category, Topic):
            obj = model.objects.first()
            with self.subTest(model=model._meta.label):
                form = self.client.get(reverse(
                    f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk],
                ))
                self.assertContains(form, "Thông tin SEO")
                self.assertContains(form, 'name="seo_title"')
                self.assertContains(form, 'name="seo_description"')
                if model in (Product, Article):
                    self.assertContains(form, 'name="image_alt"')
                self.assertNotContains(form, 'name="slug"')
                path = obj.get_absolute_url()
                obj.seo_title = "Góc xanh"
                obj.seo_description = 'Chọn cây & chậu cho "góc xanh".'
                obj.save()
                page = self.client.get(path)
                self.assertContains(page, '<title>Góc xanh · Nopiko</title>', count=1)
                self.assertContains(page, f'name="description" content="{escape(obj.seo_description)}"')
                self.assertContains(page, f'property="og:url" content="http://testserver{path}"')
                self.assertContains(page, f'name="twitter:description" content="{escape(obj.seo_description)}"')
                self.assertContains(page, escape(obj.name))
                self.assertEqual(obj.get_absolute_url(), path)

    def test_home_uses_store_settings_and_request_origin(self):
        SiteSettings.objects.update_or_create(defaults={"name": "Vườn Nhỏ", "email": ""})
        page = self.client.get("/", secure=True)
        graph = self.schema(page)
        self.assertEqual(graph["WebSite"]["name"], "Vườn Nhỏ")
        org = graph["Organization"]
        self.assertEqual(org["name"], "Vườn Nhỏ")
        self.assertEqual(org["url"], "https://testserver/")
        self.assertEqual(org["logo"], "https://testserver/static/ui/nopiko.svg")
        self.assertNotIn("email", org)
        self.assertContains(page, 'property="og:site_name" content="Vườn Nhỏ"')
        self.assertContains(page, 'property="og:image" content="https://testserver/static/ui/garden.webp"')

    def test_product_price_stock_and_visible_reviews(self):
        plant = Product.objects.first()
        plant.price, plant.price_sale, plant.stock = 150000, 120000, None
        plant.save()
        url = plant.get_absolute_url()
        data = self.schema(self.client.get(url))["Product"]
        self.assertEqual(data["offers"], {
            "@type": "Offer", "price": 120000, "priceCurrency": "VND", "url": "http://testserver" + url,
        })
        self.assertNotIn("aggregateRating", data)
        for rating in (1, 4, 5):
            customer = get_user_model().objects.create_user(f"customer{rating}")
            Review.objects.create(product=plant, customer=customer, rating=rating, is_visible=rating > 1)
        for stock, status in [(2, "InStock"), (0, "OutOfStock")]:
            Product.objects.filter(pk=plant.pk).update(stock=stock)
            data = self.schema(self.client.get(url))["Product"]
            self.assertEqual(data["offers"]["availability"], "https://schema.org/" + status)
            self.assertEqual(data["aggregateRating"]["ratingValue"], 4.5)
            self.assertEqual(data["aggregateRating"]["reviewCount"], 2)

    def test_article_moves_with_its_topic_and_has_safe_json(self):
        article = Article.published().first()
        old = article.get_absolute_url()
        article.category = Topic.objects.exclude(pk=article.category_id).first()
        article.content = "<p>Chăm&nbsp;cây <em>đúng</em> cách &amp; đúng lúc.</p><h2>Bước 1</h2>"
        article.name = 'Cây xanh </script><script>alert(1)</script>'
        article.save()
        path = article.get_absolute_url()
        self.assertRedirects(self.client.get(old), path, status_code=301)
        page = self.client.get(path, secure=True)
        self.assertNotContains(page, "<script>alert(1)</script>")
        self.assertContains(page, 'property="og:type" content="article"')
        data = self.schema(page)
        post = data["BlogPosting"]
        self.assertEqual(post["url"], "https://testserver" + path)
        self.assertEqual(post["headline"], article.name)
        self.assertEqual(post["description"], "Chăm cây đúng cách & đúng lúc.")
        self.assertEqual(post["image"], "https://testserver" + photo_info(article)["url"])
        self.assertEqual(post["datePublished"], article.publish_date.isoformat())
        crumbs = data["BreadcrumbList"]["itemListElement"]
        self.assertEqual([link["item"] for link in crumbs], [
            "https://testserver" + p for p in ["/", "/cam-nang/", article.category.get_absolute_url(), path]
        ])

    def test_canonical_pagination_and_unrelated_queries(self):
        for query, canonical in [
            ("/cua-hang/?page=1", "/cua-hang/"),
            ("/cua-hang/?order=price&page=2", "/cua-hang/?page=2"),
            ("/lien-he/?cay=cay-luoi-ho", "/lien-he/"),
            ("/cam-nang/cham-soc-cay/?utm_source=share", "/cam-nang/cham-soc-cay/"),
        ]:
            page = self.client.get(query)
            self.assertContains(page, f'rel="canonical" href="http://testserver{canonical}"', count=1)
            self.assertContains(page, f'property="og:url" content="http://testserver{canonical}"')
        page = self.client.get("/cua-hang/?page=2")
        self.assertContains(page, "Trang 2 · Nopiko</title>")
        self.assertContains(page, 'href="/cua-hang/" aria-label="Trang trước"')
        for path in ["/cua-hang/?page=0", "/cua-hang/?page=abc", "/cam-nang/cham-soc-cay/?page=999"]:
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_private_pages_search_and_filters_are_not_indexable(self):
        for path in [
            "/dang-nhap/", "/quen-mat-khau/", "/gio-hang/", "/kiem-tra-don-hang/",
            "/cam-nang/tim-kiem/?keyword=sen", "/cua-hang/?keyword=sen", "/cua-hang/?planting=1",
            "/cua-hang/cay-van-phong/?maxPrice=200000", "/cua-hang/?minPrice=50000",
        ]:
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, 'name="robots" content="noindex, follow"')
                self.assertNotContains(page, 'rel="canonical"')
                self.assertNotContains(page, 'property="og:')
                self.assertNotContains(page, "application/ld+json")

    def test_sitemap_only_contains_public_current_urls(self):
        Product.objects.filter(pk=Product.objects.first().pk).update(status="draft")
        Category.objects.filter(pk=Category.objects.last().pk).update(status="draft")
        article = Article.published().first()
        Article.objects.filter(pk=article.pk).update(publish_date=timezone.now() + timedelta(days=1))
        Topic.objects.exclude(pk=article.category_id).update(status="draft")
        response = self.client.get("/sitemap.xml", secure=True)
        root = ElementTree.fromstring(response.content)
        urls = [tag.text for tag in root.findall(".//{*}loc")]
        paths = ["/", "/cua-hang/", "/cam-nang/", "/gioi-thieu/", "/chinh-sach/", "/lien-he/"]
        for queryset in [
            Product.objects.filter(status="published", category__status="published"),
            Category.objects.filter(status="published"), Topic.objects.filter(status="published"),
            Article.published(),
        ]:
            paths.extend(obj.get_absolute_url() for obj in queryset)
        self.assertCountEqual(urls, ["https://testserver" + path for path in paths])

    def test_robots_for_development_and_production(self):
        with self.settings(DEBUG=True):
            self.assertContains(self.client.get("/robots.txt"), "Disallow: /\n")
        with self.settings(DEBUG=False):
            response = self.client.get("/robots.txt", secure=True)
            self.assertContains(response, "Allow: /\nDisallow: /admin/\n")
            self.assertContains(response, "Sitemap: https://testserver/sitemap.xml")
