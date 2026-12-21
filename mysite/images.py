"""Ảnh gốc và các bản hiển thị trên bộ lưu trữ media của dự án."""

from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from django.core.cache import cache
from django.core.files.images import get_image_dimensions
from django.db import models
from django.dispatch import receiver
from django.templatetags.static import static
from django_cleanup.signals import cleanup_post_delete
from PIL import Image, ImageOps

from .slugs import SEOModel


PRODUCT = (160, 480, 1000)
ARTICLE = (240, 640, 1200)


def image_path(instance, filename):
    folder = "shop/images/product" if instance._meta.model_name == "product" else "news/images/article"
    slug = instance.slug or instance.new_slug(instance.name)
    return f"{folder}/{slug}/{slug[:70]}-{uuid4().hex[:10]}-original{Path(filename).suffix.lower()}"


def sizes_for(image):
    return PRODUCT if image.field.model._meta.model_name == "product" else ARTICLE


def variant(image, suffix):
    return variant_name(image.name, suffix)


def variant_name(name, suffix):
    return name.rsplit(".", 1)[0].removesuffix("-original") + "-" + suffix


def photo_key(storage, name):
    location = f"{storage.path(name)}:{storage.url(name)}"
    return "photo:" + sha256(location.encode()).hexdigest()


def versions_ready(image):
    try:
        width, _ = get_image_dimensions(image.storage.path(variant(image, "full.webp")))
    except (OSError, ValueError):
        return False
    if not width or not image.storage.exists(variant(image, "share.jpg")):
        return False
    return all(
        image.storage.exists(variant(image, f"{size}.webp"))
        for size in sizes_for(image)[:2] if size < width
    )


def make_versions(image):
    small, card, limit = sizes_for(image)
    with Image.open(image.path) as source:
        photo = ImageOps.exif_transpose(source)
    if photo.mode not in ("RGB", "RGBA"):
        photo = photo.convert("RGBA" if photo.has_transparency_data else "RGB")

    # Ảnh sản phẩm giữ trọn tán cây và chậu trong khung vuông.
    product = image.field.model._meta.model_name == "product"
    if product:
        side = min(max(photo.size), limit)
        photo = ImageOps.pad(photo, (side, side), color="#f1f4ed", method=Image.Resampling.LANCZOS)
    else:
        photo.thumbnail((limit, 1800), Image.Resampling.LANCZOS)

    for width in (small, card):
        if width < photo.width:
            height = max(1, round(photo.height * width / photo.width))
            resized = photo.resize((width, height), Image.Resampling.LANCZOS)
            resized.save(image.storage.path(variant(image, f"{width}.webp")), quality=82)
    photo.save(image.storage.path(variant(image, "full.webp")), quality=82)

    # Giữ tỷ lệ gốc khi ảnh nhỏ. Chỉ cắt bìa ngang khi đủ độ phân giải.
    if product and photo.width >= 630:
        photo = ImageOps.pad(photo, (1200, 630), color="#f1f4ed", method=Image.Resampling.LANCZOS)
    elif photo.width >= 1200 and photo.height >= 630:
        photo = ImageOps.fit(photo, (1200, 630), method=Image.Resampling.LANCZOS)
    if photo.mode == "RGBA":
        canvas = Image.new("RGB", photo.size, "#f1f4ed")
        canvas.paste(photo, mask=photo.getchannel("A"))
        photo = canvas
    photo.save(image.storage.path(variant(image, "share.jpg")), quality=85, optimize=True)
    cache.delete(photo_key(image.storage, image.name))


@receiver(cleanup_post_delete)
def remove_versions(sender, file, file_name, success, **kwargs):
    # django-cleanup chỉ xóa ảnh cũ sau khi giao dịch thay ảnh đã thành công.
    if success and sender._meta.label_lower in ("shop.product", "news.article") and "-original." in file_name:
        cache.delete(photo_key(file.storage, file_name))
        small, card, _ = sizes_for(file)
        for suffix in (f"{small}.webp", f"{card}.webp", "full.webp", "share.jpg"):
            file.storage.delete(variant_name(file_name, suffix))


class ImagePage(SEOModel):
    image = models.ImageField("Hình ảnh", upload_to=image_path, max_length=255)
    image_alt = models.CharField(
        "Mô tả hình ảnh", max_length=150, blank=True,
        help_text="Mô tả ngắn nội dung ảnh. Để trống để dùng tên sản phẩm hoặc bài viết.",
    )

    class Meta:
        abstract = True

    @property
    def is_illustration(self):
        return "-illustration-original." in self.image.name if self.image else False

    def save(self, *args, **kwargs):
        uploaded = self.image and not self.image._committed
        super().save(*args, **kwargs)
        if uploaded and self.image._committed:
            make_versions(self.image)


def photo_info(item, request=None):
    if request is None:
        return read_photo(item)
    # Trang chi tiết và SEO dùng chung kết quả trong một lần tải.
    images = request.__dict__.setdefault("_page_images", {})
    key = (item._meta.label_lower, item.pk, item.image.name)
    if key not in images:
        images[key] = read_photo(item)
    return images[key]


def read_photo(item):
    """Chỉ đọc ảnh có sẵn. Dùng bản gốc trong lúc nâng cấp dữ liệu cũ."""
    image = item.image
    alt = item.image_alt.strip() or item.name
    if image:
        storage = image.storage
        full = variant(image, "full.webp")
        key = photo_key(storage, image.name)
        # Một lần kiểm tra thư mục thay cho việc mở ảnh và kiểm tra từng tệp.
        # Việc xóa hoặc tạo lại ảnh thu nhỏ cũng làm thay đổi mốc này.
        try:
            modified = Path(image.path).parent.stat().st_mtime_ns
        except OSError:
            modified = None
        stamp, saved = cache.get(key, (None, None))
        if modified is not None and stamp == modified:
            return {**saved, "alt": alt}
        for name in (full, image.name):
            try:
                width, height = get_image_dimensions(storage.path(name))
            except (OSError, ValueError):
                continue
            if not width or not height:
                continue
            sources = {}
            if name == full:
                for size in sizes_for(image)[:2]:
                    path = variant(image, f"{size}.webp")
                    if size < width and storage.exists(path):
                        sources[size] = storage.url(path)
            sources[width] = storage.url(name)
            share = variant(image, "share.jpg")
            info = {
                "url": sources[width], "sources": sources, "width": width, "height": height,
                "share": storage.url(share) if name == full and storage.exists(share) else sources[width],
            }
            if name == full and modified is not None:
                cache.set(key, (modified, info), 86400)
            return {**info, "alt": alt}
    placeholder = static("ui/plant-care.webp")
    return {
        "url": placeholder, "share": placeholder, "width": 1402, "height": 1122,
        "sources": {1402: placeholder}, "alt": "Ảnh minh họa chăm sóc cây", "missing": True,
    }
