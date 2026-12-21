from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Product, Review


class ReviewTests(TestCase):
    fixtures = ["demo.json"]

    @classmethod
    def setUpTestData(cls):
        cls.customer = get_user_model().objects.create_user("an")
        cls.other = get_user_model().objects.create_user("binh")
        cls.product = Product.objects.get(pk=22)
        cls.url = cls.product.get_absolute_url()

    def test_only_customers_can_post_to_published_products(self):
        self.assertContains(self.client.get(self.url), "Đăng nhập để đánh giá")
        self.assertRedirects(
            self.client.post(self.url, {"rating": 4}),
            reverse("shop:login", query={"next": self.url}),
        )
        self.client.force_login(get_user_model().objects.create_user("staff", is_staff=True))
        self.assertEqual(self.client.post(self.url, {"rating": 4}).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer)
        self.assertEqual(csrf_client.post(self.url, {"rating": 4}).status_code, 403)
        self.client.force_login(self.customer)
        Product.objects.filter(pk=self.product.pk).update(status="draft")
        self.assertEqual(self.client.post(self.url, {"rating": 4}).status_code, 404)
        self.assertFalse(Review.objects.exists())

    def test_catalog_cards_only_count_visible_reviews(self):
        Review.objects.create(product=self.product, customer=self.customer, rating=4)
        Review.objects.create(product=self.product, customer=self.other, rating=1, is_visible=False)
        url = reverse("shop:shop", query={"keyword": self.product.name})
        response = self.client.get(url)
        card = next(item for item in response.context["items_product"] if item.pk == self.product.pk)
        self.assertEqual((card.card_reviews, card.card_rating), (1, 4))
        self.assertContains(response, "1 đánh giá")
        Review.objects.update(is_visible=False)
        self.assertNotContains(self.client.get(url), 'class="card-rating"')

    def test_create_edit_and_average_only_public_reviews(self):
        self.client.force_login(self.customer)
        data = {"rating": 3, "comment": "Cây xanh", "customer": self.other.pk, "product": 1}
        self.assertRedirects(self.client.post(self.url, data), self.url + "#reviews")
        review = Review.objects.get()
        self.assertEqual((review.customer, review.product), (self.customer, self.product))
        self.client.post(self.url, {"rating": 4, "comment": "<b>Rất đẹp</b>"})
        self.assertEqual(Review.objects.get().pk, review.pk)
        self.client.force_login(self.other)
        self.client.post(self.url, {"rating": 5})
        public = Client().get(self.url)
        self.assertContains(public, "&lt;b&gt;Rất đẹp&lt;/b&gt;")
        self.assertContains(public, "2 đánh giá")
        self.assertEqual(public.context["average_rating"], 4.5)
        Review.objects.filter(customer=self.other).update(is_visible=False)
        self.client.post(self.url, {"rating": 1, "comment": "Đã ẩn", "is_visible": True})
        public = Client().get(self.url)
        self.assertNotContains(public, "Đã ẩn")
        self.assertContains(public, "1 đánh giá")
        self.assertEqual(public.context["average_rating"], 4)

    def test_invalid_review_does_not_overwrite_existing_rating(self):
        self.client.force_login(self.customer)
        self.client.post(self.url, {"rating": 5})
        for data in ({"rating": 0}, {"rating": 6}, {"rating": 4, "comment": "x" * 1001}):
            response = self.client.post(self.url, data)
            self.assertTrue(response.context["review_form"].errors)
            self.assertEqual(Review.objects.get().rating, 5)
