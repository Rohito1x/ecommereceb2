"""Fonepay Payment Gateway adapter (HMAC-SHA512, zero float math)."""

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import HTTPException

from app.core.config import settings

SANDBOX_MERCHANT_CODE = "HIMAGIRI-FONEPAY-SANDBOX"
SANDBOX_SECRET_KEY = "sandbox-fonepay-hmac-secret-dev-only"


@dataclass(frozen=True)
class FonepayCredentials:
    merchant_code: str
    secret_key: str
    gateway_url: str
    is_sandbox: bool


def get_fonepay_credentials() -> FonepayCredentials:
    if settings.fonepay_merchant_code and settings.fonepay_secret_key:
        return FonepayCredentials(
            merchant_code=settings.fonepay_merchant_code,
            secret_key=settings.fonepay_secret_key,
            gateway_url="https://clientapi.fonepay.com/api/merchantRequest",
            is_sandbox=False,
        )
    if settings.env == "prod":
        raise HTTPException(status_code=503, detail="fonepay gateway not configured")
    return FonepayCredentials(
        merchant_code=SANDBOX_MERCHANT_CODE,
        secret_key=SANDBOX_SECRET_KEY,
        gateway_url="https://dev-clientapi.fonepay.com/api/merchantRequest",
        is_sandbox=True,
    )


def format_paisa_npr(amount_paisa: int) -> str:
    whole, frac = divmod(amount_paisa, 100)
    return f"{whole}.{frac:02d}"


def sign_fonepay_request(
    *,
    merchant_code: str,
    prn: str,
    amount_paisa: int,
    remarks: str,
    return_url: str,
    secret_key: str,
) -> str:
    """Compute Fonepay DV HMAC-SHA512 lowercase hex signature."""
    amt = format_paisa_npr(amount_paisa)
    msg = f"{merchant_code},P,{prn},{amt},NPR,{remarks},{return_url}"
    return hmac.new(secret_key.encode("utf-8"), msg.encode("utf-8"), hashlib.sha512).hexdigest()


def sign_fonepay_callback(
    *,
    prn: str,
    merchant_code: str,
    amount_paisa: int,
    status: str,
    gateway_ref: str,
    secret_key: str,
) -> str:
    """Compute Fonepay callback verification HMAC-SHA512 lowercase hex digest."""
    amt = format_paisa_npr(amount_paisa)
    msg = f"{prn},{merchant_code},{amt},{status},{gateway_ref}"
    return hmac.new(secret_key.encode("utf-8"), msg.encode("utf-8"), hashlib.sha512).hexdigest()


def verify_fonepay_callback(
    *,
    prn: str,
    amount_paisa: int,
    status: str,
    gateway_ref: str,
    signature: str,
    creds: FonepayCredentials | None = None,
) -> None:
    if not signature:
        raise HTTPException(status_code=403, detail="invalid fonepay signature")
    c = creds or get_fonepay_credentials()
    expected = sign_fonepay_callback(
        prn=prn,
        merchant_code=c.merchant_code,
        amount_paisa=amount_paisa,
        status=status,
        gateway_ref=gateway_ref,
        secret_key=c.secret_key,
    )
    if not hmac.compare_digest(expected.lower(), signature.strip().lower()):
        raise HTTPException(status_code=403, detail="invalid fonepay signature")
    if status.lower() not in ("success", "paid", "complete"):
        raise HTTPException(status_code=422, detail=f"payment not completed: {status}")
