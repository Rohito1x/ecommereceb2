from pydantic_settings import BaseSettings

DEV_OTP_SECRET = "dev-only-otp-secret-change-in-production"


class Settings(BaseSettings):
    """Runtime settings. The app must connect as the non-superuser role
    (himagiri_app) so RLS is always in effect.

    The default DB is `himagiri_dev` — the legacy `himagiri` database in the
    local cluster is out of scope and must never be touched by accident."""

    database_url: str = (
        "postgresql+psycopg://himagiri_app:himagiri_app@127.0.0.1:5432/himagiri_dev"
    )
    session_days: int = 30
    otp_expire_minutes: int = 5
    otp_hourly_limit: int = 5
    otp_max_verify_attempts: int = 5
    # shortcut: dev-only default; startup refuses prod while this is unchanged
    otp_secret: str = DEV_OTP_SECRET
    # OTP delivery channel: dev (console/stub) | sparrow (live SMS) | whatsapp
    otp_provider: str = "dev"
    sparrow_sms_token: str = ""
    sparrow_sms_from: str = ""
    # Email OTP delivery channel via Brevo transactional API/SMTP: dev | brevo
    email_otp_provider: str = "dev"
    brevo_api_key: str = ""
    brevo_smtp_login: str = ""
    brevo_smtp_key: str = ""
    brevo_smtp_host: str = "smtp-relay.brevo.com"
    brevo_smtp_port: int = 587
    brevo_sender_email: str = ""
    brevo_sender_name: str = "Himagiri B2B"
    # outbox worker (Postgres-only, no Redis/Kafka/Celery)
    outbox_batch: int = 20
    outbox_max_attempts: int = 5
    outbox_poll_seconds: float = 5.0
    # immutable document storage (M4): local write-once FS, S3-compatible, or PostgreSQL db
    storage_backend: str = "local"  # 'local' | 's3' | 'db'
    storage_local_root: str = "./var/object_store"
    s3_endpoint: str = ""  # e.g. https://minio.example.com.np
    s3_bucket: str = "himagiri"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    max_upload_bytes: int = 10 * 1024 * 1024
    pod_otp_hourly_limit: int = 3
    # frontend / demo env: "dev" | "staging" | "prod" — gates dev affordances only
    env: str = "dev"
    # OFF by default: when true (dev only) the plaintext OTP is printed to the
    # server console for local login/demo. It is NEVER put in an HTTP response.
    dev_log_otp: bool = False
    # optional dev-only OTP log FILE for headless E2E (same double gate as the
    # console log; empty = disabled; the code is still NEVER in an HTTP response)
    dev_otp_log_file: str = ""
    # browser origins allowed by CORS (comma-separated) + WhatsApp Cloud API
    cors_origins: str = "http://localhost:3000"
    # shortcut: dev defaults — set real values via env in production
    whatsapp_verify_token: str = "dev-verify-token"
    whatsapp_app_secret: str = "dev-app-secret"
    whatsapp_phone_number_id: str = ""  # empty → DevWhatsAppSender stub
    whatsapp_access_token: str = ""
    # Nepal PSP gateway adapters (empty -> sandbox/stub mode)
    fonepay_merchant_code: str = ""
    fonepay_secret_key: str = ""
    esewa_product_code: str = ""
    esewa_secret_key: str = ""
    # Auth lockout & search rate-limiting
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15
    market_search_rpm: int = 60

    model_config = {"env_prefix": "HIMAGIRI_"}


settings = Settings()


def validate_startup_settings() -> None:
    """Fail fast on unsafe/misconfigured production deployments."""
    if settings.otp_provider not in ("dev", "sparrow", "whatsapp"):
        raise RuntimeError(
            f"HIMAGIRI_OTP_PROVIDER must be dev|sparrow|whatsapp, got {settings.otp_provider!r}"
        )
    if settings.otp_provider == "sparrow" and not (
        settings.sparrow_sms_token and settings.sparrow_sms_from
    ):
        raise RuntimeError(
            "HIMAGIRI_OTP_PROVIDER=sparrow requires HIMAGIRI_SPARROW_SMS_TOKEN and "
            "HIMAGIRI_SPARROW_SMS_FROM"
        )
    if settings.otp_provider == "whatsapp" and not settings.whatsapp_access_token:
        raise RuntimeError(
            "HIMAGIRI_OTP_PROVIDER=whatsapp requires HIMAGIRI_WHATSAPP_ACCESS_TOKEN"
        )
    if settings.storage_backend not in ("local", "s3", "db"):
        raise RuntimeError(
            f"HIMAGIRI_STORAGE_BACKEND must be local|s3|db, got {settings.storage_backend!r}"
        )
    if settings.email_otp_provider not in ("dev", "brevo"):
        raise RuntimeError(
            f"HIMAGIRI_EMAIL_OTP_PROVIDER must be dev|brevo, got {settings.email_otp_provider!r}"
        )
    if settings.email_otp_provider == "brevo" and not (
        settings.brevo_sender_email
        and (
            settings.brevo_api_key
            or (settings.brevo_smtp_login and settings.brevo_smtp_key)
        )
    ):
        raise RuntimeError(
            "HIMAGIRI_EMAIL_OTP_PROVIDER=brevo requires HIMAGIRI_BREVO_SENDER_EMAIL and either "
            "HIMAGIRI_BREVO_API_KEY or (HIMAGIRI_BREVO_SMTP_LOGIN + HIMAGIRI_BREVO_SMTP_KEY)"
        )
    if settings.env == "prod":
        if (
            not settings.otp_secret.strip()
            or settings.otp_secret == DEV_OTP_SECRET
            or settings.otp_secret.strip().startswith("change-me")
        ):
            raise RuntimeError(
                "refusing to start: HIMAGIRI_ENV=prod with the dev default HIMAGIRI_OTP_SECRET — "
                "set a real secret"
            )
        origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
        if not origins or "*" in origins:
            raise RuntimeError("refusing to start: wildcard '*' CORS origin in prod")
        for field_name, val in (
            ("HIMAGIRI_WHATSAPP_APP_SECRET", settings.whatsapp_app_secret),
            ("HIMAGIRI_WHATSAPP_VERIFY_TOKEN", settings.whatsapp_verify_token),
            ("HIMAGIRI_FONEPAY_SECRET_KEY", settings.fonepay_secret_key),
            ("HIMAGIRI_ESEWA_SECRET_KEY", settings.esewa_secret_key),
            ("HIMAGIRI_S3_SECRET_ACCESS_KEY", settings.s3_secret_access_key),
            ("HIMAGIRI_BREVO_API_KEY", settings.brevo_api_key),
            ("HIMAGIRI_BREVO_SMTP_KEY", settings.brevo_smtp_key),
        ):
            if val.strip().startswith("change-me"):
                raise RuntimeError(
                    f"refusing to start: placeholder value set for {field_name} in prod"
                )
        if settings.whatsapp_phone_number_id and settings.whatsapp_app_secret == "dev-app-secret":
            raise RuntimeError(
                "refusing to start: default dev HIMAGIRI_WHATSAPP_APP_SECRET with live WhatsApp configured"
            )
