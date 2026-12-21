from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase

from news.models import Article
from shop.models import Product

from .forms import AdminImageField


class AdminImageTests(TestCase):
    fixtures = ["demo.json"]

    def setUp(self):
        self.request = RequestFactory().get("/admin/")
        self.request.user = get_user_model()(is_staff=True, is_superuser=True)
        self.product = Product.objects.get(pk=22)
        with self.product.image.open() as image:
            self.content = image.read()

    def test_both_admin_forms_check_the_file_and_keep_existing_images(self):
        for obj in (self.product, Article.objects.first()):
            form = admin.site._registry[type(obj)].get_form(self.request, obj)
            field = form.base_fields["image"]
            with self.subTest(model=type(obj).__name__):
                self.assertIsInstance(field, AdminImageField)
                self.assertEqual(field.clean(None, obj.image), obj.image)
                new_file = SimpleUploadedFile(self.product.image.name, self.content)
                self.assertEqual(field.clean(new_file), new_file)
                with self.assertRaises(ValidationError):
                    field.clean(SimpleUploadedFile("anh.jpg", b"abc"))
                with self.assertRaises(ValidationError):
                    field.clean(SimpleUploadedFile("anh.gif", self.content))

    def test_size_and_pixel_limits(self):
        field = AdminImageField()
        with patch.object(field, "max_bytes", 100), self.assertRaisesMessage(ValidationError, "5 MB"):
            field.clean(SimpleUploadedFile(self.product.image.name, self.content))
        with patch.object(field, "max_pixels", 100), self.assertRaisesMessage(ValidationError, "20 triệu"):
            field.clean(SimpleUploadedFile(self.product.image.name, self.content))

    def test_truncated_jpeg_is_rejected_before_generating_webp(self):
        truncated = self.content[:len(self.content) // 2]
        with self.assertRaisesMessage(ValidationError, "Ảnh bị hỏng"):
            AdminImageField().clean(SimpleUploadedFile("cay.jpg", truncated))
