"""Bank credit packager: bank-named, expiring, revocable borrower consent; a
factual 12-month JSON with verified POD rate, udharo behaviour, dispute count
and the M4 document hash-chain integrity status. Facts only — no score."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text


def _consent(client, buyer, bank="NIC Asia Bank", expires_days=60, key="k-cs"):
    return client.post(
        "/credit/consents",
        json={"bank_name": bank,
              "expires_at": (datetime.now(UTC) + timedelta(days=expires_days)).isoformat()},
        headers={**buyer["owner"], "Idempotency-Key": key},
    )


def test_consent_lifecycle_gates_the_file(client, ledger_world, owner_conn):
    w = ledger_world
    w["delivered_load"]("a")
    r = _consent(client, w["buyer"])
    assert r.status_code == 201, r.text
    consent = r.json()
    assert consent["bank_name"] == "NIC Asia Bank"
    assert consent["revoked_at"] is None

    r = client.get(f"/credit/file?consent_id={consent['id']}", headers=w["buyer"]["owner"])
    assert r.status_code == 200

    # revocation stops any further file generation (audit row kept)
    r = client.post(f"/credit/consents/{consent['id']}/revoke",
                    headers={**w["buyer"]["owner"], "Idempotency-Key": "k-rv"})
    assert r.status_code == 200 and r.json()["revoked_at"] is not None
    r = client.get(f"/credit/file?consent_id={consent['id']}", headers=w["buyer"]["owner"])
    assert r.status_code == 403

    # expired consent is equally dead: created valid, then time passed
    stale = _consent(client, w["buyer"], bank="Nabil Bank", key="k-cs2").json()
    owner_conn.execute(
        text("UPDATE bank_consents SET expires_at = now() - interval '1 day' WHERE id = :i"),
        {"i": stale["id"]},
    )
    r = client.get(f"/credit/file?consent_id={stale['id']}", headers=w["buyer"]["owner"])
    assert r.status_code == 403


def test_suppliers_cannot_read_consents(client, ledger_world):
    w = ledger_world
    _consent(client, w["buyer"])
    # the consent route is buyer-side only
    r = client.get("/credit/consents", headers=w["sup"]["owner"])
    assert r.status_code == 403


def test_credit_pack_is_factual_and_chain_aware(client, ledger_world, owner_conn):
    w = ledger_world
    _lid, pairs = w["delivered_load"]("a")
    cid = pairs[0][1]["id"]
    client.post(f"/consignments/{cid}/bilty", headers={**w["sup"]["owner"], "Idempotency-Key": "k-b"})
    consent = _consent(client, w["buyer"]).json()

    r = client.get(f"/credit/file?consent_id={consent['id']}", headers=w["buyer"]["owner"])
    assert r.status_code == 200, r.text
    pack = r.json()
    assert pack["bank_name"] == "NIC Asia Bank"
    assert pack["borrower"]["pan"] == "111222333"
    assert pack["order_volume"]["count"] >= 1
    assert isinstance(pack["order_volume"]["total_paisa"], int)
    assert pack["pod"]["verified_rate"] == 1.0
    assert "aging_open_invoices" in pack["udharo"]
    assert isinstance(pack["disputes"], int)
    assert pack["documents"]["chain_intact"] is True
    # facts only, by construction
    assert "score" not in pack and "recommendation" not in pack
    assert pack["no_lending_recommendation"] is True

    # tamper with a stored document → the chain check catches it
    owner_conn.execute(
        text("UPDATE documents SET sha256 = 'deadbeef' WHERE consignment_id = :c"),
        {"c": cid},
    )
    r = client.get(f"/credit/file?consent_id={consent['id']}", headers=w["buyer"]["owner"])
    assert r.status_code == 200
    assert r.json()["documents"]["chain_intact"] is False
