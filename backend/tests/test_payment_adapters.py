"""Fonepay (HMAC-SHA512) & eSewa ePay v2 (HMAC-SHA256) payment adapter tests."""

import base64
import json

from app.core.config import settings
from app.core.money import SAAS_PRICES_PAISA
from app.modules.payments.esewa import (
    SANDBOX_PRODUCT_CODE,
    format_esewa_amount,
    sign_esewa_v2,
)
from app.modules.payments.esewa import SANDBOX_SECRET_KEY as ESEWA_SANDBOX_SECRET
from app.modules.payments.fonepay import SANDBOX_MERCHANT_CODE, sign_fonepay_callback
from app.modules.payments.fonepay import SANDBOX_SECRET_KEY as FONEPAY_SANDBOX_SECRET


def _setup_supplier(client, admin_headers, login, phone="9841222001", pan="987654222"):
    r = client.post(
        "/platform/tenants",
        json={
            "kind": "supplier",
            "name": "Pashupati Hardware Trade",
            "pan": pan,
            "vat_registered": True,
            "saas_tier": "starter",
            "owner_phone": phone,
            "owner_name": "Hari Prasad",
        },
        headers={**admin_headers, "Idempotency-Key": f"sup-{phone}"},
    )
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    token = login(phone)
    return tid, {"Authorization": f"Bearer {token}"}


def test_fonepay_hmac_verification_and_idempotent_replay(client, admin_headers, login):
    _tid, sup_hdr = _setup_supplier(client, admin_headers, login, "9841222001", "987654221")
    init = client.post(
        "/payments/fonepay/initiate",
        json={"purpose": "subscription", "plan": "growth"},
        headers={**sup_hdr, "Idempotency-Key": "init-fp-1"},
    )
    assert init.status_code == 200, init.text
    data = init.json()
    assert data["amount_paisa"] == SAAS_PRICES_PAISA["growth"]
    assert data["fields"]["PID"] == SANDBOX_MERCHANT_CODE
    prn = data["transaction_uuid"]

    # Missing/tampered HMAC -> 403
    bad = client.post(
        "/payments/fonepay/verify",
        json={"transaction_uuid": prn, "gateway_ref": "FP-REF-1", "status": "SUCCESS", "signature": "00" * 64},
        headers=sup_hdr,
    )
    assert bad.status_code == 403

    # Amount tampering -> 422
    tamper_amt = client.post(
        "/payments/fonepay/verify",
        json={
            "transaction_uuid": prn,
            "gateway_ref": "FP-REF-1",
            "status": "SUCCESS",
            "amount_paisa": 100,
            "signature": sign_fonepay_callback(
                prn=prn,
                merchant_code=SANDBOX_MERCHANT_CODE,
                amount_paisa=100,
                status="SUCCESS",
                gateway_ref="FP-REF-1",
                secret_key=FONEPAY_SANDBOX_SECRET,
            ),
        },
        headers=sup_hdr,
    )
    assert tamper_amt.status_code == 422

    sig = sign_fonepay_callback(
        prn=prn,
        merchant_code=SANDBOX_MERCHANT_CODE,
        amount_paisa=SAAS_PRICES_PAISA["growth"],
        status="SUCCESS",
        gateway_ref="FP-REF-1",
        secret_key=FONEPAY_SANDBOX_SECRET,
    )
    ok = client.post(
        "/payments/fonepay/verify",
        json={"transaction_uuid": prn, "gateway_ref": "FP-REF-1", "status": "SUCCESS", "signature": sig},
        headers=sup_hdr,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "verified"
    assert ok.json()["idempotent_replay"] is False

    # Subscription plan upgraded cleanly
    sub = client.get("/tenants/me/subscription", headers=sup_hdr)
    assert sub.status_code == 200
    assert sub.json()["plan"] == "growth"

    # Valid replay -> idempotent 200 without duplicating payment_id
    replay = client.post(
        "/payments/fonepay/verify",
        json={"transaction_uuid": prn, "gateway_ref": "FP-REF-1", "status": "SUCCESS", "signature": sig},
        headers=sup_hdr,
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True


def test_esewa_v2_hmac_and_cross_tenant_isolation(client, admin_headers, login):
    _, sup_hdr = _setup_supplier(client, admin_headers, login, "9841222002", "987654222")
    _, other_hdr = _setup_supplier(client, admin_headers, login, "9841222003", "987654223")

    init = client.post(
        "/payments/esewa/initiate",
        json={"purpose": "subscription", "plan": "starter"},
        headers={**sup_hdr, "Idempotency-Key": "init-es-1"},
    )
    assert init.status_code == 200
    tx_uuid = init.json()["transaction_uuid"]
    amt_str = format_esewa_amount(SAAS_PRICES_PAISA["starter"])

    # Signature-scope downgrade attempt (omitting total_amount from signed_field_names) -> 403
    downgrade_fields = {
        "status": "COMPLETE",
        "transaction_uuid": tx_uuid,
        "product_code": SANDBOX_PRODUCT_CODE,
    }
    downgrade_sig = sign_esewa_v2(
        fields=downgrade_fields,
        signed_field_names="status,transaction_uuid",
        secret_key=ESEWA_SANDBOX_SECRET,
    )
    r_downgrade = client.post(
        "/payments/esewa/verify",
        json={
            **downgrade_fields,
            "total_amount": "1.00",
            "signed_field_names": "status,transaction_uuid",
            "signature": downgrade_sig,
        },
        headers=sup_hdr,
    )
    assert r_downgrade.status_code == 403

    # Real signed base64 callback payload
    cb = {
        "transaction_code": "ESW-00912",
        "status": "COMPLETE",
        "total_amount": amt_str,
        "transaction_uuid": tx_uuid,
        "product_code": SANDBOX_PRODUCT_CODE,
        "signed_field_names": "transaction_code,status,total_amount,transaction_uuid,product_code",
    }
    cb["signature"] = sign_esewa_v2(
        fields=cb,
        signed_field_names=cb["signed_field_names"],
        secret_key=ESEWA_SANDBOX_SECRET,
    )
    data_b64 = base64.b64encode(json.dumps(cb).encode()).decode()

    # Cross-tenant actor cannot verify another tenant's payment -> 404
    cross = client.post(
        "/payments/esewa/verify",
        json={"transaction_uuid": tx_uuid, "data_b64": data_b64},
        headers=other_hdr,
    )
    assert cross.status_code == 404

    ok = client.post(
        "/payments/esewa/verify",
        json={"transaction_uuid": tx_uuid, "data_b64": data_b64},
        headers=sup_hdr,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["gateway_ref"] == "ESW-00912"
    sub = client.get("/tenants/me/subscription", headers=sup_hdr).json()
    assert sub["plan"] == "starter"


def test_prod_rejects_unconfigured_payment_gateways(client, admin_headers, login, monkeypatch):
    _, sup_hdr = _setup_supplier(client, admin_headers, login, "9841222004", "987654224")
    monkeypatch.setattr(settings, "env", "prod")
    r1 = client.post(
        "/payments/fonepay/initiate",
        json={"purpose": "subscription", "plan": "starter"},
        headers={**sup_hdr, "Idempotency-Key": "prod-fp"},
    )
    r2 = client.post(
        "/payments/esewa/initiate",
        json={"purpose": "subscription", "plan": "starter"},
        headers={**sup_hdr, "Idempotency-Key": "prod-es"},
    )
    assert r1.status_code == 503
    assert r2.status_code == 503
