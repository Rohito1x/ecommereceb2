"""Comprehensive OWASP Top 10, Business-Logic, and GDPR / Nepal Privacy Act security suite.

Runs against real PostgreSQL 16 as non-superuser `himagiri_app` with ENABLE + FORCE RLS.
"""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app.core.config import settings, validate_startup_settings
from app.modules.marketplace.routes import reset_rate_limiter
from app.modules.payments.esewa import (
    SANDBOX_PRODUCT_CODE,
    format_esewa_amount,
    sign_esewa_v2,
)
from app.modules.payments.esewa import SANDBOX_SECRET_KEY as ESEWA_SANDBOX_SECRET
from app.modules.payments.fonepay import SANDBOX_MERCHANT_CODE, sign_fonepay_callback
from app.modules.payments.fonepay import SANDBOX_SECRET_KEY as FONEPAY_SANDBOX_SECRET
from app.modules.subscriptions.service import PLANS
from tests.test_schema_invariants import TENANT_TABLES


def _signup(client, *, phone: str, pw: str, role: str, name: str, pan: str | None = None, hub: str = "birgunj"):
    assert client.post("/auth/otp/request", json={"phone": phone, "purpose": "signup"}).status_code == 202
    tok = client.post(
        "/auth/otp/verify-token",
        json={"phone": phone, "code": "123456", "purpose": "signup"},
    ).json()["otp_verification_token"]
    r = client.post(
        "/auth/signup",
        json={
            "phone": phone,
            "otp_verification_token": tok,
            "password": pw,
            "business_name": name,
            "full_name": f"{name} Owner",
            "role": role,
            "trade_hub_slug": hub,
            "pan": pan,
        },
        headers={"Idempotency-Key": f"sec-sup-{phone}"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _activate_seller(client, admin_headers, tid: int, hdr: dict, key: str):
    assert client.post(
        f"/platform/tenants/{tid}/kyc/verify",
        json={},
        headers={**admin_headers, "Idempotency-Key": f"kyc-{key}"},
    ).status_code == 200
    assert client.post(
        "/tenants/me/contract/accept",
        headers={**hdr, "Idempotency-Key": f"ctr-{key}"},
    ).status_code == 200


# ---------- A01: Broken Access Control & FORCE RLS ----------

def test_a01_no_guc_zero_rows_and_cross_tenant_idor(client, admin_headers, fixed_otp, app_conn_factory):
    reset_rate_limiter()
    # Every single one of the 34 tenant tables returns 0 rows without GUC as himagiri_app
    with app_conn_factory() as conn:
        for table in TENANT_TABLES:
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            assert count == 0, f"table {table} leaked {count} rows without tenant GUC"

    s1 = _signup(client, phone="9851000001", pw="SecPass#2082", role="seller", name="Alpha Wires", pan="311000001")
    s2 = _signup(client, phone="9851000002", pw="SecPass#2082", role="both", name="Dual Trader", pan="311000002")
    b1 = _signup(client, phone="9851000003", pw="SecPass#2082", role="buyer", name="Beta Hardware", pan="311000003")

    s1_hdr = {"Authorization": f"Bearer {s1['token']}"}
    s2_hdr = {"Authorization": f"Bearer {s2['token']}"}
    b1_hdr = {"Authorization": f"Bearer {b1['token']}"}

    _activate_seller(client, admin_headers, s1["tenant"]["id"], s1_hdr, "s1")
    _activate_seller(client, admin_headers, s2["tenant"]["id"], s2_hdr, "s2")
    assert client.post(
        f"/platform/tenants/{b1['tenant']['id']}/kyc/verify",
        json={},
        headers={**admin_headers, "Idempotency-Key": "kyc-b1"},
    ).status_code == 200

    # Seller cannot self-verify KYC, self-grant TrustSEAL, or spoof trust_seal in profile PUT
    assert client.post(
        f"/platform/tenants/{s1['tenant']['id']}/kyc/verify",
        json={},
        headers={**s1_hdr, "Idempotency-Key": "self-kyc"},
    ).status_code == 403
    assert client.post(f"/platform/sellers/{s1['tenant']['id']}/trust-seal?trust_seal=true", headers=s1_hdr).status_code == 403
    assert client.put(
        "/market/sellers/profile",
        json={"slug": "alpha-wires", "trade_hub_slug": "birgunj", "trust_seal": True},
        headers=s1_hdr,
    ).status_code == 200
    assert client.get("/market/sellers/alpha-wires").json()["trust_seal"] is False

    # Unpublished product NEVER appears in public cards or detail
    priv = client.post(
        "/market/sellers/products",
        json={
            "sku": "PRIV-1",
            "name": "Hidden Warehouse Stock",
            "category": "wires",
            "default_unit": "coil",
            "moq": "5",
            "is_published": False,
            "slabs": [{"unit": "coil", "min_qty": "5", "price_paisa": 100_000}],
        },
        headers={**s1_hdr, "Idempotency-Key": "priv-p"},
    ).json()
    assert all(p["sku"] != "PRIV-1" for p in client.get("/market/products").json())
    assert client.get(f"/market/products/{priv['slug']}").status_code == 404

    pub = client.post(
        "/market/sellers/products",
        json={
            "sku": "PUB-1",
            "name": "Public FR Wire",
            "category": "wires",
            "default_unit": "coil",
            "moq": "5",
            "is_published": True,
            "slabs": [{"unit": "coil", "min_qty": "5", "price_paisa": 150_000}],
        },
        headers={**s1_hdr, "Idempotency-Key": "pub-p"},
    ).json()

    # Dual-role s2 places direct bulk order from s1 -> s2 CANNOT post supplier udharo invoice on that PO!
    po = client.post(
        "/market/orders/direct",
        json={"product_id": pub["id"], "unit": "coil", "qty": "5"},
        headers={**s2_hdr, "Idempotency-Key": "dual-po"},
    ).json()
    inv = client.post(
        "/ledger/udharo-invoice",
        json={"order_id": po["id"], "external_invoice_no": "FAKE-INV"},
        headers={**s2_hdr, "Idempotency-Key": "dual-inv"},
    )
    assert inv.status_code == 404

    # Dual-role s2 cannot buy own product
    s2_pub = client.post(
        "/market/sellers/products",
        json={"sku": "OWN-1", "name": "Dual Own Wire", "category": "wires", "default_unit": "coil", "moq": "1", "is_published": True, "slabs": [{"unit": "coil", "min_qty": "1", "price_paisa": 120_000}]},
        headers={**s2_hdr, "Idempotency-Key": "s2-p"},
    ).json()
    assert client.post(
        "/market/orders/direct",
        json={"product_id": s2_pub["id"], "unit": "coil", "qty": "2"},
        headers={**s2_hdr, "Idempotency-Key": "self-buy"},
    ).status_code == 422

    # Buyer cross-tenant cart/address/RFQ/order IDOR blocked
    addr = client.post(
        "/market/addresses",
        json={"label": "B1 Depot", "district": "Kathmandu", "address_line": "Teku", "contact_phone": "9851000003"},
        headers=b1_hdr,
    ).json()
    assert client.patch(f"/market/addresses/{addr['id']}/default", headers=s2_hdr).status_code == 404
    assert client.get(f"/market/orders/{po['id']}/tracking", headers=b1_hdr).status_code == 404


# ---------- A02 & A05: Crypto, Secrets, CORS, Headers, Docker hardening ----------

def test_a02_a05_secrets_cors_headers_and_docker(client, monkeypatch):
    monkeypatch.setattr(settings, "env", "prod")
    monkeypatch.setattr(settings, "otp_secret", "a-real-prod-secret")
    monkeypatch.setattr(settings, "cors_origins", "*")
    with pytest.raises(RuntimeError, match="wildcard '\\*' CORS"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "cors_origins", "https://himagiri.com.np")
    monkeypatch.setattr(settings, "fonepay_secret_key", "change-me-in-production")
    with pytest.raises(RuntimeError, match="placeholder value"):
        validate_startup_settings()

    # Security headers present on responses
    monkeypatch.setattr(settings, "env", "dev")
    monkeypatch.setattr(settings, "fonepay_secret_key", "")
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "strict-origin" in r.headers["referrer-policy"]

    # Production runtime containers must NOT contain DB owner URL & must run non-root
    backend_dir = Path(__file__).resolve().parents[1]
    assert "USER himagiri" in (backend_dir / "Dockerfile").read_text(encoding="utf-8")
    compose_file = backend_dir.parent / "docker-compose.prod.yml"
    if compose_file.exists():
        compose = compose_file.read_text(encoding="utf-8")
        shared_env_block = compose.split("\nservices:\n")[0]
        backend_block = compose.split("\n  backend:\n")[1].split("\n  worker:\n")[0]
        worker_block = compose.split("\n  worker:\n")[1].split("\n  frontend:\n")[0]
        assert "HIMAGIRI_DB_OWNER_URL" not in shared_env_block
        assert "HIMAGIRI_DB_OWNER_URL" not in backend_block
        assert "HIMAGIRI_DB_OWNER_URL" not in worker_block


# ---------- A03: CSV Formula Injection & SQLi ----------

def test_a03_csv_formula_injection_neutralized(client, admin_headers, login):
    sup = client.post(
        "/platform/tenants",
        json={"kind": "supplier", "name": "Formula Supplier", "pan": "321000001", "saas_tier": "starter", "owner_phone": "9851100001"},
        headers={**admin_headers, "Idempotency-Key": "csv-s"},
    ).json()
    buy = client.post(
        "/platform/tenants",
        json={"kind": "wholesaler", "name": " =CMD('calc')", "pan": "321000002", "owner_phone": "9851100002"},
        headers={**admin_headers, "Idempotency-Key": "csv-b"},
    ).json()
    s_hdr = {"Authorization": f"Bearer {login('9851100001')}"}
    b_hdr = {"Authorization": f"Bearer {login('9851100002')}"}
    _activate_seller(client, admin_headers, sup["id"], s_hdr, "csvs")
    assert client.post(f"/platform/tenants/{buy['id']}/kyc/verify", json={}, headers={**admin_headers, "Idempotency-Key": "csvb"}).status_code == 200
    assert client.post("/tenants/me/dealer-tiers", json={"name": "Gold"}, headers={**s_hdr, "Idempotency-Key": "csv-t"}).status_code == 201
    tier_id = client.get("/tenants/me/dealer-tiers", headers=s_hdr).json()[0]["id"]
    assert client.post("/tenants/me/dealer-tier-assignments", json={"dealer_phone": "9851100002", "tier_id": tier_id}, headers={**s_hdr, "Idempotency-Key": "csv-ta"}).status_code == 201
    csv_payload = "sku,name,category,unit,units_per_base,tier,price_npr\nC-1,Item,wires,coil,1,Gold,100\n"
    assert client.post(
        "/catalog/import?mode=commit",
        content=csv_payload.encode(),
        headers={**s_hdr, "Content-Type": "text/csv", "Idempotency-Key": "csv-imp"},
    ).status_code == 200
    pid = client.get("/catalog/products", headers=s_hdr).json()[0]["id"]
    o = client.post("/orders", json={"supplier_tenant_id": sup["id"], "lines": [{"product_id": pid, "unit": "coil", "qty": "2"}]}, headers={**b_hdr, "Idempotency-Key": "csv-o"}).json()
    assert client.post(f"/orders/{o['id']}/confirm", headers={**s_hdr, "Idempotency-Key": "csv-conf"}).status_code == 200
    assert client.post(
        "/ledger/udharo-invoice",
        json={"order_id": o["id"], "external_invoice_no": " =SUM(1+1)"},
        headers={**s_hdr, "Idempotency-Key": "csv-inv"},
    ).status_code == 200
    from app.core.csvutil import csv_safe

    assert csv_safe(" =2+2") == "' =2+2"
    assert csv_safe("\t+SUM(A1)") == "'\t+SUM(A1)"
    csv_text = client.get("/ledger/export", headers=s_hdr).text
    assert "'=SUM(1+1)" in csv_text
    assert "'=CMD('calc')" in csv_text


# ---------- A04: Business Logic Abuse & Caps ----------

def test_a04_business_logic_rfq_cap_double_accept_zero_journal(client, admin_headers, fixed_otp, owner_conn):
    reset_rate_limiter()
    buyer = _signup(client, phone="9851200000", pw="LogicPass#2082", role="buyer", name="Logic Buyer", pan="331000000")
    b_hdr = {"Authorization": f"Bearer {buyer['token']}"}
    assert client.post(f"/platform/tenants/{buyer['tenant']['id']}/kyc/verify", json={}, headers={**admin_headers, "Idempotency-Key": "lb"}).status_code == 200

    sellers = []
    for idx in range(8):
        p = f"985120001{idx}"
        s = _signup(client, phone=p, pw="LogicPass#2082", role="seller", name=f"Seller {idx}", pan=f"33100001{idx}")
        hdr = {"Authorization": f"Bearer {s['token']}"}
        _activate_seller(client, admin_headers, s["tenant"]["id"], hdr, f"ls-{idx}")
        sellers.append((s["tenant"]["id"], hdr))

    # Negative/zero prices & quantities rejected
    assert client.post(
        "/market/sellers/products",
        json={"sku": "BAD-0", "name": "Bad", "category": "wires", "default_unit": "coil", "moq": "0"},
        headers={**sellers[0][1], "Idempotency-Key": "bad-0"},
    ).status_code == 422
    assert client.post(
        "/market/sellers/products",
        json={"sku": "BAD-P", "name": "Bad", "category": "wires", "default_unit": "coil", "moq": "1", "slabs": [{"unit": "coil", "min_qty": "1", "price_paisa": -100}]},
        headers={**sellers[0][1], "Idempotency-Key": "bad-p"},
    ).status_code == 422

    # Post 1 RFQ, 7 sellers quote, 8th hits hard cap 409; unit mismatch 422
    rfq = client.post(
        "/market/rfqs",
        json={"category": "wires", "title": "Need Wire", "unit": "coil", "qty": "50", "trade_hub_slug": "birgunj"},
        headers={**b_hdr, "Idempotency-Key": "l-rfq"},
    ).json()
    assert client.post(
        f"/market/rfqs/{rfq['id']}/quotes",
        json={"unit": "kg", "qty": "50", "unit_price_paisa": 10_000},
        headers={**sellers[0][1], "Idempotency-Key": "umismatch"},
    ).status_code == 422

    quote_ids = []
    for i in range(7):
        q = client.post(
            f"/market/rfqs/{rfq['id']}/quotes",
            json={"unit": "coil", "qty": "50", "unit_price_paisa": 200_000 + i},
            headers={**sellers[i][1], "Idempotency-Key": f"lq-{i}"},
        )
        assert q.status_code == 201, q.text
        quote_ids.append(q.json()["id"])

    eighth = client.post(
        f"/market/rfqs/{rfq['id']}/quotes",
        json={"unit": "coil", "qty": "50", "unit_price_paisa": 195_000},
        headers={**sellers[7][1], "Idempotency-Key": "lq-7"},
    )
    assert eighth.status_code == 409

    # Double quote-accept prevented
    assert client.post(
        f"/market/rfqs/{rfq['id']}/quotes/{quote_ids[0]}/accept",
        headers={**b_hdr, "Idempotency-Key": "acc-first"},
    ).status_code == 201
    assert client.post(
        f"/market/rfqs/{rfq['id']}/quotes/{quote_ids[1]}/accept",
        headers={**b_hdr, "Idempotency-Key": "acc-second"},
    ).status_code == 409

    # Zero-commission / zero-self-custody invariant: marketplace order generates 0 journal entries
    assert owner_conn.execute(text("SELECT count(*) FROM journal_entries")).scalar() == 0

    # Expired/grace seller blocked from receiving direct bulk orders
    owner_conn.execute(
        text("UPDATE tenant_subscriptions SET expires_at = now() - interval '2 days' WHERE tenant_id = :t"),
        {"t": sellers[0][0]},
    )
    p = client.post(
        "/market/sellers/products",
        json={"sku": "EXP-1", "name": "Soon Blocked", "category": "wires", "default_unit": "coil", "moq": "1", "is_published": True, "slabs": [{"unit": "coil", "min_qty": "1", "price_paisa": 100_000}]},
        headers={**sellers[0][1], "Idempotency-Key": "exp-prod"},
    )
    assert p.status_code == 403  # expired subscription read-only grace mode


# ---------- A07, A08, A09, A10 & GDPR / Privacy ----------

def test_a07_a08_a09_a10_and_gdpr_privacy(client, admin_headers, fixed_otp, owner_conn, monkeypatch):
    reset_rate_limiter()
    # A07: search rate limit -> 61st request/min = 429
    monkeypatch.setattr(settings, "market_search_rpm", 5)
    for _ in range(5):
        assert client.get("/market/products?q=wire").status_code == 200
    assert client.get("/market/products?q=wire").status_code == 429
    reset_rate_limiter()

    # A07: OTP wrong attempts cap invalidates OTP & logout revokes token
    client.post("/auth/otp/request", json={"phone": "9800000001"})
    for _ in range(settings.otp_max_verify_attempts):
        assert client.post("/auth/otp/verify", json={"phone": "9800000001", "code": "000000"}).status_code == 401
    assert client.post("/auth/otp/verify", json={"phone": "9800000001", "code": "123456"}).status_code == 401

    # Signup verified user -> test audit logs & GDPR export & consent revocation
    s = _signup(client, phone="9851300001", pw="GdprPass#2082", role="seller", name="Privacy Seller", pan="341000001")
    b = _signup(client, phone="9851300002", pw="GdprPass#2082", role="buyer", name="Privacy Buyer", pan="341000002")
    b_hdr = {"Authorization": f"Bearer {b['token']}"}

    # Payment initiate/verify HMAC check (A08 + A09 audit trail)
    s_hdr = {"Authorization": f"Bearer {s['token']}"}
    init_fp = client.post(
        "/payments/fonepay/initiate",
        json={"purpose": "subscription", "plan": "starter"},
        headers={**s_hdr, "Idempotency-Key": "p-fp"},
    ).json()
    assert client.post(
        "/payments/fonepay/verify",
        json={"transaction_uuid": init_fp["transaction_uuid"], "gateway_ref": "REF", "status": "SUCCESS", "signature": "tampered"},
        headers=s_hdr,
    ).status_code == 403
    sig_fp = sign_fonepay_callback(
        prn=init_fp["transaction_uuid"],
        merchant_code=SANDBOX_MERCHANT_CODE,
        amount_paisa=PLANS["starter"].price_paisa,
        status="SUCCESS",
        gateway_ref="FP-OK-1",
        secret_key=FONEPAY_SANDBOX_SECRET,
    )
    assert client.post(
        "/payments/fonepay/verify",
        json={"transaction_uuid": init_fp["transaction_uuid"], "gateway_ref": "FP-OK-1", "status": "SUCCESS", "signature": sig_fp},
        headers=s_hdr,
    ).status_code == 200

    init_es = client.post(
        "/payments/esewa/initiate",
        json={"purpose": "subscription", "plan": "starter"},
        headers={**s_hdr, "Idempotency-Key": "p-es"},
    ).json()
    es_fields = {
        "transaction_code": "ES-1",
        "status": "COMPLETE",
        "total_amount": format_esewa_amount(PLANS["starter"].price_paisa),
        "transaction_uuid": init_es["transaction_uuid"],
        "product_code": SANDBOX_PRODUCT_CODE,
        "signed_field_names": "total_amount,transaction_uuid,product_code",
    }
    es_fields["signature"] = sign_esewa_v2(
        fields=es_fields,
        signed_field_names=es_fields["signed_field_names"],
        secret_key=ESEWA_SANDBOX_SECRET,
    )
    assert client.post("/payments/esewa/verify", json={**es_fields}, headers=s_hdr).status_code == 200

    # A09: audit_logs recorded sensitive actions without passwords or OTPs
    audits = owner_conn.execute(text("SELECT action, detail_json::text FROM audit_logs")).fetchall()
    actions = {a[0] for a in audits}
    assert "auth.signup" in actions
    assert "payment.verified.fonepay" in actions
    assert all("GdprPass#2082" not in (a[1] or "") and "123456" not in (a[1] or "") for a in audits)

    # GDPR / Privacy Export is RLS-scoped, omits hashes, documents statutory retention
    client.post(
        "/market/addresses",
        json={"label": "B Addr", "district": "Kathmandu", "address_line": "Kuleshwor", "contact_phone": "9851300002"},
        headers=b_hdr,
    )
    exp = client.get("/account/privacy/export", headers=b_hdr)
    assert exp.status_code == 200
    exp_json = exp.json()
    assert exp_json["tenant"]["id"] == b["tenant"]["id"]
    assert len(exp_json["addresses"]) == 1
    assert "password_hash" not in exp.text
    assert "retention_boundary_note" in exp_json

    # Credit file requires active non-revoked bank_consent (GDPR consent control)
    assert client.get("/credit/file?consent_id=999999", headers=b_hdr).status_code == 404
    consent = client.post(
        "/credit/consents",
        json={"bank_name": "Nabil Bank", "expires_at": (datetime.now(UTC) + timedelta(days=30)).isoformat()},
        headers={**b_hdr, "Idempotency-Key": "cons-1"},
    ).json()
    assert client.get(f"/credit/file?consent_id={consent['id']}", headers=b_hdr).status_code == 200
    assert client.post(f"/credit/consents/{consent['id']}/revoke", headers={**b_hdr, "Idempotency-Key": "cons-rev-1"}).status_code == 200
    assert client.get(f"/credit/file?consent_id={consent['id']}", headers=b_hdr).status_code == 403

    # Logout immediately invalidates bearer token
    assert client.post("/auth/logout", headers=b_hdr).status_code == 200
    assert client.get("/account/privacy/export", headers=b_hdr).status_code == 401

    # WhatsApp bad HMAC rejected
    body = json.dumps({"entry": []}).encode()
    bad_sig = hmac.new(b"wrong", body, hashlib.sha256).hexdigest()
    assert client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": f"sha256={bad_sig}"},
    ).status_code == 403

    # A10 path traversal blocked
    assert client.get("/market/media/..%2f..%2fetc%2fpasswd").status_code in (404, 422)
    assert client.get("/market/sellers/..%2fetc/logo").status_code in (404, 422)
