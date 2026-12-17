"""Order lifecycle: buyer creates, supplier confirms, either side cancels a
draft. Exact paisa math, mandatory Idempotency-Key, outbox events, RLS
isolation between suppliers and buyers."""

from sqlalchemy import text

CATALOG = """sku,name,category,unit,units_per_base,tier,price_npr
ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000
WIRE-CU,Copper wire 2.5mm,wires,kg,1,gold,132
BOLT-M8,Hex bolt M8,fasteners,piece,1,silver,90
"""


def _setup(client, admin_headers, supplier_factory, wholesaler_factory):
    sup = supplier_factory(1, tiers=("gold", "silver"))
    buyer = wholesaler_factory(1)
    r = client.post(
        "/catalog/import?mode=commit",
        content=CATALOG.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-cat"},
    )
    assert r.status_code == 200, r.text
    # assign buyer's phone to the gold tier
    tiers = client.get("/tenants/me/dealer-tiers", headers=sup["owner"]).json()
    gold = next(t for t in tiers if t["name"] == "gold")
    r = client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": buyer["phone"], "tier_id": gold["id"]},
        headers={**sup["owner"], "Idempotency-Key": "k-asg"},
    )
    assert r.status_code == 201
    catalog = client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=buyer["owner"]).json()
    by_sku = {row["sku"]: row for row in catalog}
    return sup, buyer, by_sku


def _order_payload(sup, by_sku):
    lines = [
        {"product_id": by_sku["ROD-TMT"]["product_id"], "unit": "bundle", "qty": "2"},
        {"product_id": by_sku["WIRE-CU"]["product_id"], "unit": "kg", "qty": "0.5"},
    ]
    return {"supplier_tenant_id": sup["id"], "lines": lines}


def test_buyer_creates_order_exact_money_and_outbox(
    client, admin_headers, supplier_factory, wholesaler_factory, owner_conn
):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    r = client.post(
        "/orders",
        json=_order_payload(sup, by_sku),
        headers={**buyer["owner"], "Idempotency-Key": "k-order-1"},
    )
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["state"] == "draft"
    assert order["total_paisa"] == 29_006_600  # 2×14,500,000 + 0.5×13,200 — exact
    l2 = order["lines"][1]
    assert l2["qty"] == "1/2" and l2["line_total_paisa"] == 6_600

    rows = owner_conn.execute(
        text("SELECT topic, payload FROM outbox_events ORDER BY id")
    ).fetchall()
    created = [p for t, p in rows if t == "order.created"]
    assert created and isinstance(created[0]["total_paisa"], int)
    assert created[0]["total_paisa"] == 29_006_600
    assert created[0]["buyer_tenant_id"] == buyer["id"]
    assert created[0]["supplier_tenant_id"] == sup["id"]


