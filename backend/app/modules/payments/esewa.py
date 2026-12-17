"""eSewa ePay v2 adapter (HMAC-SHA256 base64 verification, zero float math)."""

import base64
import binascii
import hashlib
import hmac
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from app.core.config import settings

SANDBOX_PRODUCT_CODE = "EPAYTEST"
SANDBOX_SECRET_KEY = "8gBm/:&EnhH.1/q"


@dataclass(frozen=True)
class EsewaCredentials:
    product_code: str
    secret_key: str
    form_url: str
    is_sandbox: bool


def get_esewa_credentials() -> EsewaCredentials:
    if settings.esewa_product_code and settings.esewa_secret_key:
        return EsewaCredentials(
            product_code=settings.esewa_product_code,
            secret_key=settings.esewa_secret_key,
            form_url="https://epay.esewa.com.np/api/epay/main/v2/form",
            is_sandbox=False,
        )
    if settings.env == "prod":
        raise HTTPException(status_code=503, detail="esewa gateway not configured")
    return EsewaCredentials(
        product_code=SANDBOX_PRODUCT_CODE,
        secret_key=SANDBOX_SECRET_KEY,
        form_url="https://rc-epay.esewa.com.np/api/epay/main/v2/form",
        is_sandbox=True,
    )


def format_esewa_amount(amount_paisa: int) -> str:
    whole, frac = divmod(amount_paisa, 100)
    return f"{whole}.{frac:02d}"


def parse_npr_to_paisa(raw_amount: str) -> int:
    cleaned = str(raw_amount).replace(",", "").strip()
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        raise HTTPException(status_code=422, detail="invalid total_amount format") from None
    paisa_dec = dec * 100
    if paisa_dec != int(paisa_dec) or paisa_dec <= 0:
        raise HTTPException(status_code=422, detail="invalid total_amount precision")
    return int(paisa_dec)


def sign_esewa_v2(
    *,
    fields: dict[str, str],
    signed_field_names: str = "total_amount,transaction_uuid,product_code",
    secret_key: str,
) -> str:
    names = [n.strip() for n in signed_field_names.split(",") if n.strip()]
    msg = ",".join(f"{n}={fields.get(n, '')}" for n in names)
    digest = hmac.new(secret_key.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def decode_esewa_data_b64(encoded_data: str) -> dict:
    try:
        raw = base64.b64decode(encoded_data, validate=True)
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise TypeError("not a JSON object")
        return parsed
    except (binascii.Error, ValueError, UnicodeDecodeError, json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=403, detail="invalid esewa payload encoding") from None


def verify_esewa_v2_callback(
    *,
    payload: dict,
    expected_transaction_uuid: str,
    expected_amount_paisa: int,
    creds: EsewaCredentials | None = None,
) -> str:
    c = creds or get_esewa_credentials()
    signature = str(payload.get("signature") or "")
    signed_field_names = str(payload.get("signed_field_names") or "")
    if not signature or not signed_field_names:
        raise HTTPException(status_code=403, detail="invalid esewa signature")

    names = [n.strip() for n in signed_field_names.split(",") if n.strip()]
    # Prevent signature-scope downgrade attacks: core billing fields must all be covered.
    required = {"total_amount", "transaction_uuid", "product_code"}
    if not required.issubset(set(names)):
        raise HTTPException(status_code=403, detail="esewa signed_field_names incomplete")

    str_fields = {str(k): str(v) for k, v in payload.items()}
    expected_sig = sign_esewa_v2(
        fields=str_fields,
        signed_field_names=signed_field_names,
        secret_key=c.secret_key,
    )
    if not hmac.compare_digest(expected_sig, signature.strip()):
        raise HTTPException(status_code=403, detail="invalid esewa signature")

    if str(payload.get("product_code") or "") != c.product_code:
        raise HTTPException(status_code=403, detail="esewa product_code mismatch")
    if str(payload.get("transaction_uuid") or "") != expected_transaction_uuid:
        raise HTTPException(status_code=422, detail="transaction_uuid mismatch")
    received_paisa = parse_npr_to_paisa(str(payload.get("total_amount") or ""))
    if received_paisa != expected_amount_paisa:
        raise HTTPException(status_code=422, detail="amount mismatch")

    status = str(payload.get("status") or "").upper()
    if status != "COMPLETE":
        raise HTTPException(status_code=422, detail=f"esewa payment status {status or 'UNKNOWN'}")

    return str(payload.get("transaction_code") or expected_transaction_uuid)
