import json
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from shop.models import Order

from .common import GatewayError, PaymentRejected, Result, json_object, positive_int, post, sign, valid_signature
from .config import https_host, local_sandbox, payment_profile


def sandbox_checkout_url(url):
    """Dùng đích web của chính ZaloPay khi trình duyệt không mở được liên kết ứng dụng."""
    if https_host(url) not in ("qcgateway.zalopay.vn", "sbgateway.zalopay.vn"):
        raise GatewayError
    source = urlsplit(url)
    if source.path != "/openinapp":
        return url
    try:
        with requests.get(url, timeout=3, allow_redirects=False, stream=True) as response:
            destination = response.headers.get("Location", "")
            if not response.is_redirect or https_host(destination) != source.hostname:
                return url
    except requests.RequestException:
        return url
    target = urlsplit(destination)
    if target.path not in ("/pay/v2", "/pay/v2/") or target.query != source.query or target.fragment:
        return url
    # Dùng dấu / cuối để tránh bước chuyển tiếp qua HTTP của trang sandbox.
    return target._replace(path="/pay/v2/").geturl()


def create(attempt):
    code = attempt.order.code
    if local_sandbox():
        redirect_url = settings.PAYMENT_BASE_URL + reverse("shop:zalopay_return")
    else:
        redirect_url = settings.PAYMENT_BASE_URL + reverse("shop:success", query={"t": "order", "code": code})
    fields = {
        "app_id": int(settings.ZALOPAY_APPID), "app_trans_id": attempt.reference,
        "app_user": code, "app_time": int(attempt.created.timestamp() * 1000),
        "amount": int(attempt.amount), "description": f"Thanh toán đơn hàng {code}",
        "expire_duration_seconds": int((attempt.expires_at - attempt.created).total_seconds()),
        "item": "[]", "bank_code": "",
        "embed_data": json.dumps({"redirecturl": redirect_url, "preferred_payment_method": []}),
        "callback_url": settings.PAYMENT_BASE_URL + reverse("shop:zalopay_callback"),
    }
    keys = ("app_id", "app_trans_id", "app_user", "amount", "app_time", "embed_data", "item")
    fields["mac"] = sign(settings.ZALOPAY_KEY1, "|".join(str(fields[k]) for k in keys))
    reply = post(settings.ZALOPAY_DOMAIN + "/v2/create", json=fields)
    if reply.get("return_code") == 2 and reply.get("sub_return_code") != -68:
        raise PaymentRejected
    url = reply.get("order_url")
    if reply.get("return_code") != 1 or not https_host(url).endswith(".zalopay.vn"):
        raise GatewayError
    return sandbox_checkout_url(url) if local_sandbox() else url


def valid_redirect(params):
    keys = ("appid", "apptransid", "pmcid", "bankcode", "amount", "discountamount", "status")
    if (not payment_profile(Order.ZALOPAY) or params.get("appid") != settings.ZALOPAY_APPID
            or not params.get("apptransid") or any(len(params.getlist(k)) != 1 for k in (*keys, "checksum"))):
        return False
    data = "|".join(params[k] for k in keys)
    return valid_signature(params["checksum"], sign(settings.ZALOPAY_KEY2, data))


def verify(body):
    data = body.get("data")
    if (not payment_profile(Order.ZALOPAY) or body.get("type") != 1 or not isinstance(data, str)
            or any(0xD800 <= ord(ch) <= 0xDFFF for ch in data)
            or not valid_signature(body.get("mac"), sign(settings.ZALOPAY_KEY2, data))):
        return None
    payload = json_object(data)
    if (str(payload.get("app_id")) != settings.ZALOPAY_APPID or not isinstance(payload.get("app_trans_id"), str)
            or not isinstance(payload.get("app_user"), str) or not payload["app_user"]):
        return None
    return Result(payload["app_trans_id"], positive_int(payload.get("amount")),
                  str(payload.get("zp_trans_id", "")), True, order_code=payload["app_user"])


def order_request(attempt, command):
    app_id, key = settings.ZALOPAY_APPID, settings.ZALOPAY_KEY1
    return post(settings.ZALOPAY_DOMAIN + "/v2/" + command, data={
        "app_id": app_id, "app_trans_id": attempt.reference,
        "mac": sign(key, f"{app_id}|{attempt.reference}|{key}"),
    })


def resolve_unpaid_return(attempt):
    if not local_sandbox():
        raise GatewayError
    # Đối chiếu trước khi hủy để giữ đúng kết quả nếu ngân hàng vừa từ chối hoặc đã thu tiền.
    check = order_request(attempt, "query")
    now = timezone.now()
    result = query_result(attempt, now, check)
    if result.success or result.failed or result.cancelled:
        return result
    # Chỉ yêu cầu hủy khi ZaloPay xác nhận phiên còn mở và chưa thu tiền.
    if (check.get("return_code") != 3 or check.get("is_processing") is not True
            or check.get("amount") != 0 or check.get("zp_trans_id") != 0 or now >= attempt.expires_at):
        raise GatewayError
    reply = order_request(attempt, "cancel")
    if reply.get("return_code") == 1:
        return Result(attempt.reference, int(attempt.amount), "", False, cancelled=True)
    # Khách có thể đã trả tiền trên thiết bị khác ngay trước khi hủy.
    return query(attempt, timezone.now())


def query(attempt, now):
    return query_result(attempt, now, order_request(attempt, "query"))


def query_result(attempt, now, reply):
    if reply.get("return_code") == 1:
        return Result(attempt.reference, positive_int(reply.get("amount")), str(reply.get("zp_trans_id", "")), True)
    if local_sandbox() and (reply.get("amount") not in (None, 0) or reply.get("zp_trans_id") not in (None, 0)):
        # Nếu phản hồi lỗi vẫn kèm số tiền hoặc mã thu, chưa cho phép trả lần nữa.
        return Result(attempt.reference, int(attempt.amount), "", False)
    if reply.get("return_code") == 4 and reply.get("is_processing") is False:
        return Result(attempt.reference, int(attempt.amount), "", False, cancelled=True)
    # Sandbox vẫn trả is_processing=true cho một số lỗi đã chốt. Lỗi truy vấn
    # hoặc sai thông tin xác thực không phải là kết quả thanh toán thất bại.
    subcode = reply.get("sub_return_code")
    sandbox_failure = (local_sandbox() and reply.get("return_code") == 2
                       and reply.get("amount") == 0 and reply.get("zp_trans_id") == 0)
    if sandbox_failure and subcode in (-217, -332, -333):
        return Result(attempt.reference, int(attempt.amount), "", False, failed=True)
    # Nếu còn hạn, khách có thể nạp thêm tiền rồi trả trên cùng phiên khi gặp -63.
    inactive = reply.get("is_processing") is not True and (
        subcode in (-54, -101)
        or (reply.get("return_code") == 3 and reply.get("is_processing") is False)
    )
    failed = now >= attempt.expires_at and (inactive or (sandbox_failure and subcode in (-54, -63)))
    return Result(attempt.reference, int(attempt.amount), "", False, failed=failed)
