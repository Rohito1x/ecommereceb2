"""SaaS subscriptions: 90-day pilot, plan caps, read-only grace mode, and
platform-admin plan/payment control (BIGINT paisa)."""

from sqlalchemy import text

from app.core.money import SAAS_PRICES_PAISA


def _sub(client, headers):
    r = client.get("/tenants/me/subscription", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_new_supplier_starts_on_a_90_day_pilot(client, supplier_factory):
    sup = supplier_factory(1)
    state = _sub(client, sup["owner"])
    assert state["kind"] == "supplier"
    assert state["plan"] == "pilot"
    assert state["expired"] is False
    assert state["price_paisa"] == 0
    assert state["max_skus"] == 500 and state["max_users"] == 3


def test_wholesalers_are_free_forever(client, wholesaler_factory):
    buyer = wholesaler_factory(1)
    state = _sub(client, buyer["owner"])
    assert state == {
        "kind": "wholesaler", "plan": "free", "expires_at": None, "expired": False,
        "price_paisa": 0, "max_skus": None, "max_users": None,
    }


def test_sku_cap_blocks_an_import_past_the_plan_limit(client, supplier_factory, owner_conn):
    sup = supplier_factory(1)
    owner_conn.execute(
        text(
            "INSERT INTO products (tenant_id, sku, name, category, created_at) "
            "SELECT :t, 'BULK-' || g, 'Bulk ' || g, 'electricals', now() "
            "FROM generate_series(1, 500) AS g"
        ),
        {"t": sup["id"]},
    )
    csv = ("sku,name,category,unit,units_per_base,tier,price_npr\n"
           "ONE-TOO-MANY,One too many,electricals,piece,1,gold,100\n")
    r = client.post(
        "/catalog/import?mode=commit", content=csv.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv",
                 "Idempotency-Key": "k-cap"},
    )
    assert r.status_code == 403, r.text
    assert r.json()["detail"].startswith("sku_cap_exceeded")


def test_user_cap_blocks_the_fourth_staff_login(client, supplier_factory):
    sup = supplier_factory(1)  # owner counts as user #1
    for i, phone in enumerate(("9811111101", "9811111102")):
        r = client.post(
            "/tenants/me/users", json={"phone": phone, "full_name": f"Staff {i}"},
            headers={**sup["owner"], "Idempotency-Key": f"k-staff-{i}"},
        )
        assert r.status_code == 201, r.text
    r = client.post(
        "/tenants/me/users", json={"phone": "9811111103"},
        headers={**sup["owner"], "Idempotency-Key": "k-staff-3"},
    )
    assert r.status_code == 403, r.text
    assert r.json()["detail"].startswith("user_cap_exceeded")


def test_expired_subscription_is_read_only_grace_mode(
    client, supplier_factory, wholesaler_factory, owner_conn
):
    sup = supplier_factory(1)
    buyer = wholesaler_factory(1)
    csv = ("sku,name,category,unit,units_per_base,tier,price_npr\n"
           "ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000\n")
    assert client.post(
        "/catalog/import?mode=commit", content=csv.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-cat"},
    ).status_code == 200
    tiers = client.get("/tenants/me/dealer-tiers", headers=sup["owner"]).json()
    gold = next(t for t in tiers if t["name"] == "gold")
    assert client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": buyer["phone"], "tier_id": gold["id"]},
        headers={**sup["owner"], "Idempotency-Key": "k-asg"},
    ).status_code == 201
    r = client.post(
        "/orders",
        json={"supplier_tenant_id": sup["id"],
              "lines": [{"product_id": 1, "unit": "bundle", "qty": "2"}]},
        headers={**buyer["owner"], "Idempotency-Key": "k-draft"},
    )
    assert r.status_code == 201, r.text
    draft_id = r.json()["id"]

    owner_conn.execute(
        text("UPDATE tenant_subscriptions SET expires_at = now() - interval '1 day' "
             "WHERE tenant_id = :t"),
        {"t": sup["id"]},
    )

    assert _sub(client, sup["owner"])["expired"] is True

    # writes are blocked, with a clear grace-mode message
    r = client.post(
        "/catalog/import?mode=commit", content=csv.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-cat2"},
    )
    assert r.status_code == 403 and r.json()["detail"].startswith("subscription_expired")
    r = client.post(
        f"/orders/{draft_id}/confirm",
        headers={**sup["owner"], "Idempotency-Key": "k-confirm"},
    )
    assert r.status_code == 403 and r.json()["detail"].startswith("subscription_expired")
    r = client.post(
        "/orders",
        json={"supplier_tenant_id": sup["id"],
              "lines": [{"product_id": 1, "unit": "bundle", "qty": "1"}]},
        headers={**buyer["owner"], "Idempotency-Key": "k-buyer-blocked"},
    )
    assert r.status_code == 403 and r.json()["detail"].startswith("subscription_expired")

    # reads and the Tally CSV export keep working in grace mode
    assert client.get("/catalog/products", headers=sup["owner"]).status_code == 200
    assert client.get("/ledger/export", headers=sup["owner"]).status_code == 200


def test_admin_assigns_a_plan_and_records_a_renewal_payment(client, supplier_factory, admin_headers):
    sup = supplier_factory(1)
    r = client.post(
        f"/platform/tenants/{sup['id']}/subscription",
        json={"plan": "growth"},
        headers={**admin_headers, "Idempotency-Key": "k-plan"},
    )
    assert r.status_code == 200, r.text
    state = _sub(client, sup["owner"])
    assert state["plan"] == "growth"
    assert state["max_skus"] == 2000 and state["max_users"] == 10
    assert state["price_paisa"] == SAAS_PRICES_PAISA["growth"]

    r = client.post(
        f"/platform/tenants/{sup['id']}/subscription/payments",
        json={"method": "fonepay", "bank_ref": "FP-2074-0001", "amount_paisa": 100},
        headers={**admin_headers, "Idempotency-Key": "k-pay-bad"},
    )
    assert r.status_code == 422  # amount must match the plan price exactly

    r = client.post(
        f"/platform/tenants/{sup['id']}/subscription/payments",
        json={"method": "fonepay", "bank_ref": "FP-2074-0001",
              "amount_paisa": SAAS_PRICES_PAISA["growth"]},
        headers={**admin_headers, "Idempotency-Key": "k-pay"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["bank_ref"] == "FP-2074-0001" and body["plan"] == "growth"

    # the same bank reference can never be posted twice
    r = client.post(
        f"/platform/tenants/{sup['id']}/subscription/payments",
        json={"method": "connectips", "bank_ref": "FP-2074-0001",
              "amount_paisa": SAAS_PRICES_PAISA["growth"]},
        headers={**admin_headers, "Idempotency-Key": "k-pay-dup"},
    )
    assert r.status_code == 409


def test_subscription_control_is_admin_only(client, supplier_factory, wholesaler_factory,
                                            admin_headers):
    sup = supplier_factory(1)
    buyer = wholesaler_factory(1)
    assert client.post(
        f"/platform/tenants/{sup['id']}/subscription", json={"plan": "growth"},
        headers={**sup["owner"], "Idempotency-Key": "k-not-admin"},
    ).status_code == 403
    # wholesalers are free forever — no plan to assign
    r = client.post(
        f"/platform/tenants/{buyer['id']}/subscription", json={"plan": "growth"},
        headers={**admin_headers, "Idempotency-Key": "k-wh-plan"},
    )
    assert r.status_code == 422
