from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.utils.html import escape

from mysite.seo import article_intro
from news.models import Article, Category as Topic

from .models import Category, Product


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class DemoContentTests(TestCase):
    fixtures = ["demo.json"]

    def test_unique_content_and_public_links(self):
        products = Product.objects.all()
        guides = Article.published()
        self.assertEqual(len({p.summary for p in products}), products.count())
        self.assertEqual(len({p.content for p in products}), products.count())
        self.assertEqual(len({article_intro(a.content) for a in guides}), guides.count())
        self.assertEqual(set(guides.values_list("products", flat=True)), {p.pk for p in products})
        for p in products:
            self.assertIn("<h3>", p.content)
            self.assertNotIn("<h1", p.content)
        for a in guides:
            self.assertTrue(a.content.startswith("<p>"))
            self.assertIn("<h2>", a.content)
            self.assertNotIn("<h1", a.content)

    def test_category_intros_and_manual_metadata(self):
        for obj in [*Category.objects.all(), *Topic.objects.all()]:
            with self.subTest(category=obj.name):
                self.assertTrue(obj.description)
                page = self.client.get(obj.get_absolute_url())
                self.assertContains(page, f'{escape(obj.description)}</p>')
                self.assertContains(page, f'name="description" content="{escape(obj.description)}"')
        obj.seo_description = "Mô tả chỉ dùng để chia sẻ"
        obj.save()
        page = self.client.get(obj.get_absolute_url())
        self.assertContains(page, f'{escape(obj.description)}</p>')
        self.assertContains(page, f'name="description" content="{obj.seo_description}"')

    def test_guide_intro_on_cards_and_detail(self):
        article = Article.published().first()
        intro = article_intro(article.content)
        page = self.client.get(article.category.get_absolute_url())
        self.assertContains(page, f"<p>{escape(intro)}</p>")
        detail = self.client.get(article.get_absolute_url())
        self.assertContains(detail, f'name="description" content="{escape(intro)}"')

    def test_update_preserves_local_edits_and_stops_on_custom_copy(self):
        product = Product.objects.get(slug="cay-luoi-ho")
        Product.objects.filter(pk=product.pk).update(stock=8, seo_title="Tên SEO riêng")
        Category.objects.filter(pk=product.category_id).update(description="")
        command = "shop.management.commands.update_demo_content.backup_database"
        with patch(command) as backup:
            call_command("update_demo_content", stdout=StringIO())
            backup.assert_not_called()
            self.assertFalse(product.category.description)
            call_command("update_demo_content", apply=True, stdout=StringIO())
            call_command("update_demo_content", apply=True, stdout=StringIO())
            backup.assert_called_once()
            product.refresh_from_db()
            self.assertEqual((product.stock, product.seo_title), (8, "Tên SEO riêng"))
            self.assertTrue(product.category.description)
            Product.objects.filter(pk=product.pk).update(summary="Bản viết riêng")
            with self.assertRaises(CommandError):
                call_command("update_demo_content", apply=True, stdout=StringIO())
            backup.assert_called_once()
            product.refresh_from_db()
            self.assertEqual(product.summary, "Bản viết riêng")
