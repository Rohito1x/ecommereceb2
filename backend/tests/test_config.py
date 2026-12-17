"""The legacy `himagiri` database is out of scope — no default may point at it."""

from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_default_database_url_is_not_the_legacy_himagiri_db(monkeypatch):
    from app.core.config import Settings

    monkeypatch.delenv("HIMAGIRI_DATABASE_URL", raising=False)
    assert Settings().database_url.endswith("/himagiri_dev")


def test_cors_allows_the_default_frontend_origin():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        r = c.options(
            "/auth/otp/request",
            headers={"Origin": "http://localhost:3000",
                     "Access-Control-Request-Method": "POST"},
        )
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_root_home_route_returns_service_metadata():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        r = c.get("/")
    assert r.status_code == 200
    assert r.json() == {
        "service": "Himagiri API",
        "status": "ok",
        "health": "/health",
        "home": "/market/home",
    }


def test_alembic_ini_fallback_url_is_not_the_legacy_himagiri_db():
    url = next(
        line
        for line in (BACKEND / "alembic.ini").read_text().splitlines()
        if line.startswith("sqlalchemy.url")
    )
    assert url.endswith("/himagiri_dev")


def test_prod_refuses_the_dev_default_otp_secret(monkeypatch):
    import pytest

    from app.core.config import DEV_OTP_SECRET, settings, validate_startup_settings

    monkeypatch.setattr(settings, "env", "prod")
    monkeypatch.setattr(settings, "otp_secret", DEV_OTP_SECRET)
    with pytest.raises(RuntimeError, match="dev default HIMAGIRI_OTP_SECRET"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "otp_secret", "a-real-production-secret")
    validate_startup_settings()  # a real secret passes


def test_otp_provider_must_be_known_and_configured(monkeypatch):
    import pytest

    from app.core.config import settings, validate_startup_settings

    monkeypatch.setattr(settings, "otp_provider", "carrier-pigeon")
    with pytest.raises(RuntimeError, match="dev\\|sparrow\\|whatsapp"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "otp_provider", "sparrow")
    monkeypatch.setattr(settings, "sparrow_sms_token", "")
    monkeypatch.setattr(settings, "sparrow_sms_from", "")
    with pytest.raises(RuntimeError, match="SPARROW_SMS_TOKEN"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "otp_provider", "whatsapp")
    monkeypatch.setattr(settings, "whatsapp_access_token", "")
    with pytest.raises(RuntimeError, match="WHATSAPP_ACCESS_TOKEN"):
        validate_startup_settings()


def test_email_otp_provider_validation_and_prod_placeholder_rejection(monkeypatch):
    import pytest

    from app.core.config import settings, validate_startup_settings

    monkeypatch.setattr(settings, "email_otp_provider", "carrier-pigeon")
    with pytest.raises(RuntimeError, match="dev\\|brevo"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "email_otp_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(settings, "brevo_smtp_login", "")
    monkeypatch.setattr(settings, "brevo_smtp_key", "")
    monkeypatch.setattr(settings, "brevo_sender_email", "")
    with pytest.raises(RuntimeError, match="HIMAGIRI_BREVO_API_KEY"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "brevo_sender_email", "noreply@himagiri.np")
    monkeypatch.setattr(settings, "brevo_smtp_login", "ba0a74001@smtp-brevo.com")
    monkeypatch.setattr(settings, "brevo_smtp_key", "xsmtpsib-test-key")
    validate_startup_settings()
    monkeypatch.setattr(settings, "brevo_smtp_login", "")
    monkeypatch.setattr(settings, "brevo_smtp_key", "")

    monkeypatch.setattr(settings, "brevo_api_key", "change-me-brevo")
    monkeypatch.setattr(settings, "env", "prod")
    monkeypatch.setattr(settings, "otp_secret", "a-real-production-secret")
    monkeypatch.setattr(settings, "cors_origins", "https://ecommereceb2.vercel.app")
    with pytest.raises(RuntimeError, match="HIMAGIRI_BREVO_API_KEY"):
        validate_startup_settings()

    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-real-key-123")
    validate_startup_settings()

    monkeypatch.setattr(settings, "storage_backend", "ftp")
    with pytest.raises(RuntimeError, match="local\\|s3\\|db"):
        validate_startup_settings()
    monkeypatch.setattr(settings, "storage_backend", "db")
    validate_startup_settings()
