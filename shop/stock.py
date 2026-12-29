"""Các thay đổi tồn và dòng lịch sử đi cùng giao dịch của đơn hàng hoặc lần kiểm kê."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from .define import APP_VALUE_STATUS_ACTIVE
from .models.category import Category
from .models.product import Product
from .models.stock_movement import StockMovement


class InsufficientStock(Exception):
    pass


def record_order_movement(order, product_id, quantity, actor):
    # Đọc tồn sau khi UPDATE đã khóa dòng, tránh dùng tồn cũ lúc khách xem giỏ.
    after = Product.objects.values_list("stock", flat=True).get(pk=product_id)
    if quantity < 0:
        movement_type, note = StockMovement.SALE, ""
    elif order.status in ("returned", "paid_return"):
        movement_type, note = StockMovement.RETURN, order.admin_note
    else:
        movement_type, note = StockMovement.CANCEL, order.cancel_reason
    StockMovement.objects.create(
        order=order, product_id=product_id, quantity=quantity,
        movement_type=movement_type,
        stock_before=after - quantity, stock_after=after, created_by=actor,
        note=note,
    )


def deduct_stock(order, product, quantity):
    stock_filter = {"stock__isnull": True} if product.stock is None else {"stock__gte": quantity}
    # JOIN khi update trên MySQL khiến Django đọc ID trước rồi mới trừ kho.
    # Dùng truy vấn con để điều kiện tồn kho được kiểm tra ngay trong UPDATE.
    active_categories = Category.objects.filter(status=APP_VALUE_STATUS_ACTIVE)
    matching = Product.objects.filter(
        pk=product.pk, price_real=product.price_real, category_id=product.category_id, cost_price=product.cost_price,
        size=product.size, pot=product.pot,
        status=APP_VALUE_STATUS_ACTIVE, category_id__in=active_categories, **stock_filter,
    )
    if order.is_test:
        if not matching.exists():
            raise InsufficientStock
        return
    if not matching.update(stock=F("stock") - quantity):
        raise InsufficientStock
    if product.stock is not None:
        record_order_movement(order, product.pk, -quantity, order.customer)


def restore_stock(item, order, actor):
    updated = Product.objects.filter(pk=item.product_id, stock__isnull=False).update(
        stock=F("stock") + item.quantity
    )
    if updated:
        record_order_movement(order, item.product_id, item.quantity, actor)


@transaction.atomic
def change_stock(product, movement_type, quantity, note, actor, expected_stock):
    if not note.strip():
        raise ValidationError("Vui lòng nhập lý do thay đổi tồn kho.")
    if movement_type == StockMovement.RECEIVE:
        if expected_stock is None:
            raise ValidationError("Hãy kiểm kê lần đầu trước khi nhập thêm hàng.")
        if quantity <= 0:
            raise ValidationError("Số lượng nhập phải lớn hơn 0.")
        after = expected_stock + quantity
    elif movement_type == StockMovement.ADJUST:
        after = quantity
    else:
        raise ValidationError("Thao tác kho không hợp lệ.")
    if after < 0 or after > 2147483647:
        raise ValidationError("Số lượng tồn kho không hợp lệ.")
    if expected_stock == after:
        raise ValidationError("Số lượng kiểm kê trùng với tồn kho hiện tại.")
    updated = Product.objects.filter(pk=product.pk, stock=expected_stock).update(stock=after)
    if not updated:
        raise ValidationError("Tồn kho vừa thay đổi. Hãy tải lại trang và kiểm tra trước khi lưu.")
    StockMovement.objects.create(
        product=product, movement_type=movement_type, quantity=after - (expected_stock or 0),
        stock_before=expected_stock, stock_after=after, note=note.strip(), created_by=actor,
    )
    product.stock = after
