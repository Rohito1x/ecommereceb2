"""Brevo email verification OTP + verified user email tests against real PostgreSQL."""

import os
import subprocess
import sys
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

from app.core.config import settings

BACKEND = Path(__file__).resolve().parents[1]


def test_brevo_provider_sends_v3_smtp_request_and_maps_errors(client, fixed_otp, monkeypatch):
    sent_calls: list[dict] = []

    class _OkResp:
        def raise_for_status(self) -> None:
            return None

    def _fake_post(url, *, headers, json, timeout):
        sent_calls.append({"url": url, "headers": headers, "json": json})
        return _OkResp()

    monkeypatch.setattr(settings, "email_otp_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test-secret-001")
    monkeypatch.setattr(settings, "brevo_sender_email", "verify@himagiri.np")
    monkeypatch.setattr(settings, "brevo_sender_name", "Himagiri Trade")
    monkeypatch.setattr("app.modules.identity.email_providers.httpx.post", _fake_post)

    r = client.post(
        "/auth/email/request",
        json={"email": "Buyer.Desk@NepalCable.com", "purpose": "signup"},
    )
    assert r.status_code == 202, r.text
    assert len(sent_calls) == 1
    call = sent_calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == "xkeysib-test-secret-001"
    assert call["json"]["sender"] == {"name": "Himagiri Trade", "email": "verify@himagiri.np"}
    assert call["json"]["to"] == [{"email": "buyer.desk@nepalcable.com"}]
    assert "123456" in call["json"]["subject"]
    assert "123456" in call["json"]["htmlContent"]

    def _fail_post(url, *, headers, json, timeout):
        raise httpx.ConnectError("brevo unreachable")

    monkeypatch.setattr("app.modules.identity.email_providers.httpx.post", _fail_post)
    r_fail = client.post(
        "/auth/email/request",
        json={"email": "other@nepalcable.com", "purpose": "signup"},
    )
    assert r_fail.status_code == 502

    # Unconfigured dev provider in prod fails loud (503) instead of pretending 202
    monkeypatch.setattr(settings, "env", "prod")
    monkeypatch.setattr(settings, "email_otp_provider", "dev")
    r_unconf = client.post(
        "/auth/email/request",
        json={"email": "unconfigured@nepalcable.com", "purpose": "signup"},
    )
    assert r_unconf.status_code == 503


def test_failed_brevo_delivery_preserves_hourly_retry_quota(client, fixed_otp, monkeypatch, owner_conn):
    def _fail_post(url, *, headers, json, timeout):
        raise httpx.ConnectError("brevo unreachable")

    monkeypatch.setattr(settings, "email_otp_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test-secret-001")
    monkeypatch.setattr(settings, "brevo_sender_email", "verify@himagiri.np")
    monkeypatch.setattr("app.modules.identity.email_providers.httpx.post", _fail_post)

    for _ in range(3):
        r = client.post(
            "/auth/email/request",
            json={"email": "retry@nepalcable.com", "purpose": "signup"},
        )
        assert r.status_code == 502

    # Rolled back failed deliveries -> zero orphan OTP rows & quota intact
    cnt = owner_conn.execute(
        text("SELECT count(*) FROM email_otp_codes WHERE email = 'retry@nepalcable.com'")
    ).scalar()
    assert cnt == 0


