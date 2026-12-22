import hmac
import json
import re
from dataclasses import dataclass

import requests


@dataclass(frozen=True)
class Result:
    reference: str
    amount: int
    transaction_id: str
    success: bool
    failed: bool = False
    order_code: str = ""
    cancelled: bool = False


class GatewayError(Exception):
    """Chưa xác định được kết quả, phải truy vấn trước khi cho trả lại."""


class PaymentRejected(GatewayError):
    """Cổng từ chối tạo phiên, có thể thử lại ngay."""


def positive_int(value, digits=15):
    raw = str(value)
    return int(raw) if len(raw) <= digits and re.fullmatch("[1-9][0-9]*", raw) else 0


def sign(key, data, algorithm="sha256"):
    return hmac.new(key.encode(), data.encode(), algorithm).hexdigest()


def valid_signature(provided, expected):
    return (isinstance(provided, str) and provided.isascii()
            and hmac.compare_digest(provided.lower(), expected))


def json_object(data):
    try:
        obj = json.loads(data)
    except (ValueError, TypeError, RecursionError):
        return {}
    return obj if isinstance(obj, dict) else {}


def post(url, **kwargs):
    try:
        response = requests.post(url, timeout=6, allow_redirects=False, **kwargs)
        if response.status_code == 200:
            data = json_object(response.content)
            if data:
                return data
    except requests.RequestException:
        pass
    raise GatewayError
