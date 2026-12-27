import logging
from smtplib import SMTPException
from string import Template

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.utils.html import escape

from .helpers import format_currency_vietnam
from .models import SiteSettings

template_contact = Template("""
    <p>Chào bạn.</p>
    <p>Sau đây là thông tin mà bạn đã để lại:</p>
    <p>Họ Tên: $name</p>
    <p>Email: $email</p>
    <p>Số Điện Thoại: $phone</p>
    <p>Lời Nhắn: $message</p>
    <p>Chúng tôi sẽ liên hệ lại với bạn trong thời gian sớm nhất!</p>
""")

template_order = Template("""
    <p>Chào bạn, cảm ơn bạn đã đặt hàng.</p>
    <p>Sau đây là thông tin đơn hàng:</p>
    <p>Mã Đơn Hàng: <b>$order_code</b></p>
    <p>Họ Tên: $name</p>
    <p>Email: $email</p>
    <p>Số Điện Thoại: $phone</p>
    <p>Địa Chỉ: $address</p>
    $note
    <p>Tạm tính: $subtotal</p>
    $coupon_details
    <p>Phí vận chuyển: $shipping</p>
    <p><b>Tổng thanh toán: $total_order</b></p>
    <p>$payment</p>
    <p>Dự kiến giao hàng trong vòng $days ngày kể từ khi đặt.</p>
    <p><b>Danh Sách Sản Phẩm:</b></p>
    <ol>
        $order_items
    </ol>
    <p>Bạn có thể kiểm tra trạng thái đơn hàng tại liên kết sau đây: <a href="$link_order_check">Kiểm tra đơn hàng</a></p>
""")

template_order_items = Template("""
    <li>$product - Số lượng: $quantity - Đơn giá: $price - Thành tiền: $total</li>
""")

template_order_status = Template("""
    <p>Chào $name,</p>
    <p>Đơn hàng <b>$order_code</b> của bạn vừa được cập nhật trạng thái:</p>
    <p>Trạng thái hiện tại: <b>$status</b></p>
    <p>Thanh toán: $payment_status</p>
    <p>Tổng thanh toán: <b>$total_order</b></p>
    <p>Bạn có thể kiểm tra chi tiết tại liên kết: <a href="$link_order_check">Kiểm tra đơn hàng</a></p>
""")

template_stock_alert = Template("""
    <p>Chào bạn,</p>
    <p>Sản phẩm <b>$product_name</b> mà bạn đã đăng ký chờ hiện đã có hàng trở lại.</p>
    <p>Giá bán hiện tại: <b>$price</b></p>
    <p><a href="$link_product">Xem sản phẩm và đặt mua</a></p>
""")

logger = logging.getLogger(__name__)


def mail_content_order(order, lines, link_order_check):
    coupon_details = ""
    if order.coupon_code:
        coupon_details = (
            f"<p>Mã {escape(order.coupon_code)}: −{format_currency_vietnam(order.discount)}</p>"
            f"<p>Sau giảm giá: {format_currency_vietnam(order.after_discount)}</p>"
        )
    items = "".join(
        template_order_items.substitute(
            product=escape(line["product"].name),
            quantity=line["quantity"],
            price=format_currency_vietnam(line["product"].price_real),
            total=format_currency_vietnam(line["item_price"]),
        )
        for line in lines
    )
    return template_order.substitute(
        order_code=order.code,
        name=escape(order.name),
        email=escape(order.email),
        phone=escape(order.phone),
        address=escape(order.address),
        note=f"<p>Ghi chú: {escape(order.note)}</p>" if order.note else "",
        subtotal=format_currency_vietnam(order.subtotal),
        coupon_details=coupon_details,
        shipping=format_currency_vietnam(order.shipping_fee) if order.shipping_fee else "Miễn phí",
        payment=escape(order.get_payment_method_display() + (
            " · Chờ thanh toán. Thư xác nhận đặt hàng này không phải biên lai thanh toán."
            if order.online_payment else ""
        )),
        days=SiteSettings.cached().delivery_days,
        total_order=format_currency_vietnam(order.total),
        order_items=items,
        link_order_check=escape(link_order_check),
    )


def mail_content_order_status(order, link_order_check):
    return template_order_status.substitute(
        order_code=order.code,
        name=escape(order.name),
        status=escape(order.status_label),
        payment_status=escape(order.payment_status),
        total_order=format_currency_vietnam(order.total),
        link_order_check=escape(link_order_check),
    )


def mail_content_contact(contact):
    return template_contact.substitute(
        name=escape(contact.name),
        email=escape(contact.email),
        phone=escape(contact.phone),
        message=escape(contact.message),
    )


def mail_content_stock_alert(product, link_product):
    return template_stock_alert.substitute(
        product_name=escape(product.name),
        price=format_currency_vietnam(product.price_real),
        link_product=escape(link_product),
    )


def send_mail(subject, content, email, *, include_bcc=True):
    store = SiteSettings.current()
    signature = render_to_string("shop/emails/signature.html", {"store": store})
    bcc = [settings.ADMIN_EMAIL_RECEIVE] if include_bcc and settings.ADMIN_EMAIL_RECEIVE else []
    message = EmailMessage(f"{store.name} - {subject}", content + signature, to=[email], bcc=bcc)
    message.content_subtype = "html"
    try:
        return bool(message.send())
    except (SMTPException, OSError, ValueError):
        logger.warning("Không gửi được email xác nhận. Kiểm tra cấu hình email.")
        return False
