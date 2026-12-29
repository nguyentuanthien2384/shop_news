import json
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from django.views.static import serve
from PIL import Image

from news.models import Article, Category as Topic
from shop.models import Category, Product

from . import images
from .images import photo_info, variant, versions_ready


def upload(width, height, *, rotated=False):
    data = BytesIO()
    exif = Image.Exif()
    if rotated:
        exif[274] = 6
    Image.new("RGB", (width, height), "green").save(data, "JPEG", exif=exif)
    return SimpleUploadedFile("cây mới.JPG", data.getvalue(), "image/jpeg")


@override_settings(LIVE_PRICES=False, LIVE_RSS=False)
class ImageTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(override_settings(MEDIA_ROOT=self.root / "media", DATA_DIR=self.root))
        self.category = Category.objects.create(name="Cây treo", is_homepage=True, status="published")

    def plant(self, **kwargs):
        return Product.objects.create(
            name="Cây Đô La", special=False, category=self.category, price=98000, status="published", **kwargs,
        )

    def test_product_sizes_alt_and_cleanup_when_replacing_original(self):
        plant = self.plant(image=upload(1200, 900), image_alt="  Cây treo bên cửa  ")
        self.assertTrue(plant.image.name.startswith("shop/images/product/cay-do-la/cay-do-la-"))
        self.assertTrue(plant.image.name.endswith("-original.jpg"))
        original = Path(plant.image.path)
        with Image.open(original) as source:
            self.assertEqual(source.size, (1200, 900))
        info = photo_info(plant)
        self.assertEqual(info["alt"], "Cây treo bên cửa")
        self.assertEqual(list(info["sources"]), [160, 480, 1000])
        request = RequestFactory().get(info["url"])
        response = serve(request, variant(plant.image, "full.webp"), document_root=settings.MEDIA_ROOT)
        # RequestFactory không mở phiên HTTP. Chỉ đóng tệp, tránh phát request_finished giữa giao dịch test.
        with closing(response.file_to_stream):
            self.assertEqual(response["Content-Type"], "image/webp")
        for suffix, size in [("160.webp", (160, 160)), ("480.webp", (480, 480)),
                             ("full.webp", (1000, 1000)), ("share.jpg", (1200, 630))]:
            with Image.open(Path(settings.MEDIA_ROOT) / variant(plant.image, suffix)) as image:
                self.assertEqual(image.size, size)
        path = plant.get_absolute_url()
        page = self.client.get(path, secure=True)
        self.assertContains(page, f'property="og:image" content="https://testserver{info["share"]}"')
        self.assertContains(page, f'name="twitter:image" content="https://testserver{info["share"]}"')
        self.assertContains(page, 'property="og:image:alt" content="Cây treo bên cửa"')
        self.assertContains(page, f'"image": "https://testserver{info["url"]}"')
        old_files = list(original.parent.iterdir())
        plant.image = upload(150, 80)
        plant.image_alt = ""
        with self.captureOnCommitCallbacks(execute=True):
            plant.save()
        self.assertEqual(plant.get_absolute_url(), path)
        self.assertFalse(any(p.exists() for p in old_files))
        self.assertEqual(list(photo_info(plant)["sources"]), [150])
        self.assertEqual(photo_info(plant)["alt"], plant.name)
        self.assertTrue(versions_ready(plant.image))

    def test_image_metadata_is_shared_and_alt_stays_current(self):
        plant = self.plant(image=upload(800, 650), image_alt="Cây treo")
        with patch.object(images, "get_image_dimensions", wraps=images.get_image_dimensions) as sizes:
            page = self.client.get(plant.get_absolute_url())
            self.assertContains(page, 'alt="Cây treo"')
            self.assertEqual(sizes.call_count, 1)
            sizes.reset_mock()
            plant.image_alt = "Lá xanh bên cửa sổ"
            plant.save(update_fields=["image_alt"])
            page = self.client.get(plant.get_absolute_url())
            self.assertContains(page, 'property="og:image:alt" content="Lá xanh bên cửa sổ"')
            self.assertContains(page, 'alt="Lá xanh bên cửa sổ"')
            sizes.assert_not_called()

    def test_article_orientation_and_original_fallback(self):
        topic = Topic.objects.create(name="Đất", is_homepage=True, status="published")
        post = Article.objects.create(
            name="Khi nào thay đất?", special=False, category=topic, publish_date=timezone.now(),
            status="published", image=upload(750, 1400, rotated=True),
        )
        info = photo_info(post)
        self.assertEqual((info["width"], info["height"]), (1200, 643))
        self.assertEqual(list(info["sources"]), [240, 640, 1200])
        self.assertIn("/news/images/article/khi-nao-thay-dat/", info["url"])
        self.assertTrue(info["share"].endswith("-share.jpg"))
        post.image.storage.delete(variant(post.image, "240.webp"))
        self.assertEqual(list(photo_info(post)["sources"]), [640, 1200])
        post.image.storage.delete(variant(post.image, "share.jpg"))
        self.assertEqual(photo_info(post)["share"], info["url"])
        post.image.storage.delete(variant(post.image, "full.webp"))
        self.assertEqual(photo_info(post)["url"], post.image.url)
        post.image.storage.delete(post.image.name)
        self.assertTrue(photo_info(post)["missing"])

    def test_old_demo_path_with_custom_content_is_kept_and_backed_up_once(self):
        legacy = json.loads((settings.BASE_DIR / "fixtures/legacy_images.json").read_text(encoding="utf-8"))
        name = legacy["shop.product.22"][0]
        original = Path(settings.MEDIA_ROOT) / name
        original.parent.mkdir(parents=True)
        original.write_bytes(upload(300, 200).read())
        plant = self.plant(pk=22, slug="cay-van-loc", image=name, image_alt="Ảnh riêng")
        call_command("optimize_images", stdout=StringIO())
        self.assertFalse(versions_ready(plant.image))
        self.assertFalse((self.root / "backups").exists())
        for _ in range(2):
            call_command("optimize_images", apply=True, stdout=StringIO())
        plant.refresh_from_db()
        self.assertEqual(plant.image.name, name)
        self.assertEqual(plant.image_alt, "Ảnh riêng")
        self.assertTrue(versions_ready(plant.image))
        archive, = (self.root / "backups").glob("*.zip")
        with ZipFile(archive) as backup:
            self.assertEqual(backup.read(name), original.read_bytes())