def test_brevo_smtp_provider_fallback_uses_starttls(client, fixed_otp, monkeypatch):
    sent: list[dict] = []

    class _FakeSmtp:
        def __init__(self, host, port, timeout=10):
            sent.append({"host": host, "port": port, "timeout": timeout})

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self):
            sent[-1]["starttls"] = True

        def login(self, user, password):
            sent[-1]["login"] = (user, password)

        def send_message(self, msg):
            sent[-1]["subject"] = msg["Subject"]
            sent[-1]["from"] = msg["From"]
            sent[-1]["to"] = msg["To"]
            sent[-1]["payload"] = msg.as_string()

    monkeypatch.setattr(settings, "email_otp_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(settings, "brevo_smtp_login", "ba0a74001@smtp-brevo.com")
    monkeypatch.setattr(settings, "brevo_smtp_key", "xsmtpsib-secret-key")
    monkeypatch.setattr(settings, "brevo_sender_email", "bajrangshroff10@gmail.com")
    monkeypatch.setattr(settings, "brevo_sender_name", "Namaste Infosys")
    monkeypatch.setattr("app.modules.identity.email_providers.smtplib.SMTP", _FakeSmtp)

    r = client.post(
        "/auth/email/request",
        json={"email": "Smtp.Test@NepalCable.com", "purpose": "signup"},
    )
    assert r.status_code == 202, r.text
    assert len(sent) == 1
    assert sent[0]["host"] == "smtp-relay.brevo.com"
    assert sent[0]["port"] == 587
    assert sent[0]["starttls"] is True
    assert sent[0]["login"] == ("ba0a74001@smtp-brevo.com", "xsmtpsib-secret-key")
    assert "bajrangshroff10@gmail.com" in sent[0]["from"]
    assert sent[0]["to"] == "smtp.test@nepalcable.com"
    assert "123456" in sent[0]["subject"]
    assert "123456" in sent[0]["payload"]


def test_email_otp_rate_limit_attempt_cap_and_single_use_token(client, monkeypatch):
    codes = iter(["111222", "222333", "333444", "444555", "555666", "666777"])
    monkeypatch.setattr("app.modules.identity.auth.generate_otp", lambda: next(codes))

    for idx in range(5):
        r = client.post("/auth/email/request", json={"email": "rate@example.np", "purpose": "signup"})
        assert r.status_code == 202, f"attempt {idx}: {r.text}"

    limited = client.post("/auth/email/request", json={"email": "rate@example.np", "purpose": "signup"})
    assert limited.status_code == 429

    # Attempt cap on latest active OTP ("555666"): N wrong guesses lock it out
    for _ in range(settings.otp_max_verify_attempts):
        bad = client.post(
            "/auth/email/verify-token",
            json={"email": "rate@example.np", "code": "000000", "purpose": "signup"},
        )
        assert bad.status_code == 401

    locked_out = client.post(
        "/auth/email/verify-token",
        json={"email": "rate@example.np", "code": "555666", "purpose": "signup"},
    )
    assert locked_out.status_code == 401

    # Fresh address verifies cleanly and token is strictly single-use
    monkeypatch.setattr("app.modules.identity.auth.generate_otp", lambda: "789012")
    assert client.post("/auth/email/request", json={"email": "single@example.np", "purpose": "signup"}).status_code == 202
    tok_resp = client.post(
        "/auth/email/verify-token",
        json={"email": "single@example.np", "code": "789012", "purpose": "signup"},
    )
    assert tok_resp.status_code == 200
    email_tok = tok_resp.json()["email_verification_token"]

    # Phone OTP for signup
    assert client.post("/auth/otp/request", json={"phone": "9841008801", "purpose": "signup"}).status_code == 202
    phone_tok = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008801", "code": "789012", "purpose": "signup"},
    ).json()["otp_verification_token"]

    s1 = client.post(
        "/auth/signup",
        json={
            "phone": "9841008801",
            "otp_verification_token": phone_tok,
            "email": "single@example.np",
            "email_verification_token": email_tok,
            "password": "StrongPass#2082",
            "business_name": "Single Use Traders",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-single-use-1"},
    )
    assert s1.status_code == 201, s1.text

    # Reusing the same email verification token for another phone fails
    assert client.post("/auth/otp/request", json={"phone": "9841008802", "purpose": "signup"}).status_code == 202
    phone_tok2 = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008802", "code": "789012", "purpose": "signup"},
    ).json()["otp_verification_token"]
    replay = client.post(
        "/auth/signup",
        json={
            "phone": "9841008802",
            "otp_verification_token": phone_tok2,
            "email": "single@example.np",
            "email_verification_token": email_tok,
            "password": "StrongPass#2082",
            "business_name": "Replay Traders",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-single-use-2"},
    )
    assert replay.status_code == 401


def test_signup_with_email_requires_proof_persists_lowercase_and_blocks_duplicates(
    client, fixed_otp, owner_conn
):
    assert client.post("/auth/otp/request", json={"phone": "9841008811", "purpose": "signup"}).status_code == 202
    phone_tok = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008811", "code": "123456", "purpose": "signup"},
    ).json()["otp_verification_token"]

    # Unverified email rejected at schema validation
    no_proof = client.post(
        "/auth/signup",
        json={
            "phone": "9841008811",
            "otp_verification_token": phone_tok,
            "email": "Owner@NepalCable.COM",
            "password": "StrongPass#2082",
            "business_name": "Nepal Cable Store",
            "role": "buyer",
        },
    )
    assert no_proof.status_code == 422

    # Wrong email verification token rejected
    bad_tok = client.post(
        "/auth/signup",
        json={
            "phone": "9841008811",
            "otp_verification_token": phone_tok,
            "email": "Owner@NepalCable.COM",
            "email_verification_token": "forged-token",
            "password": "StrongPass#2082",
            "business_name": "Nepal Cable Store",
            "role": "buyer",
        },
    )
    assert bad_tok.status_code == 401

    # Verify mixed-case email -> succeeds, stores lowercase + email_verified_at
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "  Owner@NepalCable.COM ", "purpose": "signup"},
        ).status_code
        == 202
    )
    email_tok = client.post(
        "/auth/email/verify-token",
        json={"email": "Owner@NepalCable.COM", "code": "123456", "purpose": "signup"},
    ).json()["email_verification_token"]

    ok = client.post(
        "/auth/signup",
        json={
            "phone": "9841008811",
            "otp_verification_token": phone_tok,
            "email": "Owner@NepalCable.COM",
            "email_verification_token": email_tok,
            "password": "StrongPass#2082",
            "business_name": "Nepal Cable Store",
            "full_name": "Ramesh Adhikari",
            "role": "buyer",
            "trade_hub_slug": "birgunj",
        },
        headers={"Idempotency-Key": "signup-email-ok"},
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["user"]["email"] == "owner@nepalcable.com"
    assert body["user"]["email_verified_at"] is not None

    row = owner_conn.execute(
        text("SELECT email, email_verified_at FROM users WHERE id = :id"),
        {"id": body["user"]["id"]},
    ).fetchone()
    assert row is not None and row[0] == "owner@nepalcable.com" and row[1] is not None

    # Password login & privacy export both include verified email
    pw_login = client.post(
        "/auth/login/password",
        json={"phone": "9841008811", "password": "StrongPass#2082"},
    )
    assert pw_login.status_code == 200
    assert pw_login.json()["user"]["email"] == "owner@nepalcable.com"
    assert pw_login.json()["user"]["email_verified_at"] is not None

    exp = client.get("/account/privacy/export", headers={"Authorization": f"Bearer {body['token']}"})
    assert exp.status_code == 200
    assert exp.json()["user"]["email"] == "owner@nepalcable.com"
    assert exp.json()["user"]["email_verified_at"] is not None

    # Case-insensitive duplicate email blocked on second signup
    assert client.post("/auth/otp/request", json={"phone": "9841008812", "purpose": "signup"}).status_code == 202
    phone_tok2 = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008812", "code": "123456", "purpose": "signup"},
    ).json()["otp_verification_token"]
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "OWNER@nepalcable.com", "purpose": "signup"},
        ).status_code
        == 202
    )
    email_tok2 = client.post(
        "/auth/email/verify-token",
        json={"email": "OWNER@nepalcable.com", "code": "123456", "purpose": "signup"},
    ).json()["email_verification_token"]
    dup = client.post(
        "/auth/signup",
        json={
            "phone": "9841008812",
            "otp_verification_token": phone_tok2,
            "email": "OWNER@nepalcable.com",
            "email_verification_token": email_tok2,
            "password": "StrongPass#2082",
            "business_name": "Duplicate Email Shop",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-email-dup"},
    )
    assert dup.status_code == 409


def test_existing_user_can_verify_email_from_dashboard_and_blocks_conflicts(client, fixed_otp):
    # Phone-only signup (backward compatibility)
    assert client.post("/auth/otp/request", json={"phone": "9841008821", "purpose": "signup"}).status_code == 202
    p1 = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008821", "code": "123456", "purpose": "signup"},
    ).json()["otp_verification_token"]
    u1 = client.post(
        "/auth/signup",
        json={
            "phone": "9841008821",
            "otp_verification_token": p1,
            "password": "StrongPass#2082",
            "business_name": "Phone Only Hardware",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-phone-only"},
    )
    assert u1.status_code == 201
    assert u1.json()["user"]["email"] is None
    tok1 = u1.json()["token"]

    # Unauthenticated verify blocked
    assert (
        client.post("/auth/email/verify", json={"email": "desk@hardware.np", "code": "123456"}).status_code
        == 401
    )

    # Verify post-signup with purpose=verify_email
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "Desk@Hardware.np", "purpose": "verify_email"},
        ).status_code
        == 202
    )
    v = client.post(
        "/auth/email/verify",
        json={"email": "Desk@Hardware.np", "code": "123456"},
        headers={"Authorization": f"Bearer {tok1}"},
    )
    assert v.status_code == 200, v.text
    assert v.json()["email"] == "desk@hardware.np"
    assert v.json()["email_verified_at"] is not None

    # Another user claiming the already-verified email gets 409
    assert client.post("/auth/otp/request", json={"phone": "9841008822", "purpose": "signup"}).status_code == 202
    p2 = client.post(
        "/auth/otp/verify-token",
        json={"phone": "9841008822", "code": "123456", "purpose": "signup"},
    ).json()["otp_verification_token"]
    tok2 = client.post(
        "/auth/signup",
        json={
            "phone": "9841008822",
            "otp_verification_token": p2,
            "password": "StrongPass#2082",
            "business_name": "Conflict Hardware",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-phone-only-2"},
    ).json()["token"]
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "desk@hardware.np", "purpose": "verify_email"},
        ).status_code
        == 202
    )
    conflict = client.post(
        "/auth/email/verify",
        json={"email": "desk@hardware.np", "code": "123456"},
        headers={"Authorization": f"Bearer {tok2}"},
    )
    assert conflict.status_code == 409


