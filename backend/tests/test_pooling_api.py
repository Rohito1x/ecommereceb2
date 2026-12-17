"""Zone LTL Pooling Engine: consignments, freight gate, VCTS, load assembly
with zone/category/weight caps, dispatch state machine guards (Civil Code
2074 s606 insurance + VCTS + prepaid freight), POD hold, BS cutoff display."""

import re

from sqlalchemy import text

from app.core.nepali import NEPALI_MONTHS, ad_to_bs

CATALOG = """sku,name,category,unit,units_per_base,tier,price_npr
ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000
WIRE-CU,Copper wire 2.5mm,wires,coil,95,gold,12500
PIPE-CPVC,CPVC pipe 1in,pipes,piece,1,gold,320
BOLT-M8,Hex bolt M8,fasteners,piece,1,gold,90
CHEM-X,Sealant goo,unknownchem,piece,1,gold,50
"""

# seeded zones (migration 0004): SW={1}, C={2,3,4,5}, E={6,7}
ZONE_TEKU, ZONE_BANESHWOR, ZONE_KALIMATI, ZONE_GONGABU = 2, 3, 4, 5
ZONE_KALANKI, ZONE_SATDOBATO = 1, 6


def _payment(client, sup, consignment_id, method, reference, key):
    return client.post(
        f"/consignments/{consignment_id}/freight/payment",
        json={"method": method, "reference": reference},
        headers={**sup["owner"], "Idempotency-Key": key},
    )


def _vcts(client, sup, consignment_id, key):
    return client.post(
        f"/consignments/{consignment_id}/vcts-ack",
        json={"acknowledgement_number": f"VCTS-{consignment_id}"},
        headers={**sup["owner"], "Idempotency-Key": key},
    )


def _make_world(client, admin_headers, supplier_factory, wholesaler_factory):
    sup = supplier_factory(1, tiers=("gold",))
    buyer = wholesaler_factory(1)
    r = client.post(
        "/catalog/import?mode=commit",
        content=CATALOG.encode(),
        headers={**sup["owner"], "Content-Type": "text/csv", "Idempotency-Key": "k-cat"},
    )
    assert r.status_code == 200, r.text
    tiers = client.get("/tenants/me/dealer-tiers", headers=sup["owner"]).json()
    gold = next(t for t in tiers if t["name"] == "gold")
    assert client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": buyer["phone"], "tier_id": gold["id"]},
        headers={**sup["owner"], "Idempotency-Key": "k-asg"},
    ).status_code == 201
    catalog = {
        row["sku"]: row["product_id"]
        for row in client.get(f"/catalog/buyer?supplier_tenant_id={sup['id']}", headers=buyer["owner"]).json()
    }

    unit_by_sku = {"ROD-TMT": "bundle", "WIRE-CU": "coil"}

    def order(sku, qty, key):
        r = client.post(
            "/orders",
            json={"supplier_tenant_id": sup["id"],
                  "lines": [{"product_id": catalog[sku], "unit": unit_by_sku.get(sku, "piece"), "qty": qty}]},
            headers={**buyer["owner"], "Idempotency-Key": key},
        )
        assert r.status_code == 201, r.text
        o = r.json()
        assert client.post(
            f"/orders/{o['id']}/confirm", headers={**sup["owner"], "Idempotency-Key": key + "-c"}
        ).status_code == 200
        return o

    return sup, buyer, order


def _consignment(client, sup, order_id, zone_id, key, weight_kg="12.5", freight_paisa=50_000, expect=201):
    r = client.post(
        "/consignments",
        json={
            "order_id": order_id,
            "zone_id": zone_id,
            "delivery_address": "Shop 12, Kalanki",
            "declared_weight_kg": weight_kg,
            "freight_paisa": freight_paisa,
        },
        headers={**sup["owner"], "Idempotency-Key": key},
    )
    assert r.status_code == expect, r.text
    return r


def _load(client, sup, consignment_ids, key, cost_paisa=2_830_000, expect=201):
    r = client.post(
        "/loads",
        json={
            "consignment_ids": consignment_ids,
            "carrier_name": "Gopal Yatayat",
            "carrier_phone": "9851000010",
            "carrier_cost_paisa": cost_paisa,
        },
        headers={**sup["owner"], "Idempotency-Key": key},
    )
    assert r.status_code == expect, r.text
    return r


