from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from news.models import Feed

from .forms import CheckoutForm, ContactForm, CustomerProfileForm
from .models import Contact, Order, Product


class ValidationTests(TestCase):
    fixtures = ["demo.json"]
    details = {
        "name": "Nguyễn An", "phone": "+84 912-345-678", "email": "test@example.invalid",
        "address": "Đà Nẵng", "message": "Xin chào",
    }

    def test_shared_phone_validation(self):
        for form in (CheckoutForm, ContactForm, CustomerProfileForm):
            with self.subTest(form=form):
                self.assertTrue(form(self.details).is_valid())
                for phone in ("123", "1234567890123456", "090123456x"):
                    self.assertIn("phone", form({**self.details, "phone": phone}).errors)
        self.assertTrue(CustomerProfileForm({"phone": ""}).is_valid())
        self.assertIn("phone", CheckoutForm({**self.details, "phone": ""}).errors)

    def test_invalid_checkout_and_contact_keep_cart_and_send_no_mail(self):
        self.client.post(reverse("shop:add_to_cart"), {"id": 22, "quantity": 2})
        for name, field, value in [
            ("checkout", "address", "a" * 501),
            ("checkout", "note", "a" * 501),
            ("contact", "message", "a" * 2001),
            ("checkout", "phone", "sai"),
            ("contact", "phone", "sai"),
        ]:
            response = self.client.post(reverse("shop:" + name), {**self.details, field: value})
            self.assertIn(field, response.context["form"].errors)
            self.assertContains(response, "error-message")
        self.assertIn("address", CustomerProfileForm({"address": "a" * 501}).errors)
        self.assertEqual(self.client.session["cart"], {"22": 2})
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Contact.objects.exists())
        self.assertFalse(mail.outbox)

    def test_admin_rejects_invalid_prices_and_feed_links(self):
        product = Product.objects.get(pk=22)
        product.full_clean()
        for price, sale, field in [(0, None, "price"), (10, -1, "price_sale"), (10, 11, "price_sale")]:
            product.price, product.price_sale = price, sale
            with self.assertRaises(ValidationError) as error:
                product.full_clean()
            self.assertIn(field, error.exception.message_dict)
        feed = Feed.objects.first()
        feed.full_clean()
        feed.link = "địa chỉ không hợp lệ"
        with self.assertRaises(ValidationError) as error:
            feed.full_clean()
        self.assertIn("link", error.exception.message_dict)
