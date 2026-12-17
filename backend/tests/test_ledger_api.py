"""Udharo double-entry ledger: zero-sum journals, invoice links, receipts with
partial allocation, aging buckets, reversals, buyer view, Tally/BUSY export,
and the M3 freight/depart hooks into the agency (2300) / principal (5000)
accounts."""

import re
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _invoice(client, sup, order_id, external_no, key, invoice_date=None):
    body = {"order_id": order_id, "external_invoice_no": external_no}
    if invoice_date:
        body["invoice_date"] = invoice_date
    return client.post("/ledger/udharo-invoice", json=body,
                      headers={**sup["owner"], "Idempotency-Key": key})


def test_invoice_link_creates_zero_sum_journal(client, ledger_world):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    r = _invoice(client, w["sup"], o["id"], "TLY-INV-001", "k-inv")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["entry_type"] == "udharo_sale"
    amounts = [l["amount"] for l in body["lines"]]
    assert sum(amounts) == 0  # zero-sum, always
    accounts = {l["account_code"]: l["amount"] for l in body["lines"]}
    assert accounts[1200] == 29_000_000  # dr Udharo receivable (2 x NPR 145,000)
    assert accounts[4000] == -29_000_000  # cr goods trade reference
    assert body["external_invoice_no"] == "TLY-INV-001"

    # buyer sees exactly their own lines and balance
    mine = client.get("/ledger/my", headers=w["buyer"]["owner"]).json()
    assert mine["balance_paisa"] == 29_000_000
    assert len(mine["lines"]) == 1
    assert mine["lines"][0]["external_invoice_no"] == "TLY-INV-001"


