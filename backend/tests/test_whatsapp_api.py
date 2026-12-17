"""WhatsApp Business Cloud API webhooks: hub challenge, HMAC signature
verification, message dedup, check-post pings from carrier phones, order-book
photo drafts (human confirmation), and read-only contractor messages via the
sender stub."""

import hashlib
import hmac
import json

from sqlalchemy import text

from app.core.config import settings


def _sign(body: bytes) -> str:
    digest = hmac.new(settings.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _post_webhook(client, payload, signature=None):
    body = json.dumps(payload).encode()
    return client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json",
                 "X-Hub-Signature-256": signature or _sign(body)},
    )


def _message(msg, wa_id="9779841000010"):
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "EID",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "messages": [msg],
                    "contacts": [{"profile": {"name": "Sender"}, "wa_id": wa_id}],
                },
                "field": "messages",
            }],
        }],
    }


# ---------- hub verification ----------

def test_hub_challenge_verified(client):
    r = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe",
                "hub.verify_token": settings.whatsapp_verify_token,
                "hub.challenge": "challenge-12345"},
    )
    assert r.status_code == 200
    assert r.text == "challenge-12345"


def test_hub_challenge_wrong_token_403(client):
    r = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "x"},
    )
    assert r.status_code == 403


# ---------- signature verification + dedup ----------

