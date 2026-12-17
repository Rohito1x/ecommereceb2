"""Identity & PAN/VAT KYC — full-stack API tests running as the non-superuser
app role, so RLS is genuinely in effect on every request."""

SUPPLIER_A = {
    "kind": "supplier",
    "name": "Birgunj Wires Pvt Ltd",
    "pan": "987654321",
    "vat_registered": True,
    "saas_tier": "starter",
    "owner_phone": "9841000001",
    "owner_name": "A Owner",
}


def _create_tenant(client, admin_headers, payload, key):
    return client.post(
        "/platform/tenants",
        json=payload,
        headers={**admin_headers, "Idempotency-Key": key},
    )


# ---------- auth ----------

def test_dev_otp_console_log_is_double_gated(client, monkeypatch, caplog):
    """The code may reach the console only with env='dev' AND explicit
    HIMAGIRI_DEV_LOG_OTP=true — never an HTTP response, never prod."""
    import logging

    from app.core.config import settings
    from app.modules.identity import auth as identity_auth

    monkeypatch.setattr(identity_auth, "generate_otp", lambda: "123456")
    caplog.set_level(logging.WARNING, logger="app.modules.identity.auth")

    # default: off — the RM-logged code must not appear at all
    assert settings.dev_log_otp is False
    r = client.post("/auth/otp/request", json={"phone": "9800000001"})
    assert r.status_code == 202
    assert "123456" not in r.text
    assert "DEV ONLY" not in caplog.text

    # opt-in in dev: console only, still never in the response
    monkeypatch.setattr(settings, "dev_log_otp", True)
    caplog.clear()
    r = client.post("/auth/otp/request", json={"phone": "9800000001"})
    assert r.status_code == 202
    assert "123456" not in r.text
    assert "DEV ONLY" in caplog.text and "9800000001" in caplog.text

    # opted in but not dev: still silent
    monkeypatch.setattr(settings, "env", "staging")
    caplog.clear()
    assert client.post("/auth/otp/request", json={"phone": "9800000001"}).status_code == 202
    assert "DEV ONLY" not in caplog.text


def test_dev_otp_file_sink_is_opt_in(client, monkeypatch, tmp_path):
    """E2E reads the OTP from a file because it cannot read a console; the file
    sink shares the same double gate and never touches the HTTP response."""
    from app.core.config import settings
    from app.modules.identity import auth as identity_auth

    monkeypatch.setattr(identity_auth, "generate_otp", lambda: "123456")
    log_file = tmp_path / "otp.log"

    # console gate off: no file, even with a path configured
    monkeypatch.setattr(settings, "dev_log_otp", False)
    monkeypatch.setattr(settings, "dev_otp_log_file", str(log_file))
    assert client.post("/auth/otp/request", json={"phone": "9800000001"}).status_code == 202
    assert not log_file.exists()

    # both gates on: written for the E2E helper, still absent from the response
    monkeypatch.setattr(settings, "dev_log_otp", True)
    r = client.post("/auth/otp/request", json={"phone": "9800000001"})
    assert r.status_code == 202
    assert "123456" not in r.text
    assert "9800000001 login 123456" in log_file.read_text()

    # opted in but not dev: silent
    monkeypatch.setattr(settings, "env", "prod")
    client.post("/auth/otp/request", json={"phone": "9800000001"})
    assert log_file.read_text().count("123456") == 1


def test_otp_verify_unknown_phone_is_401(client, fixed_otp):
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    r = client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"})
    assert r.status_code == 401


def test_wrong_otp_code_is_401_then_correct_works(client, admin_headers, fixed_otp):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    assert client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "000000"}).status_code == 401
    r = client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "owner"
    assert body["tenant"]["kind"] == "supplier"
    assert body["tenant"]["monthly_price_paisa"] == 250000


def test_otp_single_use(client, admin_headers, fixed_otp):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    assert client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"}).status_code == 200
    assert client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"}).status_code == 401