def test_mail_verified_signup_makes_phone_otp_optional(client, fixed_otp):
    # Unverified signup without either phone OTP or email proof -> 422
    no_proof = client.post(
        "/auth/signup",
        json={
            "phone": "9841009901",
            "password": "StrongPass#2082",
            "business_name": "Unverified Traders",
            "role": "buyer",
        },
    )
    assert no_proof.status_code == 422

    # Mail verified ONLY (zero /auth/otp/request calls for phone) -> 201 Created!
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "mailonly@himagiri.np", "purpose": "signup"},
        ).status_code
        == 202
    )
    email_tok = client.post(
        "/auth/email/verify-token",
        json={"email": "mailonly@himagiri.np", "code": "123456", "purpose": "signup"},
    ).json()["email_verification_token"]

    ok = client.post(
        "/auth/signup",
        json={
            "phone": "9841009901",
            "email": "mailonly@himagiri.np",
            "email_verification_token": email_tok,
            "password": "StrongPass#2082",
            "business_name": "Mail First Hardware",
            "full_name": "Hari Maya",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-mail-only-1"},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["user"]["email"] == "mailonly@himagiri.np"
    assert ok.json()["user"]["email_verified_at"] is not None

    # Password login with the phone number works immediately
    login = client.post(
        "/auth/login/password",
        json={"phone": "9841009901", "password": "StrongPass#2082"},
    )
    assert login.status_code == 200

    # Existing phone cannot be overwritten even with a new verified email
    assert (
        client.post(
            "/auth/email/request",
            json={"email": "attacker@himagiri.np", "purpose": "signup"},
        ).status_code
        == 202
    )
    atk_tok = client.post(
        "/auth/email/verify-token",
        json={"email": "attacker@himagiri.np", "code": "123456", "purpose": "signup"},
    ).json()["email_verification_token"]
    dup_phone = client.post(
        "/auth/signup",
        json={
            "phone": "9841009901",
            "email": "attacker@himagiri.np",
            "email_verification_token": atk_tok,
            "password": "StrongPass#2082",
            "business_name": "Hijack Shop",
            "role": "buyer",
        },
        headers={"Idempotency-Key": "signup-mail-only-dup-phone"},
    )
    assert dup_phone.status_code == 409


def test_verified_email_password_login_lockout_and_migration_0013(client, fixed_otp, owner_conn):
    from app.modules.identity.auth import hash_password

    # Seed verified email user + unverified email user via owner SQL
    pw_hash = hash_password("SuperAdmin#2082")
    owner_conn.execute(
        text(
            "INSERT INTO users (tenant_id, phone, full_name, role, password_hash, email, email_verified_at, created_at) "
            "VALUES (NULL, '9800000088', 'Ops Root', 'platform_admin', :h, 'Root.Ops@Himagiri.np', now(), now()), "
            "(NULL, '9800000089', 'Unverified Ops', 'platform_admin', :h, 'unverified@himagiri.np', NULL, now())"
        ),
        {"h": pw_hash},
    )
    owner_conn.commit()

    # Empty identifier rejected cleanly (422)
    assert client.post("/auth/login/password", json={"password": "SuperAdmin#2082"}).status_code == 422

    # Unverified email cannot sign in with password (401)
    unver = client.post(
        "/auth/login/password",
        json={"email": "unverified@himagiri.np", "password": "SuperAdmin#2082"},
    )
    assert unver.status_code == 401
    assert unver.json()["detail"] == "invalid email or password"

    # Verified email works case-insensitively with `email` field OR `phone` field
    ok1 = client.post(
        "/auth/login/password",
        json={"email": "root.ops@himagiri.np", "password": "SuperAdmin#2082"},
    )
    assert ok1.status_code == 200, ok1.text
    assert ok1.json()["user"]["role"] == "platform_admin"
    assert ok1.json()["user"]["email"] == "Root.Ops@Himagiri.np"

    ok2 = client.post(
        "/auth/login/password",
        json={"phone": "ROOT.OPS@himagiri.np", "password": "SuperAdmin#2082"},
    )
    assert ok2.status_code == 200

    # Email password brute-force lockout (5 attempts -> 429) + zero account enumeration
    for i in range(4):
        bad_reg = client.post("/auth/login/password", json={"email": "root.ops@himagiri.np", "password": f"bad-{i}"})
        bad_unreg = client.post("/auth/login/password", json={"email": "nobody@himagiri.np", "password": f"bad-{i}"})
        assert bad_reg.status_code == 401
        assert bad_unreg.status_code == 401
        assert bad_reg.json()["detail"] == bad_unreg.json()["detail"] == "invalid email or password"

    locked = client.post("/auth/login/password", json={"email": "root.ops@himagiri.np", "password": "bad-5"})
    assert locked.status_code == 429
    assert (
        client.post(
            "/auth/login/password",
            json={"email": "root.ops@himagiri.np", "password": "SuperAdmin#2082"},
        ).status_code
        == 429
    )


def test_email_otp_login_and_password_reset_with_migration_0014(client, fixed_otp, owner_conn):
    from app.modules.identity.auth import hash_password

    owner_conn.execute(
        text(
            "INSERT INTO users (tenant_id, phone, full_name, role, password_hash, email, email_verified_at, created_at) "
            "VALUES (NULL, '9800000077', 'Email OTP Admin', 'platform_admin', :h, 'otp.admin@himagiri.np', now(), now()), "
            "(NULL, '9800000078', 'Unverified OTP User', 'platform_admin', :h, 'unver.otp@himagiri.np', NULL, now())"
        ),
        {"h": hash_password("OldPass#2082")},
    )
    owner_conn.commit()

    # Unknown or unverified email returns 202 generically (zero enumeration) and fails 401 at verify
    assert client.post("/auth/email/request", json={"email": "nobody@himagiri.np", "purpose": "login"}).status_code == 202
    assert client.post("/auth/email/request", json={"email": "unver.otp@himagiri.np", "purpose": "login"}).status_code == 202
    assert (
        owner_conn.execute(
            text("SELECT count(*) FROM email_otp_codes WHERE email IN ('nobody@himagiri.np', 'unver.otp@himagiri.np')")
        ).scalar()
        == 0
    )
    assert client.post("/auth/email/login", json={"email": "nobody@himagiri.np", "code": "123456"}).status_code == 401
    assert client.post("/auth/email/login", json={"email": "unver.otp@himagiri.np", "code": "123456"}).status_code == 401

    # Verified user requests Email OTP login -> wrong code 401 -> right code 200
    assert client.post("/auth/email/request", json={"email": "OTP.Admin@himagiri.np", "purpose": "login"}).status_code == 202
    assert client.post("/auth/email/login", json={"email": "otp.admin@himagiri.np", "code": "000000"}).status_code == 401
    login_res = client.post("/auth/email/login", json={"email": "otp.admin@himagiri.np", "code": "123456"})
    assert login_res.status_code == 200, login_res.text
    old_tok = login_res.json()["token"]
    assert login_res.json()["user"]["role"] == "platform_admin"

    # Single-use: replay fails 401
    assert client.post("/auth/email/login", json={"email": "otp.admin@himagiri.np", "code": "123456"}).status_code == 401

    # Forgot password via verified email -> revokes old_tok + clears lockout
    assert client.post("/auth/password/forgot", json={"email": "otp.admin@himagiri.np"}).status_code == 202
    reset_tok = client.post(
        "/auth/email/verify-token",
        json={"email": "otp.admin@himagiri.np", "code": "123456", "purpose": "password_reset"},
    ).json()["email_verification_token"]
    rst = client.post(
        "/auth/password/reset",
        json={
            "email": "otp.admin@himagiri.np",
            "email_verification_token": reset_tok,
            "new_password": "ResetPass#2083",
        },
    )
    assert rst.status_code == 200, rst.text
    assert client.get("/platform/tenants", headers={"Authorization": f"Bearer {old_tok}"}).status_code == 401
    assert (
        client.post(
            "/auth/login/password",
            json={"email": "otp.admin@himagiri.np", "password": "ResetPass#2083"},
        ).status_code
        == 200
    )


def test_migration_0014_roundtrip_on_isolated_db():
    owner_url = os.environ["HIMAGIRI_DB_OWNER_URL"]
    base_url = owner_url.rsplit("/", 1)[0]
    migr_db = "himagiri_migr_0014"
    admin_eng = create_engine(f"{base_url}/postgres", isolation_level="AUTOCOMMIT")
    with admin_eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        c.execute(text(f"CREATE DATABASE {migr_db}"))
    try:
        env = {**os.environ, "HIMAGIRI_DB_OWNER_URL": f"{base_url}/{migr_db}"}
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0014_email_login_otp"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0013_login_by_email"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0014_email_login_otp"], cwd=BACKEND, check=True, env=env)
    finally:
        with admin_eng.connect() as c:
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": migr_db},
            )
            c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        admin_eng.dispose()


def test_migration_0013_roundtrip_on_isolated_db():
    owner_url = os.environ["HIMAGIRI_DB_OWNER_URL"]
    base_url = owner_url.rsplit("/", 1)[0]
    migr_db = "himagiri_migr_0013"
    admin_eng = create_engine(f"{base_url}/postgres", isolation_level="AUTOCOMMIT")
    with admin_eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        c.execute(text(f"CREATE DATABASE {migr_db}"))
    try:
        env = {**os.environ, "HIMAGIRI_DB_OWNER_URL": f"{base_url}/{migr_db}"}
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0013_login_by_email"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0012_db_object_storage"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0013_login_by_email"], cwd=BACKEND, check=True, env=env)
    finally:
        with admin_eng.connect() as c:
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": migr_db},
            )
            c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        admin_eng.dispose()


def test_migration_0011_roundtrip_on_isolated_db():
    owner_url = os.environ["HIMAGIRI_DB_OWNER_URL"]
    base_url = owner_url.rsplit("/", 1)[0]
    migr_db = "himagiri_migr_0011"
    admin_eng = create_engine(f"{base_url}/postgres", isolation_level="AUTOCOMMIT")
    with admin_eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        c.execute(text(f"CREATE DATABASE {migr_db}"))
    try:
        env = {**os.environ, "HIMAGIRI_DB_OWNER_URL": f"{base_url}/{migr_db}"}
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0011_brevo_email"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0010_market_ready_b2b"], cwd=BACKEND, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0011_brevo_email"], cwd=BACKEND, check=True, env=env)
    finally:
        with admin_eng.connect() as c:
            c.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": migr_db},
            )
            c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        admin_eng.dispose()
