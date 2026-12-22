import secrets
from datetime import timedelta, timezone as dt_timezone
from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from shop.models import Order

from .common import GatewayError, Result, positive_int, post, sign, valid_signature
from .config import payment_profile, vnpay_query_url


VNPAY_TZ = dt_timezone(timedelta(hours=7))
# VNPAY 2.1.0 dùng hai thứ tự ký riêng cho yêu cầu và phản hồi querydr.
QUERY_REQUEST_KEYS = (
    "vnp_RequestId", "vnp_Version", "vnp_Command", "vnp_TmnCode", "vnp_TxnRef",
    "vnp_TransactionDate", "vnp_CreateDate", "vnp_IpAddr", "vnp_OrderInfo",
)
QUERY_RESPONSE_KEYS = (
    "vnp_ResponseId", "vnp_Command", "vnp_ResponseCode", "vnp_Message", "vnp_TmnCode",
    "vnp_TxnRef", "vnp_Amount", "vnp_BankCode", "vnp_PayDate", "vnp_TransactionNo",
    "vnp_TransactionType", "vnp_TransactionStatus", "vnp_OrderInfo", "vnp_PromotionCode",
    "vnp_PromotionAmount",
)


class QueryUnavailable(GatewayError):
    """VNPAY trả lỗi 99 chung, không có dữ liệu giao dịch để xác minh."""

    def __init__(self, request_id, message):
        self.request_id = request_id
        self.unexpected_error = message == "Unexpected error"
        super().__init__(f"VNPAY querydr 99, vnp_RequestId={request_id}")


def timestamp(value):
    # Thời gian giao dịch phải khớp với lúc tạo liên kết, kể cả khi đổi múi giờ Django.
    return timezone.localtime(value, VNPAY_TZ).strftime("%Y%m%d%H%M%S")


def checksum(data):
    return sign(settings.VNPAY_SECRET_KEY, data, "sha512")


def order_info(order):
    return f"Thanh toan don hang {order.code}"


def create(attempt, ip):
    fields = {
        "vnp_Version": "2.1.0", "vnp_Command": "pay", "vnp_Locale": "vn",
        "vnp_TmnCode": settings.VNPAY_TMN_CODE, "vnp_CurrCode": "VND",
        "vnp_TxnRef": attempt.reference, "vnp_Amount": int(attempt.amount) * 100,
        "vnp_OrderInfo": order_info(attempt.order), "vnp_OrderType": "other",
        "vnp_ReturnUrl": settings.PAYMENT_BASE_URL + reverse("shop:vnpay_return"),
        "vnp_IpAddr": ip, "vnp_CreateDate": timestamp(attempt.created),
        "vnp_ExpireDate": timestamp(attempt.expires_at),
    }
    query = urlencode(sorted(fields.items()))
    return f"{settings.VNPAY_URL}?{query}&vnp_SecureHash={checksum(query)}"


def read_result(data, *, query=False):
    value = positive_int(data.get("vnp_Amount"), 12)
    amount = value // 100 if value % 100 == 0 else 0
    code, status = data.get("vnp_ResponseCode"), data.get("vnp_TransactionStatus")
    success = code == status == "00" and (not query or data.get("vnp_TransactionType") == "01")
    cancelled = not query and code == "24" and status == "02"
    failed = status == "02" and not cancelled and (
        code == "00" if query else bool(code) and code != "00"
    )
    return Result(data["vnp_TxnRef"], amount, str(data.get("vnp_TransactionNo", "")), success,
                  failed=failed, cancelled=cancelled)


def verify(params):
    if not payment_profile(Order.VNPAY) or any(len(v) != 1 for _, v in params.lists()):
        return None
    fields = params.dict()
    signature = fields.pop("vnp_SecureHash", None)
    fields.pop("vnp_SecureHashType", None)
    if (fields.get("vnp_TmnCode") != settings.VNPAY_TMN_CODE or not fields.get("vnp_TxnRef")
            or not valid_signature(signature, checksum(urlencode(sorted(fields.items()))))):
        return None
    return read_result(fields)


def query_fields(attempt, now):
    fields = {
        "vnp_RequestId": secrets.token_hex(16), "vnp_Version": "2.1.0", "vnp_Command": "querydr",
        "vnp_TmnCode": settings.VNPAY_TMN_CODE, "vnp_TxnRef": attempt.reference,
        "vnp_TransactionDate": timestamp(attempt.created), "vnp_CreateDate": timestamp(now),
        "vnp_IpAddr": "127.0.0.1", "vnp_OrderInfo": f"Truy van giao dich {attempt.reference}",
    }
    # Mã giao dịch là trường tùy chọn và không nằm trong chuỗi ký yêu cầu.
    if positive_int(attempt.transaction_id, 15):
        fields["vnp_TransactionNo"] = attempt.transaction_id
    fields["vnp_SecureHash"] = checksum("|".join(fields[key] for key in QUERY_REQUEST_KEYS))
    return fields


def query(attempt, now):
    fields = query_fields(attempt, now)
    reply = post(vnpay_query_url(), json=fields)
    if reply.get("vnp_ResponseCode") == "99" and reply.keys() <= {"vnp_ResponseCode", "vnp_Message"}:
        raise QueryUnavailable(fields["vnp_RequestId"], reply.get("vnp_Message"))
    signature = checksum("|".join(str(reply[k]) if reply.get(k) is not None else "" for k in QUERY_RESPONSE_KEYS))
    if (not valid_signature(reply.get("vnp_SecureHash"), signature)
            or any(reply.get(k) != fields[k] for k in ("vnp_TmnCode", "vnp_Command", "vnp_TxnRef"))):
        raise GatewayError
    if reply.get("vnp_ResponseCode") == "91" and now >= attempt.expires_at:
        return Result(attempt.reference, int(attempt.amount), "", False, failed=True)
    return read_result(reply, query=True)