def test_otp_rate_limit(client):
    for _ in range(5):
        assert client.post("/auth/otp/request", json={"phone": "9841000001"}).status_code == 202
    assert client.post("/auth/otp/request", json={"phone": "9841000001"}).status_code == 429


def test_devanagari_phone_accepted_at_ingress(client, fixed_otp, admin_headers):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    to_devanagari = str.maketrans("0123456789", "०१२३४५६७८९")
    phone = "9841000001".translate(to_devanagari)
    code = "123456".translate(to_devanagari)
    assert client.post("/auth/otp/request", json={"phone": phone}).status_code == 202
    assert client.post("/auth/otp/verify", json={"phone": phone, "code": code}).status_code == 200


def test_missing_token_is_401(client):
    assert client.get("/tenants/me").status_code == 401


def test_health_checks_the_database(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": "ok"}


def test_health_is_503_when_the_database_is_unreachable(client, monkeypatch):
    from sqlalchemy import create_engine

    from app import main

    dead = create_engine(
        "postgresql+psycopg://nobody:nobody@127.0.0.1:1/nothing",
        connect_args={"connect_timeout": 1},
    )
    monkeypatch.setattr(main, "engine", dead)
    r = client.get("/health")
    assert r.status_code == 503
    assert r.json() == {"status": "error", "db": "error"}
    dead.dispose()


def test_logout_revokes_the_token_immediately(client, login):
    token = login("9800000001")
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/tenants/me", headers=headers).status_code == 403  # admin, no tenant
    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/tenants/me", headers=headers).status_code == 401
    assert client.post("/auth/logout", headers=headers).status_code == 401


def test_logout_requires_a_token(client):
    assert client.post("/auth/logout").status_code == 401


# ---------- platform admin: tenant lifecycle ----------

def test_admin_creates_supplier_with_paisa_price(client, admin_headers):
    r = _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["kind"] == "supplier"
    assert body["monthly_price_paisa"] == 250000  # BIGINT paisa, never float
    assert body["kyc_status"] == "pending"


def test_admin_creates_wholesaler_free(client, admin_headers):
    payload = {"kind": "wholesaler", "name": "Kalanki Hardware", "owner_phone": "9841000009"}
    r = _create_tenant(client, admin_headers, payload, "k-w")
    assert r.status_code == 201
    assert r.json()["monthly_price_paisa"] == 0


def test_admin_lists_tenants_for_the_console(
    client, admin_headers, supplier_factory, wholesaler_factory
):
    sup = supplier_factory(1)
    buyer = wholesaler_factory(1)
    rows = client.get("/platform/tenants", headers=admin_headers).json()
    assert {(r["id"], r["kind"]) for r in rows} == {
        (sup["id"], "supplier"),
        (buyer["id"], "wholesaler"),
    }
    # tenant owners are not platform admins
    assert client.get("/platform/tenants", headers=sup["owner"]).status_code == 403


def test_supplier_requires_saas_tier(client, admin_headers):
    payload = dict(SUPPLIER_A)
    payload.pop("saas_tier")
    r = _create_tenant(client, admin_headers, payload, "k-bad")
    assert r.status_code == 422


def test_create_tenant_requires_idempotency_key(client, admin_headers):
    r = client.post("/platform/tenants", json=SUPPLIER_A, headers=admin_headers)
    assert r.status_code == 422


def test_idempotency_replay_is_409_single_row(client, admin_headers, owner_conn):
    from sqlalchemy import text

    assert _create_tenant(client, admin_headers, SUPPLIER_A, "k-dup").status_code == 201
    r = _create_tenant(client, admin_headers, SUPPLIER_A, "k-dup")
    assert r.status_code == 409
    n = owner_conn.execute(text("SELECT count(*) FROM tenants")).scalar()
    assert n == 1


def test_duplicate_owner_phone_is_409(client, admin_headers, owner_conn):
    from sqlalchemy import text

    assert _create_tenant(client, admin_headers, SUPPLIER_A, "k-a").status_code == 201
    payload = dict(SUPPLIER_A, name="Copycat Traders", saas_tier="growth")
    r = _create_tenant(client, admin_headers, payload, "k-b")
    assert r.status_code == 409
    n = owner_conn.execute(text("SELECT count(*) FROM tenants")).scalar()
    assert n == 1


def test_non_admin_cannot_create_tenants(client, admin_headers, login):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    supplier_headers = {"Authorization": f"Bearer {login('9841000001')}"}
    payload = dict(SUPPLIER_A, owner_phone="9841000099")
    r = client.post("/platform/tenants", json=payload, headers={**supplier_headers, "Idempotency-Key": "k-x"})
    assert r.status_code == 403


def test_kyc_verify_by_admin_flow(client, admin_headers, login):
    tenant = _create_tenant(client, admin_headers, SUPPLIER_A, "k-a").json()
    owner = {"Authorization": f"Bearer {login('9841000001')}"}

    me = client.get("/tenants/me", headers=owner).json()
    assert me["kyc_status"] == "pending"
    assert me["contract_accepted"] is False

    r = client.post(
        f"/platform/tenants/{tenant['id']}/kyc/verify",
        json={"pan": "९८७६५४३२१", "vat_registered": True},  # Devanagari PAN at ingress
        headers={**admin_headers, "Idempotency-Key": "k-kyc"},
    )
    assert r.status_code == 200
    assert r.json()["kyc_status"] == "verified"

    me = client.get("/tenants/me", headers=owner).json()
    assert me["kyc_status"] == "verified"
    assert me["pan"] == "987654321"


def test_kyc_verify_requires_idempotency_key(client, admin_headers):
    tenant = _create_tenant(client, admin_headers, SUPPLIER_A, "k-a").json()
    r = client.post(f"/platform/tenants/{tenant['id']}/kyc/verify", json={}, headers=admin_headers)
    assert r.status_code == 422


# ---------- ECA 2081 seller gate, dealer tiers ----------

def _active_supplier(client, admin_headers, login):
    """Create supplier A, verify KYC, accept contract; return owner headers + tier helper."""
    tenant = _create_tenant(client, admin_headers, SUPPLIER_A, "k-a").json()
    client.post(
        f"/platform/tenants/{tenant['id']}/kyc/verify",
        json={},
        headers={**admin_headers, "Idempotency-Key": "k-kyc"},
    )
    owner = {"Authorization": f"Bearer {login('9841000001')}"}
    r = client.post("/tenants/me/contract/accept", headers={**owner, "Idempotency-Key": "k-ctr"})
    assert r.status_code == 200, r.text
    return owner


def test_tiers_blocked_until_kyc_and_contract(client, admin_headers, login):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    owner = {"Authorization": f"Bearer {login('9841000001')}"}
    r = client.post("/tenants/me/dealer-tiers", json={"name": "A"},
                    headers={**owner, "Idempotency-Key": "k-t1"})
    assert r.status_code == 403
    assert "seller_not_active" in r.json()["detail"]


def test_active_supplier_manages_tiers_and_assignments(client, admin_headers, login):
    owner = _active_supplier(client, admin_headers, login)
    r = client.post("/tenants/me/dealer-tiers", json={"name": "gold"},
                    headers={**owner, "Idempotency-Key": "k-t1"})
    assert r.status_code == 201, r.text
    tier_id = r.json()["id"]

    # duplicate name → 409
    r = client.post("/tenants/me/dealer-tiers", json={"name": "gold"},
                    headers={**owner, "Idempotency-Key": "k-t2"})
    assert r.status_code == 409

    to_devanagari = str.maketrans("0123456789", "०१२३४५६७८९")
    r = client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": "9841000099".translate(to_devanagari), "tier_id": tier_id},
        headers={**owner, "Idempotency-Key": "k-asg1"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["dealer_phone"] == "9841000099"

    # same dealer again → 409
    r = client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": "9841000099", "tier_id": tier_id},
        headers={**owner, "Idempotency-Key": "k-asg2"},
    )
    assert r.status_code == 409

    assert len(client.get("/tenants/me/dealer-tiers", headers=owner).json()) == 1
    assignments = client.get("/tenants/me/dealer-tier-assignments", headers=owner).json()
    assert len(assignments) == 1
    assert assignments[0]["dealer_phone"] == "9841000099"
    assert assignments[0]["tier_id"] == tier_id

    r_staff = client.post(
        "/tenants/me/users",
        json={"phone": "9841000088", "full_name": "Dispatch Clerk"},
        headers={**owner, "Idempotency-Key": "k-staff-list"},
    )
    assert r_staff.status_code == 201, r_staff.text
    users = client.get("/tenants/me/users", headers=owner).json()
    assert {u["phone"] for u in users} == {"9841000001", "9841000088"}


def test_contract_accept_replay_and_wholesaler_rejected(client, admin_headers, login):
    owner = _active_supplier(client, admin_headers, login)
    r = client.post("/tenants/me/contract/accept", headers={**owner, "Idempotency-Key": "k-ctr2"})
    assert r.status_code == 409  # already accepted

    payload = {"kind": "wholesaler", "name": "Kalanki Hardware", "owner_phone": "9841000009"}
    _create_tenant(client, admin_headers, payload, "k-w")
    w = {"Authorization": f"Bearer {login('9841000009')}"}
    assert client.post("/tenants/me/contract/accept", headers={**w, "Idempotency-Key": "k-ctr3"}).status_code == 403
    assert client.get("/tenants/me/dealer-tiers", headers=w).status_code == 403


def test_supplier_b_cannot_see_supplier_a_tiers(client, admin_headers, login):
    owner_a = _active_supplier(client, admin_headers, login)
    client.post("/tenants/me/dealer-tiers", json={"name": "gold"},
                headers={**owner_a, "Idempotency-Key": "k-t1"})

    supplier_b = dict(SUPPLIER_A, name="Teku Switchgear", pan="987654322", owner_phone="9841000002")
    tenant_b = _create_tenant(client, admin_headers, supplier_b, "k-b").json()
    client.post(f"/platform/tenants/{tenant_b['id']}/kyc/verify", json={},
                headers={**admin_headers, "Idempotency-Key": "k-kyc-b"})
    owner_b = {"Authorization": f"Bearer {login('9841000002')}"}
    client.post("/tenants/me/contract/accept", headers={**owner_b, "Idempotency-Key": "k-ctr-b"})

    # RLS: B sees zero of A's tiers, assignments, or users
    assert client.get("/tenants/me/dealer-tiers", headers=owner_b).json() == []
    assert client.get("/tenants/me/dealer-tier-assignments", headers=owner_b).json() == []
    assert {u["phone"] for u in client.get("/tenants/me/users", headers=owner_b).json()} == {"9841000002"}

    # B cannot assign A's tier — it is invisible under B's tenant GUC
    r = client.post(
        "/tenants/me/dealer-tier-assignments",
        json={"dealer_phone": "9841000099", "tier_id": 1},  # A's tier
        headers={**owner_b, "Idempotency-Key": "k-asg-b"},
    )
    assert r.status_code == 404


def test_wholesaler_profile(client, admin_headers, login):
    payload = {"kind": "wholesaler", "name": "Kalanki Hardware", "owner_phone": "9841000009"}
    _create_tenant(client, admin_headers, payload, "k-w")
    w = {"Authorization": f"Bearer {login('9841000009')}"}
    me = client.get("/tenants/me", headers=w).json()
    assert me["kind"] == "wholesaler"
    assert me["monthly_price_paisa"] == 0
    assert me["kyc_status"] == "pending"


# ---------- pre-M3 hardening ----------

def test_otp_verify_attempt_limit_invalidates_code(client, admin_headers, fixed_otp):
    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    for _ in range(5):
        r = client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "000000"})
        assert r.status_code == 401
    # the correct code is now rejected too — the row was invalidated by the cap
    r = client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"})
    assert r.status_code == 401
    # ... until a new code is issued
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    assert client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"}).status_code == 200


