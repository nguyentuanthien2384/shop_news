import os
import secrets
import string
import uuid


def get_file_path(instance, filename):
    ext = filename.split(".")[-1]
    return os.path.join("shop/images/product/", f"{uuid.uuid4()}.{ext}")


def format_currency_vietnam(number):
    return f"{int(number):,}".replace(",", ".") + "đ"


def chunked(items, quantity_per_group):
    return [items[i : i + quantity_per_group] for i in range(0, len(items), quantity_per_group)]


def generate_order_code(length=10):
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(length))


def numeric(value, digits=10):
    return value if value.isascii() and value.isdigit() and len(value) <= digits else ""
