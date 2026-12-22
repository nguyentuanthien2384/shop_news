import re
from urllib.parse import urlsplit

from django.conf import settings

from shop.models import Order


def local_sandbox():
    return settings.LOCAL_PAYMENT_SANDBOX and settings.DEVELOPMENT and settings.PAYMENT_MODE == "sandbox"


def https_host(url):
    if not isinstance(url, str) or not url.isascii() or re.search(r"[\s\\\x00-\x1f]", url):
        return ""
    try:
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.username is None and parts.port in (None, 443):
            return parts.hostname or ""
    except ValueError:
        pass
    return ""


def vnpay_query_url():
    if settings.VNPAY_QUERY_URL:
        return settings.VNPAY_QUERY_URL
    if settings.PAYMENT_MODE == "sandbox":
        return "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
    return ""


def vnpay_endpoint(url):
    host = https_host(url)
    if not host or "?" in url or "#" in url or not urlsplit(url).path.strip("/"):
        return False
    if settings.PAYMENT_MODE == "sandbox":
        return host == "sandbox.vnpayment.vn"
    return host.endswith(".vnpay.vn")


def payment_profile(method):
    """Định danh môi trường và tài khoản nhận tiền, không chứa khóa bí mật."""
    mode = settings.PAYMENT_MODE
    if method == Order.COD or mode != ("sandbox" if settings.DEVELOPMENT else "live"):
        return ""
    if method == Order.BANK:
        bank, number = settings.SEPAY_BANK_ID, settings.SEPAY_ACCOUNT_NUMBER
        virtual = settings.SEPAY_VIRTUAL_ACCOUNT
        if not (settings.SEPAY_API_KEY and settings.SEPAY_ACCOUNT_NAME and re.fullmatch(r"[a-zA-Z0-9]{2,20}", bank)):
            return ""
        for account in (number, virtual or number):
            if not re.fullmatch(r"[a-zA-Z0-9]{6,19}", account):
                return ""
            if mode == "live" and account.upper().startswith("SBSEPAY"):
                return ""
        return f"{mode}:{bank}:{number}:{virtual}"

    base = settings.PAYMENT_BASE_URL
    local = local_sandbox() and re.fullmatch(r"http://localhost:[1-9][0-9]{0,4}", base)
    if not local and (not https_host(base) or base != f"https://{urlsplit(base).netloc}"):
        return ""
    if method == Order.VNPAY:
        if (settings.VNPAY_SECRET_KEY and re.fullmatch(r"[a-zA-Z0-9]{8}", settings.VNPAY_TMN_CODE)
                and vnpay_endpoint(settings.VNPAY_URL) and vnpay_endpoint(vnpay_query_url())):
            return f"{mode}:{settings.VNPAY_TMN_CODE}"
    if method == Order.ZALOPAY:
        domain = "https://sb-openapi.zalopay.vn" if mode == "sandbox" else "https://openapi.zalopay.vn"
        if (settings.ZALOPAY_KEY1 and settings.ZALOPAY_KEY2 and settings.ZALOPAY_DOMAIN == domain
                and re.fullmatch(r"[1-9][0-9]{0,9}", settings.ZALOPAY_APPID)):
            return f"{mode}:{settings.ZALOPAY_APPID}"
    return ""


def payment_choices(total):
    limits = {Order.BANK: 9_999_999_999_999, Order.VNPAY: 9_999_999_999, Order.ZALOPAY: 999_999_999_999_999}
    if local_sandbox():
        limits[Order.BANK] = 499_000_000
    return [
        (key, label) for key, label in Order.PAYMENT_METHODS
        if key == Order.COD or (0 < total <= limits[key] and payment_profile(key)
                                and not (local_sandbox() and key == Order.BANK and total < 1000))
    ]
