import json
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction

from news.models import Article, Feed
from news.models import Category as NewsCategory
from shop.models import Category, Contact, Order, PlantingMethod, Product


class Command(BaseCommand):
    help = "Nạp dữ liệu mẫu khi các bảng ứng dụng còn trống."

    @transaction.atomic
    def handle(self, *args, **options):
        tables = (Category, Product, PlantingMethod, NewsCategory, Article, Feed, Order, Contact)
        if any(model.objects.exists() for model in tables):
            self.stdout.write("Đã có dữ liệu. Bỏ qua bước nạp mẫu để giữ nguyên thay đổi.")
            return
        data = settings.BASE_DIR / "fixtures" / "demo.json"
        for row in json.loads(data.read_text(encoding="utf-8")):
            image = row["fields"].get("image")
            if image and not (Path(settings.MEDIA_ROOT) / image).is_file():
                raise CommandError(f"Thiếu ảnh {image}. Hãy giải nén lại thư mục media từ bản gốc.")
        call_command("loaddata", str(data), verbosity=options["verbosity"])
        self.stdout.write(self.style.SUCCESS("Đã nạp dữ liệu mẫu của Cửa hàng và Tin tức."))
