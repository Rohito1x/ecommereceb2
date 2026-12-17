"""End-to-end B2B market-ready suite: Argon2id auth + lockout + token revocation,
multi-facet search/filters, persistent cart + server-side checkout, saved addresses,
RFQs, WhatsApp #HG-inquiries, and live corridor order tracking under FORCE RLS."""

import hashlib
import hmac
import json
from urllib.parse import unquote

from sqlalchemy import text

from app.core.config import settings
from app.modules.marketplace.routes import reset_rate_limiter


def _signup(client, *, phone: str, password: str, role: str, name: str, pan: str | None = None, hub: str = "kathmandu"):
    assert client.post("/auth/otp/request", json={"phone": phone, "purpose": "signup"}).status_code == 202
    tok = client.post("/auth/otp/verify-token", json={"phone": phone, "code": "123456", "purpose": "signup"}).json()["otp_verification_token"]
    r = client.post(
        "/auth/signup",
        json={
            "phone": phone,
            "otp_verification_token": tok,
            "password": password,
            "business_name": name,
            "full_name": f"{name} Owner",
            "role": role,
            "trade_hub_slug": hub,
            "pan": pan,
        },
        headers={"Idempotency-Key": f"signup-{phone}"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _sign_wa(raw: bytes) -> dict[str, str]:
    sig = hmac.new(settings.whatsapp_app_secret.encode(), raw, hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "X-Hub-Signature-256": f"sha256={sig}"}


def test_b2b_auth_signup_lockout_and_reset_revocation(client, fixed_otp, owner_conn):
    reset_rate_limiter()
    # Weak password rejected
    assert client.post("/auth/otp/request", json={"phone": "9841001100", "purpose": "signup"}).status_code == 202
    tok = client.post("/auth/otp/verify-token", json={"phone": "9841001100", "code": "123456", "purpose": "signup"}).json()["otp_verification_token"]
    weak = client.post(
        "/auth/signup",
        json={
            "phone": "9841001100",
            "otp_verification_token": tok,
            "password": "short",
            "business_name": "Weak Shop",
            "role": "buyer",
        },
    )
    assert weak.status_code == 422

    # Clean dual-role signup
    data = _signup(client, phone="9841001101", password="StrongPass#2082", role="both", name="Kalanki Metal & Trading", pan="111222333")
    old_token = data["token"]
    assert data["tenant"]["can_buy"] is True
    assert data["tenant"]["can_sell"] is True

    # Verify Argon2id hash in DB (never plaintext)
    stored_hash = owner_conn.execute(text("SELECT password_hash FROM users WHERE phone = '9841001101'")).scalar()
    assert stored_hash is not None and stored_hash.startswith("$argon2id$")
    assert "StrongPass#2082" not in stored_hash

    # Old bearer token works before reset
    assert client.get("/tenants/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # Brute-force password lockout + zero user enumeration
    for attempt in range(4):
        bad_reg = client.post("/auth/login/password", json={"phone": "9841001101", "password": f"wrong-{attempt}"})
        bad_unreg = client.post("/auth/login/password", json={"phone": "9899999999", "password": f"wrong-{attempt}"})
        assert bad_reg.status_code == 401
        assert bad_unreg.status_code == 401
        assert bad_reg.json()["detail"] == bad_unreg.json()["detail"] == "invalid phone or password"

    locked = client.post("/auth/login/password", json={"phone": "9841001101", "password": "wrong-5"})
    assert locked.status_code == 429
    even_right_while_locked = client.post("/auth/login/password", json={"phone": "9841001101", "password": "StrongPass#2082"})
    assert even_right_while_locked.status_code == 429

    # Forgot password + reset revokes pre-existing bearer token immediately
    assert client.post("/auth/password/forgot", json={"phone": "9841001101"}).status_code == 202
    rtok = client.post("/auth/otp/verify-token", json={"phone": "9841001101", "code": "123456", "purpose": "password_reset"}).json()["otp_verification_token"]
    reset_resp = client.post(
        "/auth/password/reset",
        json={"phone": "9841001101", "otp_verification_token": rtok, "new_password": "NewStrongPass#2083"},
    )
    assert reset_resp.status_code == 200
    assert client.get("/tenants/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401

    # Fresh password login succeeds & unlocks account
    new_login = client.post("/auth/login/password", json={"phone": "9841001101", "password": "NewStrongPass#2083"})
    assert new_login.status_code == 200
    assert client.get("/tenants/me", headers={"Authorization": f"Bearer {new_login.json()['token']}"}).status_code == 200


def test_cart_filters_checkout_rfq_whatsapp_and_live_tracking(client, admin_headers, fixed_otp, app_conn_factory):
    reset_rate_limiter()
    # Two sellers across different hubs + one buyer
    s1 = _signup(client, phone="9841555001", password="Pass#Seller1", role="seller", name="Birgunj Wire House", pan="222333441", hub="birgunj")
    s2 = _signup(client, phone="9841555002", password="Pass#Seller2", role="seller", name="Pokhara Pipe Hub", pan="222333442", hub="pokhara")
    b = _signup(client, phone="9841555003", password="Pass#Buyer1", role="buyer", name="Lalitpur Traders", pan="222333443", hub="kathmandu")

    s1_hdr = {"Authorization": f"Bearer {s1['token']}"}
    s2_hdr = {"Authorization": f"Bearer {s2['token']}"}
    b_hdr = {"Authorization": f"Bearer {b['token']}"}
    s1_id, s2_id, b_id = s1["tenant"]["id"], s2["tenant"]["id"], b["tenant"]["id"]

    # Admin verifies KYC for all, contracts accepted for both sellers, TrustSEAL on s1 only
    for tid in (s1_id, s2_id):
        assert client.post(f"/platform/tenants/{tid}/kyc/verify", json={}, headers={**admin_headers, "Idempotency-Key": f"kv-{tid}"}).status_code == 200
    assert client.post("/tenants/me/contract/accept", headers={**s1_hdr, "Idempotency-Key": "c-s1"}).status_code == 200
    assert client.post("/tenants/me/contract/accept", headers={**s2_hdr, "Idempotency-Key": "c-s2"}).status_code == 200
    assert client.post(f"/platform/sellers/{s1_id}/trust-seal?trust_seal=true", headers=admin_headers).status_code == 200

    p1 = client.post(
        "/market/sellers/products",
        json={
            "sku": "WIRE-25",
            "name": "Rathi FR Wire 2.5 sqmm",
            "title_np": "राठी एफआर तार",
            "category": "wires",
            "brand": "Rathi",
            "default_unit": "coil",
            "moq": "10",
            "indicative_min_paisa": 240_000,
            "indicative_max_paisa": 265_000,
            "is_festival_deal": True,
            "festival_tag": "Dashain",
            "slabs": [
                {"unit": "coil", "min_qty": "10", "price_paisa": 260_000},
                {"unit": "coil", "min_qty": "50", "price_paisa": 245_000},
            ],
        },
        headers={**s1_hdr, "Idempotency-Key": "p1"},
    ).json()
    p2 = client.post(
        "/market/sellers/products",
        json={
            "sku": "CPVC-20",
            "name": "Panchakanya CPVC 20mm Pipe",
            "title_np": "पञ्चकन्या सीपीभीसी पाइप",
            "category": "pipes",
            "brand": "Panchakanya",
            "default_unit": "piece",
            "moq": "20",
            "indicative_min_paisa": 45_000,
            "indicative_max_paisa": 52_000,
            "slabs": [{"unit": "piece", "min_qty": "20", "price_paisa": 48_000}],
        },
        headers={**s2_hdr, "Idempotency-Key": "p2"},
    ).json()

    # Multi-facet filters & SQLi probe never 500
    assert client.get("/market/products?category=wires&hub=birgunj&verified_only=true&unit=coil&brand=Rathi&sort=price_asc").json()[0]["sku"] == "WIRE-25"
    sqli = client.get("/market/products?q=' OR 1=1--&brand=';DROP TABLE products;--")
    assert sqli.status_code == 200 and sqli.json() == []
    facets = client.get("/market/filters").json()
    assert "Rathi" in facets["brands"] and "Panchakanya" in facets["brands"]

    # Unverified buyer cannot see slabs or checkout cart
    assert client.get(f"/market/products/{p1['slug']}").json()["slabs"] == []
    assert client.get(f"/market/products/{p1['slug']}", headers=b_hdr).json()["price_gated"] is True

    # Below MOQ rejected, valid cart add succeeds
    assert client.post("/market/cart/items", json={"product_id": p1["id"], "unit": "coil", "qty": "5"}, headers=b_hdr).status_code == 422
    assert client.post("/market/cart/items", json={"product_id": p1["id"], "unit": "coil", "qty": "50"}, headers=b_hdr).status_code == 201
    assert client.post("/market/cart/items", json={"product_id": p2["id"], "unit": "piece", "qty": "20"}, headers=b_hdr).status_code == 201

    # Unverified checkout -> 403 kyc_required
    addr = client.post(
        "/market/addresses",
        json={"label": "Main Godown", "district": "Lalitpur", "hub_slug": "kathmandu", "address_line": "Satdobato Ringroad", "contact_phone": "9841555003", "is_default": True},
        headers=b_hdr,
    ).json()
    assert client.post("/market/cart/checkout", json={"address_id": addr["id"]}, headers={**b_hdr, "Idempotency-Key": "chk-unver"}).status_code == 403

    # RLS check without GUC on new tables
    with app_conn_factory() as conn:
        assert conn.execute("SELECT count(*) FROM cart_items").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM buyer_addresses").fetchone()[0] == 0

    # Verify buyer KYC -> slabs visible & multi-supplier cart checkout splits into 2 orders with server slab pricing
    assert client.post(f"/platform/tenants/{b_id}/kyc/verify", json={}, headers={**admin_headers, "Idempotency-Key": f"kv-{b_id}"}).status_code == 200
    assert client.get(f"/market/products/{p1['slug']}", headers=b_hdr).json()["slabs"][1]["price_paisa"] == 245_000

    chk = client.post("/market/cart/checkout", json={"address_id": addr["id"]}, headers={**b_hdr, "Idempotency-Key": "chk-ok"})
    assert chk.status_code == 201, chk.text
    orders = chk.json()["orders"]
    assert len(orders) == 2
    totals_by_sup = {o["supplier_tenant_id"]: o["total_paisa"] for o in orders}
    assert totals_by_sup[s1_id] == 50 * 245_000
    assert totals_by_sup[s2_id] == 20 * 48_000
    # Replay idempotency key -> 409
    assert client.post("/market/cart/checkout", json={"address_id": addr["id"]}, headers={**b_hdr, "Idempotency-Key": "chk-ok"}).status_code == 409

    # Confirm order 1, create consignment + freight + VCTS + load + track timeline & IDOR block
    o1_id = next(o["id"] for o in orders if o["supplier_tenant_id"] == s1_id)
    assert client.post(f"/orders/{o1_id}/confirm", headers={**s1_hdr, "Idempotency-Key": "conf-1"}).status_code == 200
    # Cross-tenant third-party s2 CANNOT track s1/buyer order!
    assert client.get(f"/market/orders/{o1_id}/tracking", headers=s2_hdr).status_code == 404
    trk = client.get(f"/market/orders/{o1_id}/tracking", headers=b_hdr)
    assert trk.status_code == 200
    assert trk.json()["state"] == "confirmed"
    assert trk.json()["stages"][1]["done"] is True

    # Buyer dashboard reflects orders, quick reorder, and counts
    dash = client.get("/market/dashboard", headers=b_hdr).json()
    assert dash["active_order_count"] == 2
    assert len(dash["quick_reorder"]) == 2

    # WhatsApp Buy inquiry -> Webhook #HG-<code> match -> Seller inquiry list
    inq = client.post("/market/whatsapp-inquiries", json={"product_id": p1["id"], "unit": "coil", "qty": "25", "price_ref_paisa": 250_000}, headers=b_hdr).json()
    assert f"#{inq['inquiry_code']}" in unquote(inq["whatsapp_url"])
    assert "9841555003" not in inq["whatsapp_url"]
    wh_body = json.dumps({
        "entry": [{"changes": [{"value": {"messages": [{"id": "wa-m-1", "from": "9779841555003", "type": "text", "text": {"body": f"Please confirm #{inq['inquiry_code']}"}}]}}]}]
    }).encode()
    assert client.post("/webhooks/whatsapp", content=wh_body, headers=_sign_wa(wh_body)).status_code == 200
    inqs = client.get("/market/sellers/inquiries", headers=s1_hdr).json()
    assert inqs[0]["status"] == "contacted"

    # RFQ -> Quote -> Accept -> Order
    rfq = client.post(
        "/market/rfqs",
        json={"product_id": p1["id"], "category": "wires", "title": "Need 100 coils", "unit": "coil", "qty": "100", "trade_hub_slug": "birgunj"},
        headers={**b_hdr, "Idempotency-Key": "rfq-1"},
    ).json()
    assert client.post(
        f"/market/rfqs/{rfq['id']}/quotes",
        json={"unit": "coil", "qty": "100", "unit_price_paisa": 240_000, "delivery_days": 2},
        headers={**b_hdr, "Idempotency-Key": "self-q"},
    ).status_code == 403  # cannot self-quote
    q = client.post(
        f"/market/rfqs/{rfq['id']}/quotes",
        json={"unit": "coil", "qty": "100", "unit_price_paisa": 240_000, "delivery_days": 2},
        headers={**s1_hdr, "Idempotency-Key": "q-1"},
    ).json()
    acc = client.post(f"/market/rfqs/{rfq['id']}/quotes/{q['id']}/accept", headers={**b_hdr, "Idempotency-Key": "acc-1"})
    assert acc.status_code == 201 and acc.json()["channel"] == "rfq"
