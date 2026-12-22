import hmac
import re
from urllib.parse import urlencode

from django.conf import settings

from .common import Result, positive_int
from .config import local_sandbox


def transfer_details(attempt):
    number = settings.SEPAY_VIRTUAL_ACCOUNT or settings.SEPAY_ACCOUNT_NUMBER
    bank, name = settings.SEPAY_BANK_ID, settings.SEPAY_ACCOUNT_NAME
    if local_sandbox():
        params = urlencode({"acc": number, "bank": bank, "amount": int(attempt.amount),
                            "des": attempt.reference, "template": "compact"})
        qr = f"https://vietqr.app/img?{params}"
    else:
        params = urlencode({"amount": int(attempt.amount), "addInfo": attempt.reference, "accountName": name})
        qr = f"https://img.vietqr.io/image/{bank}-{number}-compact2.png?{params}"
    return {
        "number": number, "bank": bank, "name": name, "reference": attempt.reference,
        "qr": qr,
    }


def authorized(header):
    scheme, _, key = header.partition(" ")
    return scheme.lower() == "apikey" and bool(key) and hmac.compare_digest(
        key.encode(), settings.SEPAY_API_KEY.encode()
    )


def incoming(body):
    if (body.get("transferType") != "in" or body.get("accountNumber") != settings.SEPAY_ACCOUNT_NUMBER
            or (settings.SEPAY_VIRTUAL_ACCOUNT and body.get("subAccount") != settings.SEPAY_VIRTUAL_ACCOUNT)
            or not isinstance(body.get("content"), str)):
        return None
    # Ngân hàng có thể chèn nội dung trước hoặc sau mã. Không chọn bừa nếu có nhiều mã.
    codes = re.findall(r"NP[0-9]+", body["content"].upper())
    if len(codes) != 1 or len(codes[0]) != 14:
        return None
    return Result(codes[0], positive_int(body.get("transferAmount")), str(body.get("id", "")), True)