# ---------- consignments ----------

def test_consignment_from_confirmed_order(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = order("ROD-TMT", "2", "k-o1")
    r = _consignment(client, sup, o["id"], ZONE_TEKU, "k-c1")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["freight_status"] == "awaiting_payment"
    assert body["declared_weight_g"] == 12_500  # "12.5" kg exact grams
    assert body["zone_name"] == "Teku–Tripureshwor"
    assert body["buyer_tenant_id"] == buyer["id"]
    # buyer tracks their own consignment (two-sided RLS)
    mine = client.get("/consignments", headers=buyer["owner"]).json()
    assert len(mine) == 1 and mine[0]["order_id"] == o["id"]


def test_consignment_requires_confirmed_order(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, _order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    r = client.post(
        "/orders",
        json={"supplier_tenant_id": sup["id"],
              "lines": [{"product_id": 1, "unit": "bundle", "qty": "1"}]},
        headers={**buyer["owner"], "Idempotency-Key": "k-draft"},
    )
    draft = r.json()
    _consignment(client, sup, draft["id"], ZONE_TEKU, "k-c9", expect=409)


def test_consignment_one_per_order(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = order("ROD-TMT", "2", "k-o1")
    assert _consignment(client, sup, o["id"], ZONE_TEKU, "k-c1").status_code == 201
    _consignment(client, sup, o["id"], ZONE_TEKU, "k-c2", expect=409)


def test_consignment_from_other_suppliers_order_404(client, admin_headers, supplier_factory, wholesaler_factory):
    """Supplier 2 tries to consign supplier 1's order — RLS hides it (404)."""
    _sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    other_sup = supplier_factory(2, tiers=("gold",))
    o = order("ROD-TMT", "2", "k-o1")  # supplier 1's order
    r = _consignment(client, other_sup, o["id"], ZONE_TEKU, "k-cx", expect=404)
    assert r.status_code == 404


def test_freight_electronic_clears_immediately(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = order("ROD-TMT", "2", "k-o1")
    cid = _consignment(client, sup, o["id"], ZONE_TEKU, "k-c1").json()["id"]
    r = _payment(client, sup, cid, "connectips", "CIPS-778812", "k-p1")
    assert r.status_code == 200, r.text
    assert r.json()["freight_status"] == "funds_cleared"
    assert r.json()["payment_method"] == "connectips"
    topics = [
        t for (t,) in owner_conn.execute(text("SELECT topic FROM outbox_events")).fetchall()
    ]
    assert "consignment.freight.cleared" in topics


def test_freight_cheque_two_step(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    cid = _consignment(client, sup, order("ROD-TMT", "2", "k-o1")["id"], ZONE_TEKU, "k-c1").json()["id"]
    # clearing before a cheque exists → 409
    r = client.post(f"/consignments/{cid}/freight/clear",
                    headers={**sup["owner"], "Idempotency-Key": "k-cl0"})
    assert r.status_code == 409
    assert _payment(client, sup, cid, "cheque", "CHQ-0042", "k-p1").json()["freight_status"] == "cheque_received"
    r = client.post(f"/consignments/{cid}/freight/clear",
                    headers={**sup["owner"], "Idempotency-Key": "k-cl1"})
    assert r.status_code == 200 and r.json()["freight_status"] == "funds_cleared"
    r = client.post(f"/consignments/{cid}/freight/clear",
                    headers={**sup["owner"], "Idempotency-Key": "k-cl2"})
    assert r.status_code == 409


def test_vcts_ack_recorded_once(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    cid = _consignment(client, sup, order("ROD-TMT", "2", "k-o1")["id"], ZONE_TEKU, "k-c1").json()["id"]
    r = _vcts(client, sup, cid, "k-v1")
    assert r.status_code == 200 and r.json()["vcts_ack_number"] == f"VCTS-{cid}"
    r = _vcts(client, sup, cid, "k-v2")
    assert r.status_code == 409  # already acknowledged


# ---------- load assembly ----------

def _three_world_consignment_ids(client, sup, order):
    ids = []
    for i, (sku, zone) in enumerate([
        ("ROD-TMT", ZONE_TEKU), ("WIRE-CU", ZONE_BANESHWOR), ("PIPE-CPVC", ZONE_KALIMATI),
    ]):
        o = order(sku, "2", f"k-o{i}")
        ids.append(_consignment(client, sup, o["id"], zone, f"k-c{i}").json()["id"])
    return ids


def test_load_assembly_happy_path(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    ids = _three_world_consignment_ids(client, sup, order)
    r = _load(client, sup, ids, "k-l1")
    assert r.status_code == 201, r.text
    body = r.json()
    # mixed steel + wires + pipes pool together — compatible categories, not SKUs
    assert body["state"] == "assembled"
    assert body["mini_truck_split"] is False  # 3 stops
    assert body["carrier_cost_paisa"] == 2_830_000
    assert body["cutoff_at"] is not None
    assert len(body["consignments"]) == 3
    # consignments now point at the load
    assert client.get("/consignments", headers=sup["owner"]).json()[0]["load_id"] == body["id"]
    topics = [
        t for (t,) in owner_conn.execute(text("SELECT topic FROM outbox_events")).fetchall()
    ]
    assert "load.assembled" in topics


def test_load_replay_409(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    ids = _three_world_consignment_ids(client, sup, order)
    assert _load(client, sup, ids, "k-same").status_code == 201
    _load(client, sup, ids, "k-same", expect=409)


def test_load_max_three_zones(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    ids = []
    for i, zone in enumerate([ZONE_TEKU, ZONE_BANESHWOR, ZONE_KALIMATI, ZONE_GONGABU]):
        o = order("ROD-TMT", "2", f"k-o{i}")
        ids.append(_consignment(client, sup, o["id"], zone, f"k-c{i}").json()["id"])
    r = _load(client, sup, ids, "k-l1", expect=422)
    assert "3" in str(r.json()["detail"])


def test_load_zones_must_be_adjacent(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o1 = order("ROD-TMT", "2", "k-o1")
    o2 = order("WIRE-CU", "2", "k-o2")
    ids = [
        _consignment(client, sup, o1["id"], ZONE_KALANKI, "k-c1").json()["id"],  # SW
        _consignment(client, sup, o2["id"], ZONE_TEKU, "k-c2").json()["id"],     # C
    ]
    r = _load(client, sup, ids, "k-l1", expect=422)
    assert "adjacent" in str(r.json()["detail"])


def test_load_unknown_category_refused(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o_bad = order("CHEM-X", "2", "k-obad")  # category 'unknownchem' is unmapped
    o_good = order("ROD-TMT", "2", "k-ogood")
    ids = [
        _consignment(client, sup, o_bad["id"], ZONE_TEKU, "k-c1").json()["id"],
        _consignment(client, sup, o_good["id"], ZONE_TEKU, "k-c2").json()["id"],
    ]
    r = _load(client, sup, ids, "k-l1", expect=422)
    assert "unknownchem" in str(r.json()["detail"])


def test_load_weight_over_capacity(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o1 = order("ROD-TMT", "2", "k-o1")
    o2 = order("WIRE-CU", "2", "k-o2")
    ids = [
        _consignment(client, sup, o1["id"], ZONE_TEKU, "k-c1", weight_kg="6000").json()["id"],
        _consignment(client, sup, o2["id"], ZONE_BANESHWOR, "k-c2", weight_kg="5000").json()["id"],
    ]
    r = _load(client, sup, ids, "k-l1", expect=422)
    assert "capacity" in str(r.json()["detail"])


def test_load_mini_truck_split_flag(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    ids = []
    for i in range(4):  # 4 stops in 2 zones, ≤3 zones — over 3 stops
        o = order("ROD-TMT", "2", f"k-o{i}")
        zone = ZONE_TEKU if i % 2 == 0 else ZONE_BANESHWOR
        ids.append(_consignment(client, sup, o["id"], zone, f"k-c{i}").json()["id"])
    r = _load(client, sup, ids, "k-l1")
    assert r.status_code == 201, r.text
    assert r.json()["mini_truck_split"] is True


def test_load_missing_consignment_404(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, _order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    _load(client, sup, [999], "k-l1", expect=404)


# ---------- dispatch state machine ----------

def _ready_load(client, sup, order, tag="a", n=2):
    """Build a load with n consignments, freight cleared + VCTS acked.
    Unique `tag` keeps idempotency keys distinct across repeated calls."""
    ids = []
    for i in range(n):
        o = order("ROD-TMT", "2", f"k-{tag}-o{i}")
        cid = _consignment(client, sup, o["id"], ZONE_TEKU, f"k-{tag}-c{i}").json()["id"]
        _payment(client, sup, cid, "fonepay", f"FP-{tag}{i}", f"k-{tag}-p{i}")
        _vcts(client, sup, cid, f"k-{tag}-v{i}")
        ids.append(cid)
    r = _load(client, sup, ids, f"k-{tag}-l1")
    assert r.status_code == 201, r.text
    load = r.json()
    assert client.post(
        f"/loads/{load['id']}/insurance",
        json={"certificate_number": f"INS-{tag}", "declared_value_paisa": 5_000_000},
        headers={**sup["owner"], "Idempotency-Key": f"k-{tag}-i1"},
    ).status_code == 200
    return load


def test_seal_blocked_without_any_compliance(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = order("ROD-TMT", "2", "k-o1")
    cid = _consignment(client, sup, o["id"], ZONE_TEKU, "k-c1").json()["id"]
    load = _load(client, sup, [cid], "k-l1").json()
    r = client.post(f"/loads/{load['id']}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s1"})
    assert r.status_code == 403, r.text
    detail = r.json()["detail"]
    assert "insurance" in detail      # Civil Code 2074 s606
    assert "VCTS" in detail
    assert "funds_cleared" in detail  # prepaid LTL freight gate


def test_seal_guard_progressive(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = order("ROD-TMT", "2", "k-o1")
    cid = _consignment(client, sup, o["id"], ZONE_TEKU, "k-c1").json()["id"]
    load = _load(client, sup, [cid], "k-l1").json()
    lid = load["id"]

    # insurance alone: reasons narrow to VCTS + freight
    r = client.post(
        f"/loads/{lid}/insurance",
        json={"certificate_number": "INS-2074-221", "declared_value_paisa": 5_000_000},
        headers={**sup["owner"], "Idempotency-Key": "k-i1"},
    )
    assert r.status_code == 200, r.text
    r = client.post(f"/loads/{lid}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s1"})
    assert r.status_code == 403
    assert "insurance" not in r.json()["detail"]
    assert "VCTS" in r.json()["detail"]

    _vcts(client, sup, cid, "k-v1")
    r = client.post(f"/loads/{lid}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s2"})
    assert r.status_code == 403
    assert "funds_cleared" in r.json()["detail"]

    _payment(client, sup, cid, "bank_transfer", "NIC-991", "k-p1")
    r = client.post(f"/loads/{lid}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s3"})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "sealed"
    assert r.json()["insurance_number"] == "INS-2074-221"


def test_seal_partial_consignment_compliance(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    o1 = order("ROD-TMT", "2", "k-o1")
    o2 = order("WIRE-CU", "2", "k-o2")
    c1 = _consignment(client, sup, o1["id"], ZONE_TEKU, "k-c1").json()["id"]
    c2 = _consignment(client, sup, o2["id"], ZONE_BANESHWOR, "k-c2").json()["id"]
    load = _load(client, sup, [c1, c2], "k-l1").json()
    client.post(f"/loads/{load['id']}/insurance",
                json={"certificate_number": "INS-1", "declared_value_paisa": 1_000_000},
                headers={**sup["owner"], "Idempotency-Key": "k-i1"})
    for c in (c1, c2):
        _vcts(client, sup, c, f"k-v{c}")
    _payment(client, sup, c1, "fonepay", "FP-1", "k-p1")  # only c1 cleared
    r = client.post(f"/loads/{load['id']}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s1"})
    assert r.status_code == 403
    assert str(c2) in r.json()["detail"]  # the uncleared consignment is named


def test_depart_requires_sealed(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    load = _ready_load(client, sup, order)
    lid = load["id"]
    r = client.post(f"/loads/{lid}/depart", headers={**sup["owner"], "Idempotency-Key": "k-d0"})
    assert r.status_code == 409
    assert client.post(f"/loads/{lid}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s1"}).status_code == 200
    r = client.post(f"/loads/{lid}/depart", headers={**sup["owner"], "Idempotency-Key": "k-d1"})
    assert r.status_code == 200 and r.json()["state"] == "in_transit"
    topics = [
        t for (t,) in owner_conn.execute(text("SELECT topic FROM outbox_events")).fetchall()
    ]
    assert "load.in_transit" in topics


def test_pod_holds_in_pending_verification(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    load = _ready_load(client, sup, order)
    lid = load["id"]
    assert client.post(f"/loads/{lid}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s1"}).status_code == 200
    assert client.post(f"/loads/{lid}/depart", headers={**sup["owner"], "Idempotency-Key": "k-d1"}).status_code == 200
    r = client.post(
        f"/loads/{lid}/pod",
        json={"received_by": "Ramesh (9801000021)", "photo_count": 2, "notes": "gate delivery"},
        headers={**sup["owner"], "Idempotency-Key": "k-pod1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "delivered_pending_verification"
    topics = [
        t for (t,) in owner_conn.execute(text("SELECT topic FROM outbox_events")).fetchall()
    ]
    assert "load.pod_pending" in topics
    # nothing in M3 moves it to delivered — that is M4's verified Photo+OTP step


def test_pod_before_depart_409(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    load = _ready_load(client, sup, order)
    r = client.post(
        f"/loads/{load['id']}/pod",
        json={"received_by": "x", "photo_count": 1},
        headers={**sup["owner"], "Idempotency-Key": "k-pod1"},
    )
    assert r.status_code == 409


def test_cancel_rules(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    load = _ready_load(client, sup, order, tag="a")
    lid = load["id"]
    r = client.post(f"/loads/{lid}/cancel", headers={**sup["owner"], "Idempotency-Key": "k-x1"})
    assert r.status_code == 200 and r.json()["state"] == "cancelled"
    # a sealed load cannot be cancelled
    load2 = _ready_load(client, sup, order, tag="b")
    assert client.post(f"/loads/{load2['id']}/seal", headers={**sup["owner"], "Idempotency-Key": "k-s2"}).status_code == 200
    r = client.post(f"/loads/{load2['id']}/cancel", headers={**sup["owner"], "Idempotency-Key": "k-x2"})
    assert r.status_code == 409


def test_buyer_cannot_list_loads(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    _ready_load(client, sup, order)
    r = client.get("/loads", headers=buyer["owner"])
    assert r.status_code == 403


# ---------- cutoffs (BS display) ----------

def test_cutoffs_shown_in_utc_and_bs(client, admin_headers, supplier_factory, wholesaler_factory, db_session):
    _sup, buyer, _order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    r = client.get("/pooling/cutoffs", headers=buyer["owner"])
    assert r.status_code == 200, r.text
    zones = r.json()
    assert len(zones) == 7
    from datetime import datetime, timedelta
    from datetime import timezone as tz

    npt = tz(timedelta(hours=5, minutes=45))
    for z in zones:
        assert re.match(r"^\d{4}-\d{2}-\d{2} \([A-Z][a-z]+ \d{1,2}\)$", z["next_cutoff_bs"])
        month = z["next_cutoff_bs"].split(" (")[1].split(" ")[0]
        assert month in NEPALI_MONTHS
        assert z["next_cutoff_utc"].endswith("+00:00")  # stored/returned UTC
        # BS date must match the deterministic lookup for the NPT calendar date
        utc_dt = datetime.fromisoformat(z["next_cutoff_utc"])
        y, m, d = ad_to_bs(db_session, utc_dt.astimezone(npt).date())
        assert z["next_cutoff_bs"].startswith(f"{y}-{m:02d}-{d:02d}")


def test_load_carries_cutoff(client, admin_headers, supplier_factory, wholesaler_factory):
    sup, _buyer, order = _make_world(client, admin_headers, supplier_factory, wholesaler_factory)
    ids = _three_world_consignment_ids(client, sup, order)
    load = _load(client, sup, ids, "k-l1").json()
    assert load["cutoff_at"] is not None
