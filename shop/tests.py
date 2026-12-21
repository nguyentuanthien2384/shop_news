import re
from io import StringIO
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import patch
from urllib.parse import quote

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError
from django.template.loader import get_template
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from news.models import Article, Feed
from news.models import Category as Topic

from .helpers import format_currency_vietnam
from .test_helpers import checkout_data
from .models import Category, Contact, Order, OrderItem, PlantingMethod, Product, SiteSettings


@override_settings(
    LIVE_PRICES=False, LIVE_RSS=False, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
)
class ShopTests(TestCase):
    fixtures = ["demo.json"]
    customer = dict(name="Nguyễn An", phone="0900000000", email="demo@example.invalid")

    def add(self, number=2):
        return self.client.post(reverse("shop:add_to_cart"), {"id": "22", "quantity": number})

    def submit(self):
        self.add()
        return self.client.post(
            reverse("shop:checkout"), checkout_data(self.client, **self.customer, address="Hà Nội"), follow=True
        )

    def test_fixture(self):
        self.assertEqual((Product.objects.count(), Category.objects.count()), (58, 6))
        self.assertEqual(Product.planting_methods.through.objects.count(), 65)
        self.assertEqual(PlantingMethod.objects.count(), 2)
        self.assertEqual(
            (Article.objects.count(), Topic.objects.count(), Feed.objects.count()), (18, 5, 3)
        )
        self.assertFalse(Product.objects.filter(articles__isnull=True).exists())
        self.assertFalse(get_user_model().objects.exists())
        for obj in [*Product.objects.all(), *Article.objects.all()]:
            with self.subTest(pk=obj.pk), Image.open(obj.image.path) as img:
                img.verify()

    def test_repeat_setup_does_not_replace_data(self):
        Product.objects.filter(pk=22).update(name="Tên mới")
        call_command("init_demo", stdout=StringIO())
        self.assertEqual(Product.objects.get(pk=22).name, "Tên mới")

    def test_templates_and_static(self):
        for path in ["shop/templates", "news/templates", "templates"]:
            folder = settings.BASE_DIR / path
            for file in folder.rglob("*.html"):
                get_template(file.relative_to(folder).as_posix())
                for name in re.findall(
                    r"""{% static ['"]([^'"]+)""", file.read_text(encoding="utf-8")
                ):
                    self.assertTrue(finders.find(name), name)
        for path in settings.STATICFILES_DIRS:
            for asset in (
                "my_admin/js/slugify.min.js",
                "my_admin/js/general.js",
                "my_admin/css/custom.css",
            ):
                self.assertTrue((Path(path) / asset).exists(), asset)

    def test_routes(self):
        for model in [Category, Product, Topic, Article, Feed]:
            for obj in model.objects.all():
                url = obj.get_absolute_url()
                with self.subTest(url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)
        for url in [
            "/",
            "/cua-hang/",
            "/gio-hang/",
            "/lien-he/",
            "/kiem-tra-don-hang/",
            "/cam-nang/",
            "/gioi-thieu/",
            "/cam-nang/tim-kiem/",
            "/admin/login/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertRedirects(self.client.get("/news/contact.html"), "/lien-he/", status_code=301)
        self.assertContains(
            self.client.get("/"), Article.objects.latest("publish_date").get_absolute_url()
        )

    def test_old_links_preserve_search_and_pagination(self):
        for old, new in [
            ("/shop.html?page=2&order=price", "/cua-hang/?page=2&order=price"),
            ("/news/", "/cam-nang/"),
            ("/news/about.html", "/gioi-thieu/"),
            ("/news/search.html?keyword=sen", "/cam-nang/tim-kiem/?keyword=sen"),
            ("/news/cham-soc-cay.html", "/cam-nang/cham-soc-cay/"),
        ]:
            self.assertRedirects(self.client.get(old), new, status_code=301)

    def test_default_brand_and_contact_link(self):
        store = SiteSettings.current()
        self.assertEqual(store.name, "Nopiko")
        self.assertEqual(store.logo_url, "/static/ui/nopiko.svg")
        self.assertEqual(store.phone, "028 0000 6868")
        self.assertEqual(store.email, "chao@nopiko.example")
        self.assertEqual(store.address, "Đường Thảo Điền, phường An Khánh, TP. Hồ Chí Minh")
        self.assertEqual(store.hours, "08:00–18:00 hằng ngày")
        for path in ["/", "/cam-nang/", "/lien-he/", "/admin/login/"]:
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, "Nopiko</title>")
                self.assertContains(page, f'rel="icon" href="{store.logo_url}"')
                self.assertContains(page, f'<img src="{store.logo_url}"')
                self.assertNotContains(page, "zendvn.com")
                if path != "/admin/login/":
                    self.assertContains(page, 'href="tel:02800006868"')
                    self.assertContains(page, f'href="mailto:{store.email}"')
                    self.assertContains(page, store.address)
                    self.assertContains(page, store.hours)
                if path == "/lien-he/":
                    self.assertContains(page, quote(store.address, safe=""), count=2)

    def test_optional_contact_details_can_be_cleared(self):
        SiteSettings.objects.update(email="", hours="")
        page = self.client.get("/lien-he/")
        self.assertNotContains(page, "mailto:")
        self.assertContains(page, 'href="/lien-he/#loi-nhan"')
        self.assertContains(page, "Vui lòng gọi trước khi đến cửa hàng.")

    def test_store_settings_and_metadata_on_all_five_pages(self):
        store = SiteSettings.current()
        store.name = "Vườn Nhỏ"
        store.logo = "shop/images/logo/garden.png"
        store.phone = "0901 234 567"
        store.address = "Số 5 đường Hoa"
        store.email = "garden@example.invalid"
        store.hours = "Thứ hai đến thứ sáu"
        store.save()
        for path in ["/", "/cua-hang/", "/cam-nang/", "/gioi-thieu/", "/lien-he/"]:
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, "Vườn Nhỏ</title>")
                self.assertContains(page, f'rel="icon" href="{store.logo.url}"')
                self.assertContains(page, f'<img src="{store.logo.url}"', count=2)
                self.assertContains(page, 'href="tel:0901234567"')
                self.assertContains(page, store.address)
                self.assertContains(page, f'href="mailto:{store.email}"')
                self.assertContains(page, store.hours)
                self.assertNotContains(page, "ZendVN")
                self.assertNotContains(page, 'name="description" content="None')
                self.assertContains(page, f'rel="canonical" href="http://testserver{path}"')
        login = self.client.get(reverse("admin:login"))
        self.assertContains(login, "Quản trị Vườn Nhỏ</title>")
        self.assertContains(login, f'<img src="{store.logo.url}"')
        self.assertContains(login, 'href="/admin/" aria-label="Vườn Nhỏ, trang quản trị"')
        self.client.post("/lien-he/", {**self.customer, "message": "Hỏi về cây"})
        self.assertIn(store.name, mail.outbox[0].subject)
        for detail in [store.name, store.address, store.phone, store.email, store.hours]:
            self.assertIn(detail, mail.outbox[0].body)

    def test_consultation_defaults_only_for_valid_product(self):
        url = reverse("shop:contact")
        form = self.client.get(url, {"product": "28"}).context["form"]
        self.assertIn("Cây Lưỡi Hổ", form["message"].value())
        self.assertFalse(self.client.get(url, {"product": "x"}).context["form"]["message"].value())
        response = self.client.post(url + "?product=28", {"message": "Xin tư vấn"})
        self.assertEqual(response.context["form"]["message"].value(), "Xin tư vấn")

    def test_store_admin_edits_one_configuration(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        store = SiteSettings.current()
        store.save()
        self.assertEqual(self.client.get(reverse("admin:shop_sitesettings_add")).status_code, 403)
        url = reverse("admin:shop_sitesettings_change", args=[store.pk])
        self.assertContains(self.client.get(url), 'name="logo"')
        self.assertContains(self.client.get(reverse("admin:news_article_add")), 'name="products"')

    def test_catalog_filters(self):
        response = self.client.get(
            "/cua-hang/", {"minPrice": 70000, "maxPrice": 300000, "order": "price", "planting": "1"}
        )
        products = response.context["items_product"]
        prices = [product.price_real for product in products]
        self.assertTrue(prices)
        self.assertEqual(prices, sorted(prices))
        self.assertTrue(all(70000 <= price <= 300000 for price in prices))
        self.assertTrue(all(item.planting_methods.filter(pk=1).exists() for item in products))
        self.assertEqual(self.client.get("/cua-hang/?page=2").context["items_product"].number, 2)
        self.assertContains(self.client.get("/cua-hang/?keyword=Vạn"), "highlight")
        self.assertEqual(
            self.client.get("/cua-hang/?minPrice=x&maxPrice=-1&planting=x").status_code, 200
        )
        self.assertEqual(format_currency_vietnam(3456000), "3.456.000đ")

    def test_cart(self):
        self.assertRedirects(self.client.get("/thanh-toan/"), "/gio-hang/")
        self.add()
        self.assertContains(self.client.get("/gio-hang/"), "380.000đ")
        for action, number in [("increase", 3), ("decrease", 2), ("delete", 0)]:
            self.client.post("/cap-nhat-gio-hang/", {"productId": "22", "action": action})
            self.assertEqual(self.client.session["cart"].get("22", 0), number)

    def test_invalid_or_removed_items(self):
        for n in ["", "abc", "0", "-1", "1000"]:
            self.add(n)
            self.assertFalse(self.client.session.get("cart"))
        self.add()
        Product.objects.filter(pk=22).update(status="draft")
        self.assertRedirects(self.client.get("/thanh-toan/"), "/gio-hang/")
        self.assertFalse(self.client.session.get("cart"))
        self.assertEqual(self.add().status_code, 404)
        self.assertEqual(self.client.get("/cap-nhat-gio-hang/").status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True).post("/them-vao-gio-hang/").status_code, 403
        )

    def test_checkout_order_mail_lookup(self):
        response = self.submit()
        order = Order.objects.get()
        self.assertContains(response, order.code)
        self.assertEqual((order.total, order.quantity), (380000, 2))
        self.assertEqual(order.orderitem_set.get().price, 190000)
        self.assertFalse(self.client.session.get("cart"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.code, mail.outbox[0].body)
        self.assertIn("380.000đ", mail.outbox[0].body)
        self.assertIn('href="mailto:chao@nopiko.example"', mail.outbox[0].body)
        self.assertIn('href="tel:02800006868"', mail.outbox[0].body)
        lookup = self.client.post("/kiem-tra-don-hang/", {"code": order.code.lower()})
        self.assertContains(lookup, "Chờ xác nhận")
        self.assertContains(lookup, "Hà Nội")
        other = Client().post("/kiem-tra-don-hang/", {"code": order.code})
        self.assertContains(other, "Chờ xác nhận")
        self.assertNotContains(other, "Hà Nội")
        self.assertContains(
            self.client.post("/kiem-tra-don-hang/", {"code": "0"}), "Không tìm thấy"
        )

    def test_order_rollback(self):
        self.add()
        with (
            patch.object(OrderItem.objects, "bulk_create", side_effect=IntegrityError),
            self.assertRaises(IntegrityError),
        ):
            self.client.post("/thanh-toan/", checkout_data(self.client, **self.customer, address="Hà Nội"))
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.client.session.get("cart"))

    def test_invalid_checkout(self):
        self.add()
        response = self.client.post("/thanh-toan/", {"name": "Thử", "email": "abc"})
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.client.session.get("cart"))

    @patch("shop.send_mail.EmailMessage.send", side_effect=OSError)
    def test_mail_failure_keeps_order(self, send):
        with self.assertLogs("shop.send_mail", "WARNING"):
            response = self.submit()
        self.assertContains(response, Order.objects.get().code)
        self.assertContains(response, "Chưa gửi được email")

    def test_consultation_survives_a_form_error_and_skips_unpublished_products(self):
        plant = Product.objects.get(pk=22)
        url = "/lien-he/?cay=" + plant.slug
        response = self.client.get(url)
        self.assertContains(response, plant.get_absolute_url())
        self.assertContains(response, f"Mình cần tư vấn về {plant.name}")
        response = self.client.post(url, {**self.customer, "phone": "123", "message": "Cây này ưa sáng không?"})
        self.assertContains(response, plant.get_absolute_url())
        self.assertContains(response, "Cây này ưa sáng không?")
        self.assertFalse(Contact.objects.exists())
        Product.objects.filter(pk=plant.pk).update(status="draft")
        self.assertNotContains(self.client.get(url), 'class="consultation"')

    def test_contact(self):
        response = self.client.post(
            "/lien-he/", {**self.customer, "message": "Xin chào <An>"}, follow=True
        )
        self.assertContains(response, "Cảm ơn bạn đã liên hệ")
        self.assertFalse(Contact.objects.get().contacted)
        self.assertIn("&lt;An&gt;", mail.outbox[0].body)

    def test_admin(self):
        password = token_urlsafe()
        user = get_user_model().objects.create_superuser("demo", "admin@example.invalid", password)
        self.assertTrue(self.client.login(username=user.username, password=password))
        for model in (Product, Category, Order, PlantingMethod, Contact, Article, Topic, Feed):
            name = model._meta.label_lower.replace(".", "_")
            self.assertEqual(self.client.get(reverse(f"admin:{name}_changelist")).status_code, 200)
        self.assertContains(self.client.get("/admin/shop/product/22/change/"), "tinymce")
        self.assertEqual(self.client.get("/admin/news/article/add/").status_code, 200)

    def test_finished_orders_count_once(self):
        self.submit()
        order = Order.objects.get()
        initial = Product.objects.get(pk=22).total_sold
        for status, delta in [("finish", 2), ("finish", 2), ("delivery", 0), ("finish", 2)]:
            order.status = status
            admin.site._registry[Order].save_model(None, order, None, True)
            self.assertEqual(Product.objects.get(pk=22).total_sold, initial + delta)
