from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from django.test import TestCase
from django.urls import reverse

from .models import Category, PlantingMethod, Product


class CatalogFilterTests(TestCase):
    fixtures = ["demo.json"]

    @patch("shop.views.catalog.SETTING_PRODUCT_TOTAL_ITEMS_PER_PAGE", 1)
    def test_long_pagination_keeps_ends_and_neighbours_with_active_filters(self):
        url = reverse("shop:shop")
        for page in (1, 29, 58):
            with self.subTest(page=page):
                response = self.client.get(url, {"order": "price", "inStock": "1", "page": page})
                pager = BeautifulSoup(response.content, "html.parser").select_one(".pagination")
                self.assertEqual(pager.select_one("[aria-current]").text, str(page))
                numbers = {int(el.text) for el in pager.find_all(["a", "span"]) if el.text.isdigit()}
                self.assertTrue({1, 58, max(1, page - 1), min(58, page + 1)} <= numbers)
                self.assertLessEqual(len(numbers), 7)
                self.assertTrue(pager.select(".pagination-gap"))
                for link in pager.select("a"):
                    query = parse_qs(urlsplit(link["href"]).query)
                    self.assertEqual(query["order"], ["price"])
                    self.assertEqual(query["inStock"], ["1"])
                    if link.text == "1":
                        self.assertNotIn("page", query)

    def test_category_form_redirects_to_the_selected_listing_without_javascript(self):
        shop = reverse("shop:shop")
        office = reverse("shop:category", args=["cay-van-phong"])
        page = self.client.get(shop, {
            "category": "cay-van-phong", "order": "price", "maxPrice": "200.000đ", "inStock": "1", "page": 2,
        })
        self.assertRedirects(page, office + "?order=price&maxPrice=200000&inStock=1")
        self.assertRedirects(self.client.get(office, {"category": "", "onSale": "1"}), shop + "?onSale=1")
        invalid = self.client.get(shop, {"category": "cay-van-phong", "minPrice": "200", "maxPrice": "100"}, follow=True)
        self.assertContains(invalid, "Chưa lọc theo giá")
        self.assertEqual(self.client.get(shop, {"category": "missing-category"}).status_code, 404)

    def test_counts_follow_filters_but_not_the_current_category_or_page(self):
        params = {
            "minPrice": "70000", "maxPrice": "300000", "planting": "1",
            "keyword": "Cây", "order": "-price", "inStock": "1",
        }
        listing = self.client.get(reverse("shop:shop"), {**params, "page": 2, "unused": "x"})
        links = listing.context["category_links"]
        self.assertEqual(sum(link["total"] for link in links), listing.context["product_count"])
        self.assertGreater(listing.context["product_count"], len(listing.context["items_product"]))
        for link in links:
            with self.subTest(category=link["name"]):
                query = parse_qs(urlsplit(link["url"]).query)
                self.assertEqual(query, {key: [value] for key, value in params.items()})
                page = self.client.get(link["url"])
                self.assertEqual(page.context["product_count"], link["total"])
                self.assertEqual(page.context["all_products_count"], listing.context["product_count"])
                self.assertEqual(page.context["reset_url"], "/cua-hang/?order=-price")
                self.assertEqual(parse_qs(urlsplit(page.context["all_products_url"]).query), query)

    def test_mobile_preview_counts_match_filtered_listings_without_rendering_cards(self):
        url = reverse("shop:category", args=["cay-van-phong"])
        headers = {"HX-Request": "true", "HX-Target": "filter-counts"}
        for params in ({}, {"minPrice": "100.000đ", "maxPrice": "200000", "keyword": "Cây",
                            "planting": "1", "inStock": "1", "onSale": "1"}, {"minPrice": "9000000"}):
            with self.subTest(params=params):
                listing = self.client.get(url, params).context
                preview = self.client.get(url, params, headers=headers)
                self.assertFalse(preview.templates)
                self.assertIn("HX-Target", preview.headers["Vary"])
                counts = preview.json()
                self.assertEqual(counts[""], listing["all_products_count"])
                self.assertEqual(counts["cay-van-phong"], listing["product_count"])
                for link in listing["category_links"] + listing["more_categories"]:
                    self.assertEqual(counts[link["slug"]], link["total"])

    def test_availability_discounts_and_counts_use_live_published_products(self):
        url = reverse("shop:shop")
        params = {"onSale": "1", "inStock": "1"}
        discounted = Product.objects.filter(price_sale__gt=0)
        available, sold_out, hidden = discounted.order_by("pk")[:3]
        discounted.update(stock=0)
        Product.objects.filter(pk=available.pk).update(stock=None)
        Product.objects.filter(pk=hidden.pk).update(stock=1, status="draft")
        page = self.client.get(url, params)
        self.assertEqual(list(page.context["items_product"]), [available])
        self.assertEqual(page.context["all_products_count"], 1)
        Product.objects.filter(pk=sold_out.pk).update(stock=1)
        page = self.client.get(url, params, headers={"HX-Request": "true", "HX-Target": "catalog"})
        self.assertEqual(page.context["all_products_count"], 2)
        self.assertIn(sold_out, page.context["items_product"])
        for key in params:
            self.assertContains(self.client.get(url, {key: "1"}), "noindex, follow")

    def test_more_categories_and_unpublished_options(self):
        last = Category.objects.create(name="Cây ở ban công", status="published", ordering=100, is_homepage=False)
        draft = Category.objects.create(name="Cây chưa đăng", is_homepage=False)
        method = PlantingMethod.objects.create(name="Cách trồng thử")
        Product.objects.filter(pk=22).update(category=draft)
        page = self.client.get(last.get_absolute_url(), {"planting": method.pk})
        self.assertContains(page, 'class="more-categories" open')
        self.assertTrue(page.context["more_categories"][0]["current"])
        self.assertEqual(page.context["product_count"], 0)
        self.assertEqual(page.context["all_products_count"], 57)
        self.assertNotContains(page, draft.name)
        self.assertNotContains(page, method.name)
        self.assertEqual(page.context["params"]["planting"], "")

    def test_price_input_and_recovery(self):
        url = reverse("shop:shop")
        page = self.client.get(url, {"minPrice": "190.000", "maxPrice": "190000"})
        self.assertIn(Product.objects.get(pk=22), page.context["items_product"])
        self.assertEqual(page.context["params"]["minPrice"], "190000")
        self.assertEqual(page.context["min_price"], "190.000đ")
        self.assertEqual(page.context["max_price"], "190.000đ")
        page = self.client.get(url, {"minPrice": "0đ", "maxPrice": "1.500.000 ₫"})
        self.assertEqual(page.context["params"]["minPrice"], "0")
        self.assertEqual(page.context["params"]["maxPrice"], "1500000")
        self.assertEqual(page.context["min_price"], "0đ")
        self.assertEqual(page.context["max_price"], "1.500.000đ")
        for value in ("200.000", "200.00", "20.00đ", "-1", "10000000000"):
            with self.subTest(value=value):
                page = self.client.get(url, {"minPrice": value, "maxPrice": "100000", "keyword": "Vạn"})
                self.assertContains(page, "Chưa lọc theo giá")
                self.assertContains(page, "190.000đ")
                self.assertEqual(page.context["filter_count"], 1)