def test_post_requires_valid_signature(client):
    payload = _message({"id": "wamid.1", "from": "9779841000010", "type": "text",
                        "text": {"body": "cp 1 mugling"}})
    r = _post_webhook(client, payload, signature="sha256=" + "0" * 64)
    assert r.status_code == 403
    r = client.post("/webhooks/whatsapp", content=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 403


def test_replay_is_200_duplicate_without_reprocessing(client, owner_conn):
    msg = {"id": "wamid.replay", "from": "9779841000010", "type": "text",
           "text": {"body": "hello"}}
    payload = _message(msg)
    assert _post_webhook(client, payload).status_code == 200
    r = _post_webhook(client, payload)  # Meta retries: never an error
    assert r.status_code == 200
    assert "duplicate" in r.json()["detail"]
    n = owner_conn.execute(
        text("SELECT count(*) FROM whatsapp_messages WHERE message_id = 'wamid.replay'")
    ).scalar()
    assert n == 1


# ---------- check-post pings ----------

def _load_in_transit(owner_conn, load_id=1, carrier_phone="9779841000010"):
    owner_conn.execute(
        text(
            "INSERT INTO tenants (kind, name, monthly_price_paisa, kyc_status, created_at, updated_at) "
            "VALUES ('supplier','Sup',250000,'verified',now(),now())"
        )
    )
    owner_conn.execute(
        text(
            "INSERT INTO loads (id, tenant_id, state, carrier_name, carrier_phone, "
            "carrier_cost_paisa, capacity_kg, mini_truck_split, created_at) "
            f"VALUES ({load_id}, 1, 'in_transit', 'Gopal Yatayat', '{carrier_phone}', 100, 10000, false, now())"
        )
    )


def test_checkpost_ping_from_carrier_phone(client, owner_conn):
    _load_in_transit(owner_conn)
    # Devanagari digits in the command normalize to ASCII before parsing
    msg = {"id": "wamid.cp1", "from": "9779841000010", "type": "text",
           "text": {"body": "CP १ mugling tea break"}}
    r = _post_webhook(client, _message(msg))
    assert r.status_code == 200, r.text
    row = owner_conn.execute(
        text("SELECT name, note FROM load_checkposts WHERE load_id = 1")
    ).fetchone()
    assert row[0] == "mugling"
    assert "tea break" in row[1]


def test_checkpost_ping_from_wrong_phone_ignored(client, owner_conn):
    _load_in_transit(owner_conn)
    msg = {"id": "wamid.cp2", "from": "9779999000000", "type": "text",
           "text": {"body": "cp 1 mugling"}}
    r = _post_webhook(client, _message(msg))
    assert r.status_code == 200
    assert "ignored" in r.json()["detail"].lower()
    n = owner_conn.execute(text("SELECT count(*) FROM load_checkposts")).scalar()
    assert n == 0


# ---------- order-book photo drafts ----------

def test_image_message_creates_pending_draft(client, ledger_world):
    w = ledger_world
    msg = {
        "id": "wamid.photo1",
        "from": w["buyer"]["phone"],  # the wholesaler owner's phone
        "type": "image",
        "image": {"id": "media-1", "mime_type": "image/jpeg", "sha256": "aaa", "caption": "5 bundle ROD"},
    }
    r = _post_webhook(client, _message(msg))
    assert r.status_code == 200, r.text

    drafts = client.get("/drafts", headers=w["buyer"]["owner"]).json()
    assert len(drafts) == 1
    d = drafts[0]
    assert d["status"] == "draft_pending_human_confirmation"
    assert d["caption"] == "5 bundle ROD"
    assert d["source_message_id"] == "wamid.photo1"
    # the inbound photo object is stored immutably (write-once, content-addressed)
    from app.core.storage import get_object_store
    assert get_object_store().exists(d["photo_key"])

    # confirm and discard are human decisions
    r = client.post(f"/drafts/{d['id']}/confirm", headers={**w["buyer"]["owner"], "Idempotency-Key": "k-c"})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    r = client.post(f"/drafts/{d['id']}/discard", headers={**w["buyer"]["owner"], "Idempotency-Key": "k-d"})
    assert r.status_code == 409  # already decided


def test_draft_from_unknown_phone_is_ignored(client):
    msg = {"id": "wamid.photo2", "from": "9770000000000", "type": "image",
           "image": {"id": "media-2", "caption": "x"}}
    r = _post_webhook(client, _message(msg))
    assert r.status_code == 200
    assert "ignored" in r.json()["detail"].lower()


# ---------- read-only contractor messages ----------

def test_contractor_quote_and_ledger_via_stub(client, ledger_world, monkeypatch, owner_conn):
    w = ledger_world
    o = w["confirmed_order"]("k-o")
    site = client.post(
        "/sites",
        json={"name": "Bhaisepati house", "contractor_name": "Ram Bahadur",
              "contractor_phone": "9779801000011", "address": "Lalitpur"},
        headers={**w["buyer"]["owner"], "Idempotency-Key": "k-site"},
    ).json()

    sent = []
    from app.modules.whatsapp import routes as wa_routes

    class _StubSender:
        def send_text(self, to, body):
            sent.append((to, body))

    monkeypatch.setattr(wa_routes, "get_sender", lambda: _StubSender())
    r = client.post(
        "/whatsapp/contractor-quote",
        json={"order_id": o["id"], "site_ledger_id": site["id"]},
        headers={**w["buyer"]["owner"], "Idempotency-Key": "k-q1"},
    )
    assert r.status_code == 200, r.text
    to, body = sent[0]
    assert to == "9779801000011"
    assert "ROD-TMT" in body and "NPR" in body  # factual quotation, read-only

    client.post("/sites/1/entries", json={"memo": "goods", "amount_paisa": 12_000},
                headers={**w["buyer"]["owner"], "Idempotency-Key": "k-e1"})
    r = client.post(
        "/whatsapp/contractor-ledger",
        json={"site_ledger_id": site["id"]},
        headers={**w["buyer"]["owner"], "Idempotency-Key": "k-q2"},
    )
    assert r.status_code == 200, r.text
    assert sent[1][0] == "9779801000011"
    assert "NPR 120.00" in sent[1][1]  # balance rendered from paisa


def test_supplier_cannot_use_contractor_sender(client, ledger_world):
    w = ledger_world
    r = client.post("/whatsapp/contractor-ledger", json={"site_ledger_id": 1},
                    headers={**w["sup"]["owner"], "Idempotency-Key": "k-x"})
    assert r.status_code in (403, 404)


def test_supplier_directory(client, ledger_world):
    w = ledger_world
    r = client.get("/suppliers", headers=w["buyer"]["owner"])
    assert r.status_code == 200, r.text
    names = [s["name"] for s in r.json()]
    assert "Supplier 1" in names
    # tenant ids and nothing private
    assert all(set(s) == {"id", "name"} for s in r.json())
