"""Tally/BUSY CSV catalog import — dry-run + commit, upsert, exact paisa,
Devanagari ingress normalization, idempotency."""

CSV = """sku,name,category,unit,units_per_base,tier,price_npr
ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000
ROD-TMT,,,piece,12,gold,3480
WIRE-CU,Copper wire 2.5mm,wires,coil,95,gold,12500.50
WIRE-CU,,,kg,1,gold,132
"""


def _import(client, owner_headers, csv_text, mode="commit", key="k-imp-1"):
    return client.post(
        f"/catalog/import?mode={mode}",
        content=csv_text.encode(),
        headers={**owner_headers, "Content-Type": "text/csv", "Idempotency-Key": key},
    )


def _products(client, owner_headers):
    return client.get("/catalog/products", headers=owner_headers).json()


def test_dry_run_reports_and_writes_nothing(client, supplier_factory):
    sup = supplier_factory(1)
    r = _import(client, sup["owner"], CSV, mode="dry_run")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows_ok"] == 4 and body["errors"] == []
    assert _products(client, sup["owner"]) == []


def test_commit_creates_catalog_with_exact_paisa(client, supplier_factory):
    sup = supplier_factory(1)
    r = _import(client, sup["owner"], CSV)
    assert r.status_code == 200, r.text
    products = {p["sku"]: p for p in _products(client, sup["owner"])}
    assert len(products) == 2

    rod = products["ROD-TMT"]
    assert rod["name"] == "Jaggo TMT 12mm"
    assert rod["category"] == "steel"
    units = {u["unit"]: u["per_base"] for u in rod["units"]}
    assert units == {"bundle": "500", "piece": "12"}
    prices = {(p["tier"], p["unit"]): p["price_paisa"] for p in rod["prices"]}
    assert prices[("gold", "bundle")] == 14_500_000  # NPR 145,000 → paisa, BIGINT
    assert prices[("gold", "piece")] == 348_000

    wire = products["WIRE-CU"]
    assert {(p["tier"], p["unit"]): p["price_paisa"] for p in wire["prices"]}[("gold", "kg")] == 13_200
    assert {(p["tier"], p["unit"]): p["price_paisa"] for p in wire["prices"]}[("gold", "coil")] == 1_250_050


def test_commit_requires_idempotency_key(client, supplier_factory):
    sup = supplier_factory(1)
    r = client.post(
        "/catalog/import?mode=commit",
        content=CSV.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv"},
    )
    assert r.status_code == 422


def test_commit_replay_is_409(client, supplier_factory):
    sup = supplier_factory(1)
    assert _import(client, sup["owner"], CSV, key="k-same").status_code == 200
    r = _import(client, sup["owner"], CSV, key="k-same")
    assert r.status_code == 409
    assert len(_products(client, sup["owner"])) == 2  # nothing duplicated


def test_invalid_rows_all_or_nothing(client, supplier_factory):
    sup = supplier_factory(1)
    bad = CSV + "BOLT-M8,Hex bolt,fasteners,piece,1,platinum,90\n"  # unknown tier
    r = _import(client, sup["owner"], bad)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["errors"], "expected row errors"
    assert any("platinum" in e for err in detail["errors"] for e in err["errors"])
    assert _products(client, sup["owner"]) == []  # all-or-nothing


def test_dry_run_reports_errors_without_422(client, supplier_factory):
    sup = supplier_factory(1)
    bad = CSV + "BOLT-M8,Hex bolt,fasteners,piece,1,platinum,90\n"
    r = _import(client, sup["owner"], bad, mode="dry_run")
    assert r.status_code == 200
    assert r.json()["errors"]


def test_bad_price_format_rejected(client, supplier_factory):
    sup = supplier_factory(1)
    bad = CSV + "BOLT-M8,Hex bolt,fasteners,piece,1,gold,12.5.3\n"
    r = _import(client, sup["owner"], bad)
    assert r.status_code == 422
    assert any("price" in e for err in r.json()["detail"]["errors"] for e in err["errors"])


