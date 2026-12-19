from pathlib import Path

from django import forms


class AdminImageField(forms.ImageField):
    """Dùng chung cho ảnh sản phẩm và ảnh bài viết trong Django Admin."""

    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".gif": "GIF"}
    max_bytes = 5 * 1024 * 1024
    max_pixels = 20_000_000

    def to_python(self, data):
        if data and data.size > self.max_bytes:
            raise forms.ValidationError("Ảnh không được vượt quá 5 MB.")

        # ImageField dùng Pillow để kiểm tra nội dung, kể cả khi tên tệp trông hợp lệ.
        upload = super().to_python(data)
        if upload is None:
            return None
        extension = Path(upload.name).suffix.lower()
        if self.formats.get(extension) != upload.image.format:
            raise forms.ValidationError("Đuôi tệp phải khớp với ảnh JPEG, PNG, WebP hoặc GIF.")
        if upload.image.width * upload.image.height > self.max_pixels:
            raise forms.ValidationError("Ảnh không được vượt quá 20 triệu điểm ảnh.")
        return upload
