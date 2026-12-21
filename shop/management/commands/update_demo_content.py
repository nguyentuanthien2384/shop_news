import hashlib
import json
from unicodedata import normalize

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from news.models import Article, Category as Topic
from shop.management.backups import backup_database
from shop.models import Category, Product


# Dấu kiểm tra của nội dung mẫu trước đợt biên tập. Dừng nếu người dùng đã sửa.
# Mỗi khóa là ID dưới dạng chuỗi, giá trị là [summary, content] hoặc [content, danh sách ID cây].
ORIGINAL = {
    Product: "15b0e29c4dd2f208960f9763d5805dcfbc741f8ed3c3dbacda5f8f2679c7c507",
    Article: "564ca49975ae17bda99d1cff98b7052823c37a8c3f005f6c466029067c527393",
}


def changes_for(model, rows):
    sample = {r["pk"]: r["fields"] for r in rows if r["model"] == model._meta.label_lower}
    objects = model.objects.filter(pk__in=sample)
    if model is Article:
        objects = objects.prefetch_related("products")
    existing = {obj.pk: obj for obj in objects}
    if existing.keys() != sample.keys():
        raise CommandError(f"Thiếu dữ liệu mẫu {model._meta.label}. Hãy kiểm tra lại bản đang dùng.")

    before = {}
    changes = []
    for pk, fields in sample.items():
        obj = existing[pk]
        if obj.slug != fields["slug"] or normalize("NFC", obj.name) != fields["name"]:
            raise CommandError(f"{obj} không khớp tên hoặc slug mẫu. Giữ nguyên dữ liệu.")
        update = {}
        links = None
        if model is Product:
            before[str(pk)] = [obj.summary, obj.content]
            update = {key: fields[key] for key in ("name", "summary", "content")}
        elif model is Article:
            ids = sorted(p.pk for p in obj.products.all())
            before[str(pk)] = [obj.content, ids]
            update["content"] = fields["content"]
            if ids != sorted(fields["products"]):
                links = fields["products"]
        elif not obj.description:
            update["description"] = fields["description"]
        for key in ("seo_title", "seo_description"):
            if fields.get(key) and not getattr(obj, key):
                update[key] = fields[key]
        update = {key: value for key, value in update.items() if getattr(obj, key) != value}
        if update or links is not None:
            changes.append((obj, update, links))

    if model in ORIGINAL and any(
        "content" in update or "summary" in update or links is not None
        for _, update, links in changes
    ):
        data = json.dumps(before, sort_keys=True, ensure_ascii=False).encode()
        if hashlib.sha256(data).hexdigest() != ORIGINAL[model]:
            raise CommandError(f"{model._meta.label} đã được biên tập riêng. Dừng để tránh ghi đè.")
    return changes


class Command(BaseCommand):
    help = "Kiểm tra cập nhật nội dung mẫu. Thêm --apply để sao lưu và ghi thay đổi."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Ghi thay đổi vào cơ sở dữ liệu.")

    @transaction.atomic
    def handle(self, *args, **options):
        path = settings.BASE_DIR / "fixtures" / "demo.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        changes = []
        for model in (Category, Topic, Product, Article):
            pending = changes_for(model, rows)
            self.stdout.write(f"{model._meta.label} · {len(pending)} mục cần cập nhật")
            changes.extend(pending)
        if not changes:
            self.stdout.write("Nội dung đã đồng bộ.")
            return
        if not options["apply"]:
            self.stdout.write("Chưa ghi thay đổi. Dùng --apply để cập nhật.")
            return
        backup_database("default", "before-content", self.stdout, options["verbosity"])
        for obj, update, links in changes:
            if update:
                # Bỏ qua save() để không tính lại giá hay thay đổi slug.
                type(obj).objects.filter(pk=obj.pk).update(**update)
            if links is not None:
                obj.products.set(links)
        self.stdout.write(self.style.SUCCESS(f"Đã cập nhật {len(changes)} mục."))
