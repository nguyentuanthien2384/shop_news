import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from mysite.images import make_versions, versions_ready
from news.models import Article
from shop.define import APP_VALUE_STATUS_ACTIVE
from shop.management.backups import backup_database
from shop.models import Product


def backup_images(files):
    directory = settings.DATA_DIR / "backups"
    directory.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=directory, prefix="before-images-", suffix=".zip", delete=False) as tmp:
        with ZipFile(tmp, "w") as archive:
            for image in files:
                archive.write(image.path, image.name)
    return tmp.name


class Command(BaseCommand):
    help = "Kiểm tra ảnh của cửa hàng và Cẩm nang. Dùng --apply để sao lưu và tạo các kích thước còn thiếu."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Ghi thay đổi.")

    @transaction.atomic
    def handle(self, *args, **options):
        fixtures = settings.BASE_DIR / "fixtures"
        rows = json.loads((fixtures / "demo.json").read_text(encoding="utf-8"))
        samples = {(r["model"], r["pk"]): r["fields"] for r in rows if "image" in r["fields"]}
        legacy = json.loads((fixtures / "legacy_images.json").read_text(encoding="utf-8"))
        pending = []
        products = Product.objects.filter(status=APP_VALUE_STATUS_ACTIVE, category__status=APP_VALUE_STATUS_ACTIVE)
        for records in (products, Article.published()):
            label = records.model._meta.label_lower
            for item in records:
                sample = samples.get((label, item.pk))
                image = item.image
                if not image or not image.storage.exists(image.name):
                    self.stderr.write(f"Thiếu ảnh của {item}. Giữ nguyên bản ghi.")
                    continue
                update = {}
                if sample and item.slug == sample["slug"] and f"{label}.{item.pk}" in legacy:
                    old_name, checksum = legacy[f"{label}.{item.pk}"]
                    # Chỉ đổi ảnh nếu cả đường dẫn và nội dung vẫn đúng bản mẫu cũ.
                    if image.name == old_name and hashlib.sha256(Path(image.path).read_bytes()).hexdigest() == checksum:
                        update["image"] = sample["image"]
                        if not image.storage.exists(update["image"]):
                            raise CommandError(f"Thiếu ảnh mẫu mới {update['image']}.")
                    if (update or image.name == sample["image"]) and not item.image_alt:
                        update["image_alt"] = sample["image_alt"]
                if update or not versions_ready(image):
                    pending.append((item, update))

        self.stdout.write(f"{len(pending)} ảnh cần xử lý.")
        if not pending or not options["apply"]:
            return
        backup_database("default", "before-images", self.stdout, options["verbosity"])
        archive = backup_images(item.image for item, _ in pending)
        self.stdout.write(f"Đã sao lưu ảnh vào {archive}")
        for item, update in pending:
            if update:
                # Không kích hoạt django-cleanup cho ảnh cũ khi chuyển bộ mẫu.
                type(item).objects.filter(pk=item.pk).update(**update)
                if "image" in update:
                    item.image = update["image"]
            if not versions_ready(item.image):
                try:
                    make_versions(item.image)
                except (OSError, ValueError) as exc:
                    raise CommandError(f"Không thể tạo ảnh từ {item.image.name}. {exc}") from exc
        self.stdout.write(self.style.SUCCESS("Đã tối ưu hình ảnh."))