def test_duplicate_price_row_rejected(client, supplier_factory):
    sup = supplier_factory(1)
    dup = CSV + "ROD-TMT,,,bundle,500,gold,999\n"  # (sku,tier,unit) repeated
    r = _import(client, sup["owner"], dup)
    assert r.status_code == 422
    assert any("repeated" in e for err in r.json()["detail"]["errors"] for e in err["errors"])


def test_reimport_upserts_prices(client, supplier_factory):
    sup = supplier_factory(1)
    assert _import(client, sup["owner"], CSV, key="k-1").status_code == 200
    refreshed = CSV.replace("gold,145000", "gold,150000")
    r = _import(client, sup["owner"], refreshed, key="k-2")
    assert r.status_code == 200, r.text
    products = {p["sku"]: p for p in _products(client, sup["owner"])}
    prices = {(p["tier"], p["unit"]): p["price_paisa"] for p in products["ROD-TMT"]["prices"]}
    assert prices[("gold", "bundle")] == 15_000_000
    assert len(_products(client, sup["owner"])) == 2  # upsert, not duplicate


def test_devanagari_price_accepted(client, supplier_factory):
    sup = supplier_factory(1)
    dev = (
        "sku,name,category,unit,units_per_base,tier,price_npr\n"
        "ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,१२५०.५०\n"
    )
    r = _import(client, sup["owner"], dev)
    assert r.status_code == 200, r.text
    p = _products(client, sup["owner"])[0]
    assert p["prices"][0]["price_paisa"] == 125_050


def test_bom_and_crlf_tolerated(client, supplier_factory):
    sup = supplier_factory(1)
    r = _import(client, sup["owner"], "﻿" + CSV.replace("\n", "\r\n"))
    assert r.status_code == 200, r.text


def test_wholesaler_cannot_import(client, supplier_factory, wholesaler_factory):
    supplier_factory(1)
    w = wholesaler_factory(1)
    r = _import(client, w["owner"], CSV)
    assert r.status_code == 403


def test_inactive_supplier_cannot_import(client, admin_headers, login):
    # supplier exists but has no KYC/contract → ECA 2081 seller gate blocks
    r = client.post(
        "/platform/tenants",
        json={
            "kind": "supplier",
            "name": "Cold Supplier",
            "saas_tier": "starter",
            "owner_phone": "9841000099",
        },
        headers={**admin_headers, "Idempotency-Key": "k-cold"},
    )
    assert r.status_code == 201
    owner = {"Authorization": f"Bearer {login('9841000099')}"}
    resp = _import(client, owner, CSV)
    assert resp.status_code == 403
    assert "seller_not_active" in str(resp.json())


def test_units_per_base_and_price_reject_separator_smuggles(client, supplier_factory):
    # "1-2"/"1 2" must be row errors, never silently collapsed to "12"
    sup = supplier_factory(1)
    bad_units = CSV + "EXTRA-1,Extra item,steel,bundle,1-2,gold,100\n"
    r = _import(client, sup["owner"], bad_units, key="k-u1")
    assert r.status_code == 422, r.text
    assert any("units_per_base" in e for err in r.json()["detail"]["errors"] for e in err["errors"])

    bad_price = CSV + "EXTRA-1,Extra item,steel,bundle,1,gold,1 2\n"
    r = _import(client, sup["owner"], bad_price, key="k-u2")
    assert r.status_code == 422, r.text
    assert any("price" in e for err in r.json()["detail"]["errors"] for e in err["errors"])
    assert _products(client, sup["owner"]) == []  # all-or-nothing


def test_import_upload_is_capped(client, supplier_factory, monkeypatch):
    from app.modules.catalog_orders import routes as catalog_routes

    monkeypatch.setattr(catalog_routes, "MAX_IMPORT_BYTES", 100)
    sup = supplier_factory(1)
    r = _import(client, sup["owner"], CSV)
    assert r.status_code == 413
    assert _products(client, sup["owner"]) == []