def test_otp_hash_is_keyed_not_plain_sha256():
    import hashlib

    from app.modules.identity.auth import hash_otp

    assert hash_otp("9841000001", "123456") != hashlib.sha256(b"9841000001:123456").hexdigest()


def test_otp_consume_update_is_single_use(owner_conn, client, admin_headers, fixed_otp):
    """Pins the atomic consume predicate: a concurrent second verify that
    loses the race gets 0 rows and must 401."""
    from sqlalchemy import text

    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    otp_id = owner_conn.execute(text("SELECT max(id) FROM otp_codes")).scalar()
    consume = text(
        "UPDATE otp_codes SET consumed_at = now() "
        "WHERE id = :i AND consumed_at IS NULL RETURNING id"
    )
    assert owner_conn.execute(consume, {"i": otp_id}).fetchone() is not None
    assert owner_conn.execute(consume, {"i": otp_id}).fetchone() is None


def test_expired_otp_and_tokens_purged_on_otp_issue(client, admin_headers, fixed_otp, owner_conn):
    from sqlalchemy import text

    _create_tenant(client, admin_headers, SUPPLIER_A, "k-a")
    client.post("/auth/otp/request", json={"phone": "9841000001"})
    assert client.post("/auth/otp/verify", json={"phone": "9841000001", "code": "123456"}).status_code == 200
    owner_conn.execute(
        text("UPDATE otp_codes SET expires_at = now() - interval '2 hours', "
             "created_at = now() - interval '2 hours'")
    )
    owner_conn.execute(text("UPDATE session_tokens SET expires_at = now() - interval '2 hours'"))
    client.post("/auth/otp/request", json={"phone": "9841000001"})  # triggers the purge
    n_otp = owner_conn.execute(text("SELECT count(*) FROM otp_codes WHERE expires_at <= now()")).scalar()
    n_tok = owner_conn.execute(text("SELECT count(*) FROM session_tokens")).scalar()
    assert n_otp == 0  # only the fresh, unexpired code remains
    assert n_tok == 0


