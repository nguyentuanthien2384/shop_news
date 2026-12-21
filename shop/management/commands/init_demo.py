import json
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction

from mysite.images import make_versions, versions_ready
from news.models import Article, Feed
from news.models import Category as NewsCategory
from shop.management.backups import backup_database
from shop.models import Category, Contact, Order, PlantingMethod, Product


class Command(BaseCommand):
    help = "Nạp dữ liệu mẫu khi các bảng ứng dụng còn trống."

    def add_arguments(self, parser):
        parser.add_argument("--guides", action="store_true", help="Chuyển bộ tin mẫu cũ sang cẩm nang cây cảnh.")

    @transaction.atomic
    def handle(self, *args, **options):
        tables = (Category, Product, PlantingMethod, NewsCategory, Article, Feed, Order, Contact)
        if not options["guides"] and any(model.objects.exists() for model in tables):
            self.stdout.write("Đã có dữ liệu. Bỏ qua bước nạp mẫu để giữ nguyên thay đổi.")
            return
        data = settings.BASE_DIR / "fixtures" / "demo.json"
        rows = json.loads(data.read_text(encoding="utf-8"))
        for row in rows:
            image = row["fields"].get("image")
            if image and not (Path(settings.MEDIA_ROOT) / image).is_file():
                raise CommandError(f"Thiếu ảnh {image}. Hãy giải nén lại thư mục media từ bản gốc.")
        if options["guides"]:
            self.upgrade_guides(rows, options["verbosity"])
        else:
            call_command("loaddata", str(data), verbosity=options["verbosity"])
        for model in (Product, Article):
            sample = {row["fields"]["image"] for row in rows if row["model"] == model._meta.label_lower}
            for item in model.objects.filter(image__in=sample):
                if not versions_ready(item.image):
                    make_versions(item.image)
        self.stdout.write(self.style.SUCCESS("Đã nạp dữ liệu mẫu của Cửa hàng và Cẩm nang."))

    def upgrade_guides(self, rows, verbosity):
        # Chỉ chuyển bộ mẫu cũ. Không nạp lại sản phẩm, giá, tồn kho hoặc đơn hàng.
        topics = {"the-thao", "kinh-doanh", "khoa-hoc", "chinh-tri"}
        sample = {(r["pk"], r["fields"]["slug"]) for r in rows if r["model"] == "shop.product"}
        if (
            set(NewsCategory.objects.values_list("slug", flat=True)) != topics
            or NewsCategory.objects.filter(pk__gte=6).exists()
            or set(Article.objects.values_list("pk", flat=True)) != set(range(2, 17))
            or not sample.issubset(Product.objects.values_list("pk", "slug"))
        ):
            raise CommandError("Dữ liệu không khớp bộ mẫu cũ hoặc đã có cẩm nang. Giữ nguyên dữ liệu.")

        backup_database("default", "before-guides", self.stdout, verbosity)
        NewsCategory.objects.filter(slug__in=topics).update(status="draft", is_homepage=False)
        guides = [r for r in rows if r["model"] in ("news.category", "news.article")]
        for item in serializers.deserialize("python", guides):
            item.save()
        for row in rows:
            if row["model"] == "shop.category":
                fields = row["fields"]
                Category.objects.filter(pk=row["pk"], slug=fields["slug"]).update(name=fields["name"])
