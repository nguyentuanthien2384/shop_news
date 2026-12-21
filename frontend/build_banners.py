"""Chạy lại khi thay ảnh gốc của Trang chủ, Giới thiệu hoặc Liên hệ."""

from pathlib import Path

from PIL import Image


def build():
    folder = Path(__file__).resolve().parents[1] / "static" / "ui"
    for name in ("garden", "store-contact", "store-veranda", "plant-care"):
        widths = (720, 1200, 1440) if name in ("garden", "store-contact") else (480, 800, 1120)
        with Image.open(folder / f"{name}.webp") as original:
            for width in widths:
                height = round(original.height * width / original.width)
                resized = original.resize((width, height), Image.Resampling.LANCZOS)
                resized.save(folder / f"{name}-{width}.webp", quality=82, method=6)


if __name__ == "__main__":
    build()