def test_same_idempotency_key_reusable_across_tenants(client, supplier_factory):
    # keys are tenant-scoped: two suppliers may independently use the same key
    sup_a = supplier_factory(1)
    sup_b = supplier_factory(2)
    for sup in (sup_a, sup_b):
        r = client.post(
            "/tenants/me/dealer-tiers",
            json={"name": "platinum"},  # supplier_factory already seeded "gold"
            headers={**sup["owner"], "Idempotency-Key": "k-same"},
        )
        assert r.status_code == 201, r.text


def test_duplicate_pan_is_409(client, admin_headers):
    assert _create_tenant(client, admin_headers, SUPPLIER_A, "k-a").status_code == 201
    dupe = dict(SUPPLIER_A, name="Second Trader", owner_phone="9841000002")
    r = _create_tenant(client, admin_headers, dupe, "k-b")
    assert r.status_code == 409
    assert "PAN" in r.json()["detail"]

    # same PAN via kyc/verify on a PAN-less third tenant → 409 as well
    third = _create_tenant(
        client, admin_headers, dict(SUPPLIER_A, pan=None, name="Third", owner_phone="9841000003"), "k-c"
    ).json()
    r = client.post(
        f"/platform/tenants/{third['id']}/kyc/verify",
        json={"pan": SUPPLIER_A["pan"]},
        headers={**admin_headers, "Idempotency-Key": "k-kyc-dup"},
    )
    assert r.status_code == 409
