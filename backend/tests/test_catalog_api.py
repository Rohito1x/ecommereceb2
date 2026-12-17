"""Dealer-tier rate gating: buyers see only their own tier's prices."""

CATALOG = """sku,name,category,unit,units_per_base,tier,price_npr
ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000
ROD-TMT,,,bundle,500,silver,90000
WIRE-CU,Copper wire 2.5mm,wires,coil,95,gold,12500
"""


def _assign(client, sup, dealer_phone, tier_name, key):
    tiers = client.get("/tenants/me/dealer-tiers", headers=sup["owner"]).json()
    tier = next(t for t in tiers if t["name"] == tier_name)
    return client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": dealer_phone, "tier_id": tier["id"]},
        headers={**sup["owner"], "Idempotency-Key": key},
    )


def _import(client, sup, csv_text=CATALOG, key="k-cat"):
    return client.post(
        "/catalog/import?mode=commit",
        content=csv_text.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": key},
    )


def test_supplier_lists_own_products_all_tiers(client, supplier_factory):
    sup = supplier_factory(1, tiers=("gold", "silver"))
    assert _import(client, sup).status_code == 200
    products = {p["sku"]: p for p in client.get("/catalog/products", headers=sup["owner"]).json()}
    rod_prices = sorted(p["price_paisa"] for p in products["ROD-TMT"]["prices"])
    assert rod_prices == [9_000_000, 14_500_000]  # silver + gold both visible to owner


def test_buyer_sees_only_own_tier_prices(client, supplier_factory, wholesaler_factory):
    sup = supplier_factory(1, tiers=("gold", "silver"))
    buyer = wholesaler_factory(1)
    assert _import(client, sup).status_code == 200
    assert _assign(client, sup, buyer["phone"], "gold", "k-asg").status_code == 201

    r = client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=buyer["owner"])
    assert r.status_code == 200, r.text
    rows = r.json()
    by_key = {(row["sku"], row["unit"]): row["price_paisa"] for row in rows}
    assert by_key[("ROD-TMT", "bundle")] == 14_500_000  # gold price
    assert ("WIRE-CU", "coil") in by_key
    # the silver price (9,000,000) must never leak to a gold buyer
    assert 9_000_000 not in by_key.values()
    assert all(row["price_paisa"] != 9_000_000 for row in rows)


def test_buyer_without_assignment_is_403(client, supplier_factory, wholesaler_factory):
    sup = supplier_factory(1, tiers=("gold", "silver"))
    buyer = wholesaler_factory(2)
    assert _import(client, sup).status_code == 200
    r = client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=buyer["owner"])
    assert r.status_code == 403
    assert "dealer_not_assigned" in r.json()["detail"]


def test_supplier_owner_cannot_buy_from_own_catalog_view(client, supplier_factory):
    """The buyer view is tier-assignment-gated for everyone — even supplier
    owners see nothing without an assignment (no backdoor pricing)."""
    sup = supplier_factory(1, tiers=("gold", "silver"))
    assert _import(client, sup).status_code == 200
    r = client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=sup["owner"])
    assert r.status_code == 403


def _five_product_csv():
    return (
        "sku,name,category,unit,units_per_base,tier,price_npr\n"
        + "\n".join(f"SKU-{i},Item {i},steel,piece,1,gold,{100 + i}" for i in range(5))
        + "\n"
    )


def test_products_limit_param(client, supplier_factory):
    sup = supplier_factory(1)
    assert _import(client, sup, _five_product_csv(), key="k-lim").status_code == 200
    assert len(client.get("/catalog/products?limit=3", headers=sup["owner"]).json()) == 3
    assert client.get("/catalog/products?limit=0", headers=sup["owner"]).status_code == 422


def test_list_products_constant_query_count(client, supplier_factory, select_counter):
    # 5 products must cost the same number of SELECTs as 1 (no N+1)
    sup = supplier_factory(1, tiers=("gold", "silver"))
    assert _import(client, sup, _five_product_csv(), key="k-cq").status_code == 200
    select_counter["n"] = 0
    r = client.get("/catalog/products", headers=sup["owner"])
    assert r.status_code == 200
    assert len(r.json()) == 5
    # auth(3) + tenant + tiers + products + units + prices
    assert select_counter["n"] <= 8