def test_order_requires_idempotency_key(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    r = client.post("/orders", json=_order_payload(sup, by_sku), headers=buyer["owner"])
    assert r.status_code == 422


def test_order_replay_409_single_order(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    payload = _order_payload(sup, by_sku)
    assert client.post("/orders", json=payload, headers={**buyer["owner"], "Idempotency-Key": "k-x"}).status_code == 201
    assert client.post("/orders", json=payload, headers={**buyer["owner"], "Idempotency-Key": "k-x"}).status_code == 409
    assert len(client.get("/orders", headers=buyer["owner"]).json()) == 1


def test_order_line_without_tier_price_422(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, _ = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    # BOLT-M8 is priced for silver only; the gold buyer cannot even see it in
    # their catalog. Get its id from the supplier's own product list.
    bolt = next(
        p for p in client.get("/catalog/products", headers=sup["owner"]).json() if p["sku"] == "BOLT-M8"
    )
    lines = [{"product_id": bolt["id"], "unit": "piece", "qty": "10"}]
    r = client.post(
        "/orders",
        json={"supplier_tenant_id": sup["id"], "lines": lines},
        headers={**buyer["owner"], "Idempotency-Key": "k-bolt"},
    )
    assert r.status_code == 422
    assert "no price" in str(r.json()["detail"])


def test_supplier_confirms_order(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    order = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o"}
    ).json()
    oid = order["id"]

    r = client.post(
        f"/orders/{oid}/confirm", headers={**sup["owner"], "Idempotency-Key": "k-conf"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "confirmed"

    topics = [
        t
        for (t,) in owner_conn.execute(text("SELECT topic FROM outbox_events ORDER BY id")).fetchall()
    ]
    assert "order.confirmed" in topics


def test_buyer_cannot_confirm(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    order = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o"}
    ).json()
    r = client.post(f"/orders/{order['id']}/confirm", headers={**buyer["owner"], "Idempotency-Key": "k-c"})
    assert r.status_code == 403


def test_confirm_non_draft_409(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    order = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o"}
    ).json()
    assert client.post(f"/orders/{order['id']}/confirm", headers={**sup["owner"], "Idempotency-Key": "k-c1"}).status_code == 200
    r = client.post(f"/orders/{order['id']}/confirm", headers={**sup["owner"], "Idempotency-Key": "k-c2"})
    assert r.status_code == 409


def test_cancel_draft_by_either_side(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    order = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o"}
    ).json()

    # supplier cancels the draft
    r = client.post(f"/orders/{order['id']}/cancel", headers={**sup["owner"], "Idempotency-Key": "k-x1"})
    assert r.status_code == 200 and r.json()["state"] == "cancelled"

    # buyer creates another draft and cancels it themselves
    order2 = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o2"}
    ).json()
    r = client.post(f"/orders/{order2['id']}/cancel", headers={**buyer["owner"], "Idempotency-Key": "k-x2"})
    assert r.status_code == 200 and r.json()["state"] == "cancelled"

    # cancelling a cancelled order → 409
    r = client.post(f"/orders/{order2['id']}/cancel", headers={**buyer["owner"], "Idempotency-Key": "k-x3"})
    assert r.status_code == 409


def test_order_isolation_rls(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    other_supplier = supplier_factory(2)
    other_buyer = wholesaler_factory(2)
    order = client.post(
        "/orders", json=_order_payload(sup, by_sku), headers={**buyer["owner"], "Idempotency-Key": "k-o"}
    ).json()

    # supplier sees their order book
    assert len(client.get("/orders", headers=sup["owner"]).json()) == 1
    # buyer sees their own order
    assert len(client.get("/orders", headers=buyer["owner"]).json()) == 1
    # another supplier or buyer sees nothing
    assert client.get("/orders", headers=other_supplier["owner"]).json() == []
    assert client.get("/orders", headers=other_buyer["owner"]).json() == []
    # and cannot fetch it by id
    assert client.get(f"/orders/{order['id']}", headers=other_buyer["owner"]).status_code == 404


def test_fractional_qty_half_up_rounding(client, admin_headers, supplier_factory, wholesaler_factory):
    """0.5 × NPR 1.25 = 62.5 paisa → 63 paisa (half-up; NPR has no half-paisa)."""
    sup, buyer, _ = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    csv_text = (
        "sku,name,category,unit,units_per_base,tier,price_npr\n"
        "ODD,Odd-priced item,steel,piece,1,gold,1.25\n"
    )
    r = client.post(
        "/catalog/import?mode=commit",
        content=csv_text.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-odd"},
    )
    assert r.status_code == 200, r.text
    catalog = client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=buyer["owner"]).json()
    odd = next(row for row in catalog if row["sku"] == "ODD")
    r = client.post(
        "/orders",
        json={"supplier_tenant_id": sup["id"],
              "lines": [{"product_id": odd["product_id"], "unit": "piece", "qty": "0.5"}]},
        headers={**buyer["owner"], "Idempotency-Key": "k-odd-order"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["total_paisa"] == 63


def test_qty_rejects_separator_smuggles(client, admin_headers, supplier_factory, wholesaler_factory):
    # "1-2"/"1 2" must 422, never silently parsed as qty 12
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    pid = by_sku["ROD-TMT"]["product_id"]
    for bad_qty in ("1-2", "1 2"):
        r = client.post(
            "/orders",
            json={"supplier_tenant_id": sup["id"],
                  "lines": [{"product_id": pid, "unit": "bundle", "qty": bad_qty}]},
            headers={**buyer["owner"], "Idempotency-Key": f"k-{bad_qty}"},
        )
        assert r.status_code == 422, r.text


def test_orders_limit_param(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    for i in range(3):
        r = client.post(
            "/orders", json=_order_payload(sup, by_sku),
            headers={**buyer["owner"], "Idempotency-Key": f"k-lim{i}"},
        )
        assert r.status_code == 201, r.text
    assert len(client.get("/orders?limit=2", headers=buyer["owner"]).json()) == 2
    assert client.get("/orders?limit=0", headers=buyer["owner"]).status_code == 422
    assert client.get("/orders?limit=501", headers=buyer["owner"]).status_code == 422


def test_list_orders_constant_query_count(
    client, admin_headers, supplier_factory, wholesaler_factory, select_counter
):
    # 3 orders must cost the same number of SELECTs as 1 (no N+1)
    sup, buyer, by_sku = _setup(client, admin_headers, supplier_factory, wholesaler_factory)
    for i in range(3):
        assert client.post(
            "/orders", json=_order_payload(sup, by_sku),
            headers={**buyer["owner"], "Idempotency-Key": f"k-cq{i}"},
        ).status_code == 201
    select_counter["n"] = 0
    r = client.get("/orders", headers=buyer["owner"])
    assert r.status_code == 200
    assert len(r.json()) == 3
    # auth(3) + orders + lines
    assert select_counter["n"] <= 5