def test_receipt_partial_allocation(client, ledger_world):
    w = ledger_world
    o1 = w["confirmed_order"]("k-o1")
    o2 = w["confirmed_order"]("k-o2")
    _invoice(client, w["sup"], o1["id"], "TLY-1", "k-i1")
    _invoice(client, w["sup"], o2["id"], "TLY-2", "k-i2")

    r = client.post(
        "/ledger/receipts",
        json={"buyer_tenant_id": w["buyer"]["id"], "amount_paisa": 10_000_000,
              "method": "bank_transfer", "reference": "NIC-DEP-77",
              "allocations": [{"order_id": o1["id"], "amount_paisa": 6_000_000},
                              {"order_id": o2["id"], "amount_paisa": 4_000_000}]},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-r1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["entry_type"] == "receipt"
    # buyer balance drops by the receipt
    mine = client.get("/ledger/my", headers=w["buyer"]["owner"]).json()
    assert mine["balance_paisa"] == 58_000_000 - 10_000_000

    # allocating more than outstanding is refused
    r = client.post(
        "/ledger/receipts",
        json={"buyer_tenant_id": w["buyer"]["id"], "amount_paisa": 60_000_000,
              "method": "bank_transfer", "reference": "NIC-DEP-78",
              "allocations": [{"order_id": o1["id"], "amount_paisa": 30_000_000}]},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-r2"},
    )
    assert r.status_code == 422
    # allocations must sum to the receipt amount
    r = client.post(
        "/ledger/receipts",
        json={"buyer_tenant_id": w["buyer"]["id"], "amount_paisa": 5_000_000,
              "method": "bank_transfer", "reference": "NIC-DEP-79",
              "allocations": [{"order_id": o1["id"], "amount_paisa": 4_000_000}]},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-r3"},
    )
    assert r.status_code == 422


def test_aging_buckets_from_journal_lines(client, ledger_world):
    w = ledger_world
    today = datetime.now(UTC).date()
    o1 = w["confirmed_order"]("k-o1")  # 40 days old → 31-60
    o2 = w["confirmed_order"]("k-o2")  # 95 days old → 90+
    o3 = w["confirmed_order"]("k-o3")  # fresh, paid off → no outstanding
    _invoice(client, w["sup"], o1["id"], "TLY-A", "k-i1",
             invoice_date=(today - timedelta(days=40)).isoformat())
    _invoice(client, w["sup"], o2["id"], "TLY-B", "k-i2",
             invoice_date=(today - timedelta(days=95)).isoformat())
    _invoice(client, w["sup"], o3["id"], "TLY-C", "k-i3")
    client.post(
        "/ledger/receipts",
        json={"buyer_tenant_id": w["buyer"]["id"], "amount_paisa": 29_000_000,
              "method": "cash", "reference": "CASH-1",
              "allocations": [{"order_id": o3["id"], "amount_paisa": 29_000_000}]},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-r1"},
    )

    rows = client.get("/ledger/udharo/aging", headers=w["sup"]["owner"]).json()
    by_order = {r["order_id"]: r for r in rows}
    assert by_order[o1["id"]]["bucket"] == "31-60"
    assert by_order[o2["id"]]["bucket"] == "90+"
    assert by_order[o3["id"]]["outstanding_paisa"] == 0
    assert by_order[o1["id"]]["outstanding_paisa"] == 29_000_000


def test_reverse_entry_mirrors_never_edits(client, ledger_world):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    entry = _invoice(client, w["sup"], o["id"], "TLY-X", "k-inv").json()
    r = client.post(f"/ledger/journals/{entry['id']}/reverse",
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-rev"})
    assert r.status_code == 200, r.text
    rev = r.json()
    assert rev["entry_type"] == "reversal"
    assert sum(l["amount"] for l in rev["lines"]) == 0
    orig_accounts = {l["account_code"]: l["amount"] for l in entry["lines"]}
    rev_accounts = {l["account_code"]: l["amount"] for l in rev["lines"]}
    assert rev_accounts[1200] == -orig_accounts[1200]
    # original entry untouched
    got = client.get(f"/ledger/journals/{entry['id']}", headers=w["sup"]["owner"]).json()
    assert got["lines"] == entry["lines"]


def test_posted_journals_are_immutable_at_db_level(client, ledger_world, owner_conn, app_conn_factory):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    entry = _invoice(client, w["sup"], o["id"], "TLY-Y", "k-inv").json()
    line_id = entry["lines"][0]["id"]

    # the app role cannot UPDATE or DELETE journals at all
    with app_conn_factory() as c, c.cursor() as cur:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("UPDATE journal_lines SET amount = 1 WHERE id = %s", (line_id,))
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("DELETE FROM journal_entries WHERE id = %s", (entry["id"],))
        c.rollback()

    # and an unbalanced journal cannot even be committed via raw SQL
    with app_conn_factory() as c, c.cursor() as cur:
        cur.execute("SET app.current_tenant_id = '1'")
        cur.execute(
            "INSERT INTO journal_entries (tenant_id, entry_type, memo, entry_date, created_at) "
            "VALUES (1, 'receipt', 'unbalanced', now(), now()) RETURNING id"
        )
        eid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO journal_lines (entry_id, tenant_id, account_code, amount, memo, "
            "entry_date, created_at) VALUES (%s, 1, 1100, 50000, 'dr only', now(), now())",
            (eid,),
        )
        with pytest.raises(psycopg.Error, match="balanced"):
            c.commit()  # deferred constraint trigger rejects the unbalanced entry


def test_unbalanced_service_post_is_rejected_before_db(client, ledger_world):
    from app.modules.ledger.service import LineSpec, post_journal

    w = ledger_world
    from app.core.db import SessionLocal

    db = SessionLocal()
    try:
        with pytest.raises(Exception) as exc:
            post_journal(db, w["sup"]["id"], "receipt", "bad",
                         datetime.now(UTC),
                         [LineSpec(account_code=1100, amount=100),
                          LineSpec(account_code=1200, amount=90)])
        assert "unbalanced" in str(exc.value).lower()
        db.rollback()
    finally:
        db.close()


def test_buyer_ledger_isolation(client, ledger_world, wholesaler_factory):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    _invoice(client, w["sup"], o["id"], "TLY-Z", "k-inv")
    other = wholesaler_factory(2)
    mine = client.get("/ledger/my", headers=other["owner"]).json()
    assert mine["lines"] == [] and mine["balance_paisa"] == 0
    # the buyer cannot browse the supplier's journals
    assert client.get("/ledger/journals", headers=w["buyer"]["owner"]).status_code == 403


def test_export_csv_has_bs_dates_pan_and_npr(client, ledger_world):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    _invoice(client, w["sup"], o["id"], "TLY-INV-9", "k-inv")
    client.post(
        "/ledger/receipts",
        json={"buyer_tenant_id": w["buyer"]["id"], "amount_paisa": 9_000_000,
              "method": "bank_transfer", "reference": "NIC-1",
              "allocations": [{"order_id": o["id"], "amount_paisa": 9_000_000}]},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-r"},
    )
    r = client.get("/ledger/export", headers=w["sup"]["owner"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    body = r.text
    assert "TLY-INV-9" in body
    assert "111222333" in body   # buyer PAN via definer brief
    assert "NPR 290,000.00" in body
    assert re.search(r"\d{4}-\d{2}-\d{2} \([A-Z][a-z]+ \d{1,2}\)", body)  # BS date


def test_export_csv_date_filters(client, ledger_world):
    from datetime import UTC, datetime

    w = ledger_world
    o = w["confirmed_order"]("k-o")
    _invoice(client, w["sup"], o["id"], "TLY-INV-D", "k-inv-d")
    today = datetime.now(UTC).date().isoformat()

    # inclusive bounds that cover today keep the voucher
    body = client.get(
        f"/ledger/export?from_date={today}&to_date={today}", headers=w["sup"]["owner"]
    ).text
    assert "TLY-INV-D" in body

    # a window entirely in the future contains only the header row
    body = client.get(
        "/ledger/export?from_date=2030-01-01&to_date=2030-12-31", headers=w["sup"]["owner"]
    ).text
    assert "TLY-INV-D" not in body
    assert body.startswith("voucher_date_utc")

    r = client.get(
        "/ledger/export?from_date=2030-01-02&to_date=2030-01-01", headers=w["sup"]["owner"]
    )
    assert r.status_code == 422


def test_freight_clear_books_agency_2300(client, ledger_world):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    r = client.post(
        "/consignments",
        json={"order_id": o["id"], "zone_id": 2, "delivery_address": "Teku",
              "declared_weight_kg": "500", "freight_paisa": 50_000},
        headers={**w["sup"]["owner"], "Idempotency-Key": "k-c"},
    )
    cid = r.json()["id"]
    client.post("/loads", json={"consignment_ids": [cid], "carrier_name": "G",
                                "carrier_phone": "9851000010", "carrier_cost_paisa": 1,
                                "vehicle_no": "BA 1 KHA 1"},
                headers={**w["sup"]["owner"], "Idempotency-Key": "k-l"})
    r = client.post(f"/consignments/{cid}/freight/payment",
                    json={"method": "fonepay", "reference": "FP-1"},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-pay"})
    assert r.status_code == 200, r.text
    entries = client.get("/ledger/journals", headers=w["sup"]["owner"]).json()
    accrual = next(e for e in entries if e["entry_type"] == "freight_accrual")
    accounts = {l["account_code"]: l["amount"] for l in accrual["lines"]}
    assert accounts[1100] == 50_000       # bank confirmation
    assert accounts[2300] == -50_000      # Freight clearing (agency pass-through)


def test_depart_books_principal_5000(client, ledger_world):
    w = ledger_world
    _lid, _pairs = w["delivered_load"]("a")
    entries = client.get("/ledger/journals", headers=w["sup"]["owner"]).json()
    cost = next(e for e in entries if e["entry_type"] == "carrier_cost")
    accounts = {l["account_code"]: l["amount"] for l in cost["lines"]}
    assert accounts[5000] == 2_830_000    # Carrier cost (principal)
    assert accounts[2100] == -2_830_000    # Carrier payable
