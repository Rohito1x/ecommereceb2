"""Compliance & Docs: immutable documents + hash chain, bilty endpoint,
VCTS manifest, POD photo + OTP verification completing delivery, checkposts."""

import hashlib
import re
from dataclasses import dataclass

from sqlalchemy import text

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64
GIF = b"GIF89a" + b"0" * 64
FAKE_PDF = b"%PDF-1.4\n%%EOF\n"
ZONE_TEKU = 2
VEHICLE = "BA 2 KHA 1234"


@dataclass
class World:
    sup: dict
    buyer: dict
    order: object
    consignment: object


def _world(client, admin_headers, supplier_factory, wholesaler_factory) -> World:
    sup = supplier_factory(1, tiers=("gold",))
    buyer = wholesaler_factory(1)
    # PANs for bilty/manifest rendering (admin KYC verify works on any tenant)
    client.post(f"/platform/tenants/{sup['id']}/kyc/verify", json={"pan": "987654321"},
                headers={**admin_headers, "Idempotency-Key": "k-pan-s"})
    client.post(f"/platform/tenants/{buyer['id']}/kyc/verify", json={"pan": "111222333"},
                headers={**admin_headers, "Idempotency-Key": "k-pan-b"})
    csv = (
        "sku,name,category,unit,units_per_base,tier,price_npr\n"
        "ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000\n"
    )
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

    def order(key):
        r = client.post(
            "/orders",
            json={"supplier_tenant_id": sup["id"],
                  "lines": [{"product_id": 1, "unit": "bundle", "qty": "2"}]},
            headers={**buyer["owner"], "Idempotency-Key": key},
        )
        assert r.status_code == 201, r.text
        o = r.json()
        assert client.post(f"/orders/{o['id']}/confirm",
                           headers={**sup["owner"], "Idempotency-Key": key + "-c"}).status_code == 200
        return o

    def consignment(order_id, key):
        r = client.post(
            "/consignments",
            json={"order_id": order_id, "zone_id": ZONE_TEKU,
                  "delivery_address": "Shop 12, Teku", "declared_weight_kg": "500",
                  "freight_paisa": 50_000},
            headers={**sup["owner"], "Idempotency-Key": key},
        )
        assert r.status_code == 201, r.text
        return r.json()

    return World(sup=sup, buyer=buyer, order=order, consignment=consignment)


