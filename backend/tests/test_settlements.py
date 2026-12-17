"""48-hour carrier settlement: the pod.verified worker handler creates an
instruction (never a payout); a human bank confirmation settles it and posts
the balancing journal. NRB gate: from load 21, principal rails are refused."""


from sqlalchemy import text

from app import worker
from app.core.db import SessionLocal


def _tick() -> int:
    db = SessionLocal()
    try:
        return worker.tick(db)
    finally:
        db.rollback()
        db.close()


def test_worker_creates_settlement_instruction(client, ledger_world, owner_conn):
    w = ledger_world
    lid, _pairs = w["delivered_load"]("a")
    assert _tick() >= 1

    rows = client.get("/settlements", headers=w["sup"]["owner"]).json()
    assert len(rows) == 1
    s = rows[0]
    assert s["load_id"] == lid
    assert s["amount_paisa"] == 2_830_000
    assert s["status"] == "pending_bank_payout"  # no autonomous payout, ever
    assert s["rail"] == "principal"  # first load, pilot phase (≤ 20 loads)
    gap = owner_conn.execute(
        text("SELECT due_at - delivered_at FROM carrier_settlements cs "
             "JOIN loads l ON l.id = cs.load_id WHERE cs.load_id = :l"),
        {"l": lid},
    ).scalar()
    assert gap.total_seconds() == 48 * 3600

    # idempotent: a second tick never duplicates the instruction
    _tick()
    assert len(client.get("/settlements", headers=w["sup"]["owner"]).json()) == 1


def test_confirm_settles_and_posts_payout_journal(client, ledger_world):
    w = ledger_world
    _lid, _pairs = w["delivered_load"]("a")
    _tick()
    s = client.get("/settlements", headers=w["sup"]["owner"]).json()[0]

    r = client.post(f"/settlements/{s['id']}/confirm",
                    json={"bank_ref": "NIC-SETTLE-99"},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-st1"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "settled"
    assert r.json()["bank_ref"] == "NIC-SETTLE-99"

    entries = client.get("/ledger/journals", headers=w["sup"]["owner"]).json()
    payout = next(e for e in entries if e["entry_type"] == "carrier_payout")
    accounts = {l["account_code"]: l["amount"] for l in payout["lines"]}
    assert accounts[1100] == 2_830_000   # principal rail paid from bank
    assert accounts[2100] == -2_830_000  # carrier payable cleared

    # settling twice is refused
    r = client.post(f"/settlements/{s['id']}/confirm",
                    json={"bank_ref": "NIC-SETTLE-100"},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-st2"})
    assert r.status_code == 409


def test_nrb_gate_principal_refused_past_load_20(client, ledger_world, owner_conn):
    w = ledger_world
    _lid, _pairs = w["delivered_load"]("a")
    _tick()
    s = client.get("/settlements", headers=w["sup"]["owner"]).json()[0]
    assert s["rail"] == "principal"

    # the supplier crosses the 20-load concierge boundary
    owner_conn.execute(
        text(
            "INSERT INTO loads (tenant_id, state, carrier_name, carrier_phone, "
            "carrier_cost_paisa, capacity_kg, mini_truck_split, created_at) "
            "SELECT 1, 'assembled', 'X', '9800000000', 100000, 10000, false, now() "
            "FROM generate_series(1, 20)"
        )
    )

    # NRB Payment-Related Work Licensing Policy 2079: from load 21 the agency
    # settlement must run through a bank escrow/nodal account or an NRB PSP
    r = client.post(f"/settlements/{s['id']}/confirm",
                    json={"bank_ref": "NIC-1", "rail": "principal"},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-gate1"})
    assert r.status_code == 403
    assert "escrow" in r.json()["detail"].lower() or "NRB" in r.json()["detail"]

    # the bank rail settles it and posts the agency-side journal (2300)
    r = client.post(f"/settlements/{s['id']}/confirm",
                    json={"bank_ref": "NIC-ESCROW-1", "rail": "bank_tripartite_escrow"},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-gate2"})
    assert r.status_code == 200, r.text
    assert r.json()["rail"] == "bank_tripartite_escrow"
    entries = client.get("/ledger/journals", headers=w["sup"]["owner"]).json()
    payout = next(e for e in entries if e["entry_type"] == "carrier_payout")
    accounts = {l["account_code"]: l["amount"] for l in payout["lines"]}
    assert accounts[2300] == 2_830_000   # agency: paid out of Freight clearing
    assert accounts[2100] == -2_830_000


def test_worker_rail_choice_follows_load_count(client, ledger_world, owner_conn):
    w = ledger_world
    _pairs = w["delivered_load"]("a")
    # pre-cross the boundary so the handler must pick a bank rail
    owner_conn.execute(
        text(
            "INSERT INTO loads (tenant_id, state, carrier_name, carrier_phone, "
            "carrier_cost_paisa, capacity_kg, mini_truck_split, created_at) "
            "SELECT 1, 'assembled', 'X', '9800000000', 100000, 10000, false, now() "
            "FROM generate_series(1, 20)"
        )
    )
    _tick()
    rows = client.get("/settlements", headers=w["sup"]["owner"]).json()
    assert rows[0]["rail"] == "bank_tripartite_escrow"
