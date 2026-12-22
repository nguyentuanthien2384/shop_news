"""Giao dịch VietQR trên SePay Test Mode qua CLI chính thức, chỉ dùng trên localhost."""

import json
import os
import re
import subprocess

from django.conf import settings

from shop.models import Order

from . import sepay
from .common import GatewayError
from .config import local_sandbox, payment_profile


class LoginRequired(GatewayError):
    pass


class AccountMismatch(GatewayError):
    pass


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(
        r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value, re.I,
    ))


def cli_environment():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("SEPAY_")}
    env["SEPAY_CONFIG_DIR"] = str(settings.SEPAY_CONFIG_DIR)
    return env


def cli(*args):
    if not local_sandbox():
        raise GatewayError
    executable = getattr(settings, "SEPAY_CLI", None)
    if not executable or not executable.is_file():
        raise LoginRequired
    try:
        result = subprocess.run(
            [str(executable), "--profile", "shopnews", "--env", "sandbox", "--no-input", "--json", *args],
            env=cli_environment(), stdin=subprocess.DEVNULL, capture_output=True, timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 4:
            raise LoginRequired
        if result.returncode:
            raise GatewayError
        return json.loads(result.stdout)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise GatewayError from exc


def bank_account():
    bank = settings.SEPAY_BANK_ID
    accounts = cli("bank-account", "list", "--bank", bank, "--active", "true", "--per-page", "50")
    if not isinstance(accounts, list):
        raise GatewayError
    matches = [
        row["id"] for row in accounts
        if isinstance(row, dict) and row.get("bank_code") == bank and row.get("active") == 1
        and row.get("account_number") == settings.SEPAY_ACCOUNT_NUMBER and valid_id(row.get("id"))
    ]
    if len(matches) != 1:
        raise AccountMismatch
    return matches[0]


def read_transaction(row, account, reference):
    if (not isinstance(row, dict) or row.get("bank_account_id") != account
            or not valid_id(row.get("id"))):
        return None
    result = sepay.incoming({
        "id": row["id"], "accountNumber": row.get("account_number"), "subAccount": row.get("va"),
        "transferType": row.get("transfer_type"), "transferAmount": row.get("amount_in"),
        "content": row.get("transaction_content"),
    })
    return result if result and result.reference == reference else None


def transfer(attempt, *, submit=False):
    """Tra cứu trước khi tạo giao dịch. Chỉ xác nhận bằng bản ghi đọc lại từ SePay."""
    order = attempt.order
    if (not local_sandbox() or not order.awaiting_payment or order.payment_method != Order.BANK
            or attempt.method != Order.BANK or not attempt.active or order.total != attempt.amount
            or not order.payment_profile or order.payment_profile != payment_profile(Order.BANK)):
        raise GatewayError
    account = bank_account()
    ref = attempt.reference
    transactions = cli("transaction", "list", "--bank-account", account, "--transfer-type", "in",
                       "--transaction-content", ref)
    if not isinstance(transactions, list):
        raise GatewayError
    if transactions:
        # Chỉ danh sách trống mới cho phép hủy mã hoặc tạo giao dịch mới.
        # Có nhiều dòng hoặc dòng không xác minh được thì phải kiểm tra lại.
        if len(transactions) == 1:
            result = read_transaction(transactions[0], account, ref)
            if result:
                return result
        raise GatewayError
    if not submit:
        return None
    if not 1000 <= attempt.amount <= 499_000_000:
        raise GatewayError
    va = settings.SEPAY_VIRTUAL_ACCOUNT
    # --code chỉ cho tối đa 10 ký tự. VietQR của cửa hàng dùng nội dung 14 ký tự.
    response = cli(
        "sandbox", "simulate", "va_credit" if va else "payment_in", "--bank-account", account,
        "--amount", str(int(attempt.amount)), "--override", f"content={ref}",
        "--idempotency-key", f"shopnews-vietqr-{ref}", *(["--va", va] if va else []),
    )
    if not isinstance(response, dict) or not valid_id(response.get("xid")):
        raise GatewayError
    row = cli("transaction", "get", response["xid"])
    result = read_transaction(row, account, ref)
    if not result or result.transaction_id != response["xid"]:
        raise GatewayError
    return result