def _journey(client, w, tag, n=1):
    """Confirmed order(s) → consignment(s) → assembled+sealed+departed load
    with POD submitted → delivered_pending_verification."""
    pairs = []
    for i in range(n):
        o = w.order(f"k-{tag}-o{i}")
        c = w.consignment(o["id"], f"k-{tag}-c{i}")
        pairs.append((o, c))
    ids = [c["id"] for _, c in pairs]
    r = client.post(
        "/loads",
        json={"consignment_ids": ids, "carrier_name": "Gopal Yatayat",
              "carrier_phone": "9851000010", "carrier_cost_paisa": 2_830_000,
              "vehicle_no": VEHICLE},
        headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-l"},
    )
    assert r.status_code == 201, r.text
    load = r.json()
    lid = load["id"]
    assert client.post(f"/loads/{lid}/insurance",
                       json={"certificate_number": "INS-2074-221", "declared_value_paisa": 5_000_000},
                       headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-i"}).status_code == 200
    for cid in ids:
        assert client.post(f"/consignments/{cid}/vcts-ack",
                           json={"acknowledgement_number": f"VCTS-{cid}"},
                           headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-v{cid}"}).status_code == 200
        assert client.post(f"/consignments/{cid}/freight/payment",
                           json={"method": "fonepay", "reference": f"FP-{cid}"},
                           headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-p{cid}"}).status_code == 200
    assert client.post(f"/loads/{lid}/seal", headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-s"}).status_code == 200
    assert client.post(f"/loads/{lid}/depart", headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-d"}).status_code == 200
    assert client.post(f"/loads/{lid}/pod",
                       json={"received_by": "Ramesh", "photo_count": 1},
                       headers={**w.sup["owner"], "Idempotency-Key": f"k-{tag}-pod"}).status_code == 200
    return lid, pairs


# ---------- bilty + documents chain ----------

def test_bilty_stored_with_genesis_chain(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = w.order("k-o")
    c = w.consignment(o["id"], "k-c")
    client.post("/loads", json={"consignment_ids": [c["id"]], "carrier_name": "G",
                                "carrier_phone": "9851000010", "carrier_cost_paisa": 1,
                                "vehicle_no": VEHICLE},
                headers={**w.sup["owner"], "Idempotency-Key": "k-l"})
    r = client.post(f"/consignments/{c['id']}/bilty",
                    headers={**w.sup["owner"], "Idempotency-Key": "k-b1"})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["doc_type"] == "bilty"
    assert doc["mime_type"] == "application/pdf"
    assert doc["bilty_no"] == f"HIM-{w.sup['id']:03d}-{c['id']:06d}"
    assert re.match(r"^[0-9a-f]{64}$", doc["sha256"])

    # content stream is a real PDF
    r = client.get(f"/documents/{doc['id']}/content", headers=w.sup["owner"])
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF")
    assert r.headers["content-type"].startswith("application/pdf")

    # chain: first document in the consignment scope is a genesis link
    row = owner_conn.execute(
        text("SELECT seq, prev_hash, doc_hash, sha256 FROM documents WHERE id = :i"),
        {"i": doc["id"]},
    ).fetchone()
    assert row[0] == 1
    assert row[1] == "0" * 64
    assert row[2] == hashlib.sha256(f"{'0' * 64}:{row[3]}:bilty".encode()).hexdigest()


def test_bilty_regenerate_is_409(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = w.order("k-o")
    c = w.consignment(o["id"], "k-c")
    client.post("/loads", json={"consignment_ids": [c["id"]], "carrier_name": "G",
                                "carrier_phone": "9851000010", "carrier_cost_paisa": 1,
                                "vehicle_no": VEHICLE},
                headers={**w.sup["owner"], "Idempotency-Key": "k-l"})
    assert client.post(f"/consignments/{c['id']}/bilty",
                      headers={**w.sup["owner"], "Idempotency-Key": "k-b1"}).status_code == 200
    r = client.post(f"/consignments/{c['id']}/bilty",
                    headers={**w.sup["owner"], "Idempotency-Key": "k-b2"})
    assert r.status_code == 409


def test_chain_links_bilty_to_pod_photo(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=1)
    cid = pairs[0][1]["id"]
    assert client.post(f"/consignments/{cid}/bilty",
                       headers={**w.sup["owner"], "Idempotency-Key": "k-b"}).status_code == 200
    r = client.post(f"/loads/{lid}/pod-photos", content=PNG,
                    headers={**w.sup["owner"], "Content-Type": "image/png",
                             "X-Consignment-Id": str(cid), "Idempotency-Key": "k-ph"})
    assert r.status_code == 200, r.text
    r.json()

    rows = owner_conn.execute(
        text("SELECT seq, prev_hash, doc_hash FROM documents "
             "WHERE consignment_id = :c ORDER BY seq"), {"c": cid},
    ).fetchall()
    assert len(rows) == 2
    assert rows[0][0] == 1 and rows[1][0] == 2
    assert rows[1][1] == rows[0][2]  # photo's prev_hash = bilty's doc_hash


def test_buyer_reads_own_bilty_not_others(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    o = w.order("k-o")
    c = w.consignment(o["id"], "k-c")
    client.post("/loads", json={"consignment_ids": [c["id"]], "carrier_name": "G",
                                "carrier_phone": "9851000010", "carrier_cost_paisa": 1,
                                "vehicle_no": VEHICLE},
                headers={**w.sup["owner"], "Idempotency-Key": "k-l"})
    doc = client.post(f"/consignments/{c['id']}/bilty",
                      headers={**w.sup["owner"], "Idempotency-Key": "k-b"}).json()

    assert len(client.get("/documents", headers=w.buyer["owner"]).json()) == 1
    r = client.get(f"/documents/{doc['id']}/content", headers=w.buyer["owner"])
    assert r.status_code == 200 and r.content.startswith(b"%PDF")

    other = wholesaler_factory(2)
    assert client.get("/documents", headers=other["owner"]).json() == []
    assert client.get(f"/documents/{doc['id']}", headers=other["owner"]).status_code == 404
    # and a buyer cannot mint bilties
    r = client.post(f"/consignments/{c['id']}/bilty",
                    headers={**w.buyer["owner"], "Idempotency-Key": "k-bx"})
    assert r.status_code == 403


# ---------- contract upload ----------

def test_contract_document_upload(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    r = client.post("/tenants/me/contract/document", content=FAKE_PDF,
                    headers={**w.sup["owner"], "Content-Type": "application/pdf",
                             "Idempotency-Key": "k-ctr1"})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["doc_type"] == "seller_contract"
    assert doc["consignment_id"] is None
    # buyer never sees the supplier's contract (buyer_tenant_id NULL)
    assert client.get("/documents", headers=w.buyer["owner"]).json() == []
    # duplicates refused
    r = client.post("/tenants/me/contract/document", content=FAKE_PDF,
                    headers={**w.sup["owner"], "Content-Type": "application/pdf",
                             "Idempotency-Key": "k-ctr2"})
    assert r.status_code == 409
    # magic bytes must match the declared type
    r = client.post("/tenants/me/contract/document", content=PNG,
                    headers={**w.sup["owner"], "Content-Type": "application/pdf",
                             "Idempotency-Key": "k-ctr3"})
    assert r.status_code == 422


def test_upload_size_cap(client, admin_headers, supplier_factory, wholesaler_factory, monkeypatch):
    from app.core.config import settings

    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    monkeypatch.setattr(settings, "max_upload_bytes", 1024)
    r = client.post("/tenants/me/contract/document", content=b"%PDF" + b"x" * 4096,
                    headers={**w.sup["owner"], "Content-Type": "application/pdf",
                             "Idempotency-Key": "k-big"})
    assert r.status_code == 413


# ---------- POD photos + delivery OTP ----------

def _photo(client, sup, lid, cid, data=PNG, mime="image/png", key="k-ph"):
    return client.post(f"/loads/{lid}/pod-photos", content=data,
                       headers={**sup["owner"], "Content-Type": mime,
                                "X-Consignment-Id": str(cid), "Idempotency-Key": key})


def test_pod_photo_validation(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=1)
    cid = pairs[0][1]["id"]

    assert _photo(client, w.sup, lid, cid).status_code == 200  # pending state accepts photos
    # declared MIME must match the magic bytes
    assert _photo(client, w.sup, lid, cid, PNG, "image/jpeg", key="k-ph2").status_code == 422
    # unsupported formats rejected
    assert _photo(client, w.sup, lid, cid, GIF, "image/gif", key="k-ph3").status_code == 422
    # unknown consignment header
    r = client.post(f"/loads/{lid}/pod-photos", content=PNG,
                    headers={**w.sup["owner"], "Content-Type": "image/png",
                             "X-Consignment-Id": "999", "Idempotency-Key": "k-ph4"})
    assert r.status_code == 404
    # photos are submitted only after the POD, not while the truck is moving
    o = w.order("k-o2")
    c2 = w.consignment(o["id"], "k-c2")
    r = client.post("/loads", json={"consignment_ids": [c2["id"]], "carrier_name": "G",
                                    "carrier_phone": "9851000010", "carrier_cost_paisa": 1,
                                    "vehicle_no": VEHICLE},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-l2"})
    assert r.status_code == 201
    lid2 = r.json()["id"]
    client.post(f"/loads/{lid2}/insurance",
                json={"certificate_number": "INS-2", "declared_value_paisa": 1_000_000},
                headers={**w.sup["owner"], "Idempotency-Key": "k-i2"})
    client.post(f"/consignments/{c2['id']}/vcts-ack",
                json={"acknowledgement_number": f"VCTS-{c2['id']}"},
                headers={**w.sup["owner"], "Idempotency-Key": f"k-v{c2['id']}"})
    client.post(f"/consignments/{c2['id']}/freight/payment",
                json={"method": "fonepay", "reference": "FP-2"},
                headers={**w.sup["owner"], "Idempotency-Key": "k-p2"})
    client.post(f"/loads/{lid2}/seal", headers={**w.sup["owner"], "Idempotency-Key": "k-s2"})
    client.post(f"/loads/{lid2}/depart", headers={**w.sup["owner"], "Idempotency-Key": "k-d2"})
    # still in_transit (no POD submitted) → photos refused
    r = client.post(f"/loads/{lid2}/pod-photos", content=PNG,
                    headers={**w.sup["owner"], "Content-Type": "image/png",
                             "X-Consignment-Id": str(c2["id"]), "Idempotency-Key": "k-ph5"})
    assert r.status_code == 409


def test_delivery_verification_completes_load(client, admin_headers, supplier_factory, wholesaler_factory, owner_conn, fixed_otp):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=2)
    c1, c2 = pairs[0][1]["id"], pairs[1][1]["id"]

    # photos for both consignments
    assert _photo(client, w.sup, lid, c1, key="k-ph1").status_code == 200
    assert _photo(client, w.sup, lid, c2, key="k-ph2").status_code == 200
    # OTP issued to the buyer owner's phone for each consignment
    assert client.post(f"/consignments/{c1}/pod/request-otp",
                       headers={**w.sup["owner"], "Idempotency-Key": "k-otp1"}).status_code == 200
    assert client.post(f"/consignments/{c2}/pod/request-otp",
                       headers={**w.sup["owner"], "Idempotency-Key": "k-otp2"}).status_code == 200

    # verify cons1: load must stay pending until BOTH are verified
    r = client.post(f"/consignments/{c1}/pod/verify", json={"code": "123456"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-v1"})
    assert r.status_code == 200, r.text
    assert r.json()["load_state"] == "delivered_pending_verification"

    r = client.post(f"/consignments/{c2}/pod/verify", json={"code": "123456"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-v2"})
    assert r.status_code == 200, r.text
    assert r.json()["load_state"] == "delivered"

    # already-verified consignment refuses a second verify
    r = client.post(f"/consignments/{c1}/pod/verify", json={"code": "123456"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-v3"})
    assert r.status_code == 409

    events = [
        (t, p) for t, p in owner_conn.execute(
            text("SELECT topic, payload FROM outbox_events WHERE topic = 'pod.verified'")
        ).fetchall()
    ]
    assert events and events[0][1]["load_id"] == lid
    assert isinstance(events[0][1]["consignment_ids"], list)


def test_pod_otp_console_log_uses_the_same_double_guard(
    client, admin_headers, supplier_factory, wholesaler_factory, fixed_otp, monkeypatch, caplog
):
    """POD delivery OTP issuance goes through the same dev-only logger."""
    import logging

    from app.core.config import settings

    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    _, pairs = _journey(client, w, "otplog")
    cid = pairs[0][1]["id"]
    caplog.set_level(logging.WARNING, logger="app.modules.identity.auth")

    monkeypatch.setattr(settings, "dev_log_otp", False)
    r = client.post(f"/consignments/{cid}/pod/request-otp",
                    headers={**w.sup["owner"], "Idempotency-Key": "k-otplog-1"})
    assert r.status_code == 200, r.text
    assert "DEV ONLY" not in caplog.text

    monkeypatch.setattr(settings, "dev_log_otp", True)
    caplog.clear()
    r = client.post(f"/consignments/{cid}/pod/request-otp",
                    headers={**w.sup["owner"], "Idempotency-Key": "k-otplog-2"})
    assert r.status_code == 200, r.text
    assert "123456" not in r.text
    assert "pod_delivery" in caplog.text and "123456" in caplog.text


def test_delivery_otp_attempt_limit_and_atomicity(client, admin_headers, supplier_factory, wholesaler_factory, fixed_otp):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=1)
    cid = pairs[0][1]["id"]
    assert _photo(client, w.sup, lid, cid).status_code == 200
    assert client.post(f"/consignments/{cid}/pod/request-otp",
                       headers={**w.sup["owner"], "Idempotency-Key": "k-otp"}).status_code == 200
    for i in range(5):  # burn the attempts like M1
        assert client.post(f"/consignments/{cid}/pod/verify", json={"code": "000000"},
                           headers={**w.sup["owner"], "Idempotency-Key": f"k-w{i}"}).status_code == 401
    # the correct code is now dead
    r = client.post(f"/consignments/{cid}/pod/verify", json={"code": "123456"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-v"})
    assert r.status_code == 401


def test_verify_requires_photo_and_correct_state(client, admin_headers, supplier_factory, wholesaler_factory, fixed_otp):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    _lid, pairs = _journey(client, w, "a", n=1)
    cid = pairs[0][1]["id"]
    assert client.post(f"/consignments/{cid}/pod/request-otp",
                       headers={**w.sup["owner"], "Idempotency-Key": "k-otp"}).status_code == 200
    r = client.post(f"/consignments/{cid}/pod/verify", json={"code": "123456"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-v"})
    assert r.status_code == 403  # no stored POD photo
    assert "photo" in r.json()["detail"]


def test_request_otp_rate_limit(client, admin_headers, supplier_factory, wholesaler_factory):
    from app.core.config import settings

    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    _lid, pairs = _journey(client, w, "a", n=1)
    cid = pairs[0][1]["id"]
    for i in range(settings.pod_otp_hourly_limit):
        assert client.post(f"/consignments/{cid}/pod/request-otp",
                           headers={**w.sup["owner"], "Idempotency-Key": f"k-otp{i}"}).status_code == 200
    r = client.post(f"/consignments/{cid}/pod/request-otp",
                    headers={**w.sup["owner"], "Idempotency-Key": "k-otpX"})
    assert r.status_code == 429


# ---------- VCTS manifest ----------

def test_vcts_manifest_json_and_csv(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=2)
    cid = pairs[0][1]["id"]
    client.post(f"/consignments/{cid}/bilty", headers={**w.sup["owner"], "Idempotency-Key": "k-b"})

    r = client.get(f"/loads/{lid}/vcts-manifest?format=json", headers=w.sup["owner"])
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["vehicle"]["vehicle_no"] == VEHICLE
    assert m["consignor_pan"] == "987654321"
    assert m["insurance"]["certificate_number"] == "INS-2074-221"
    assert len(m["consignments"]) == 2
    row = m["consignments"][0]
    assert row["consignee_name"] == "Wholesaler 1"
    assert row["consignee_pan"] == "111222333"
    assert row["freight_paisa"] == 50_000
    assert isinstance(row["goods_value_paisa"], int)
    assert row["vcts_ack_number"] == f"VCTS-{row['consignment_id']}"
    assert row["goods"][0]["sku"] == "ROD-TMT"

    r = client.get(f"/loads/{lid}/vcts-manifest?format=csv", headers=w.sup["owner"])
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "987654321" in r.text and VEHICLE in r.text
    assert "attachment" in r.headers.get("content-disposition", "")


# ---------- checkposts ----------

def test_checkpost_pings_with_bs_display(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, _pairs = _journey(client, w, "a", n=1)
    r = client.post(f"/loads/{lid}/checkpost", json={"name": "Mugling", "note": "tea break"},
                    headers={**w.sup["owner"], "Idempotency-Key": "k-cp1"})
    assert r.status_code == 200, r.text
    cp = r.json()
    assert cp["name"] == "Mugling"
    assert cp["pinged_at"].endswith("+00:00")
    assert re.match(r"^\d{4}-\d{2}-\d{2} \([A-Z][a-z]+ \d{1,2}\)$", cp["pinged_at_bs"])

    client.post(f"/loads/{lid}/checkpost", json={"name": "Thankot"},
                headers={**w.sup["owner"], "Idempotency-Key": "k-cp2"})
    client.post(f"/loads/{lid}/checkpost", json={"name": "Kalanki"},
                headers={**w.sup["owner"], "Idempotency-Key": "k-cp3"})
    r = client.get(f"/loads/{lid}/checkposts?limit=2", headers=w.sup["owner"])
    assert r.status_code == 200
    assert len(r.json()) == 2
    names = [c["name"] for c in client.get(f"/loads/{lid}/checkposts", headers=w.sup["owner"]).json()]
    assert names == ["Kalanki", "Thankot", "Mugling"]  # newest first


def test_documents_pagination(client, admin_headers, supplier_factory, wholesaler_factory):
    w = _world(client, admin_headers, supplier_factory, wholesaler_factory)
    lid, pairs = _journey(client, w, "a", n=3)
    for i, (_o, c) in enumerate(pairs):
        assert _photo(client, w.sup, lid, c["id"], key=f"k-ph{i}").status_code == 200
    docs = client.get("/documents?limit=2", headers=w.sup["owner"]).json()
    assert len(docs) == 2
    assert len(client.get("/documents", headers=w.sup["owner"]).json()) == 3
