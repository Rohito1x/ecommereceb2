"""Phone-OTP auth + request tenant context + authorization guards.

Platform admin (role='platform_admin', tenant_id NULL) is the only creator of
tenants; there is no self-signup (founder-led onboarding, business model §15).
"""

import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Depends, Header, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, set_admin_guc, set_tenant_guc
from app.core.timeutil import utcnow
from app.modules.identity.models import (
    AuthLoginAttempt,
    EmailOtpCode,
    EmailVerificationToken,
    OtpCode,
    PurposeToken,
    SellerContract,
    SessionToken,
    Tenant,
)
from app.modules.identity.passwords import hash_password, verify_password

logger = logging.getLogger(__name__)


def log_dev_otp(phone: str, purpose: str, code: str) -> None:
    """Dev-only console aid: prints the code so a local demo can log in
    without an SMS gateway. Double-gated (env == 'dev' AND explicit opt-in)
    and strictly console/file-only — the code never enters an HTTP response.
    The optional file sink exists for headless E2E (Playwright cannot read a
    console); leave HIMAGIRI_DEV_OTP_LOG_FILE unset everywhere else."""
    if settings.env == "dev" and settings.dev_log_otp:
        logger.warning("DEV ONLY — OTP for %s (%s): %s", phone, purpose, code)
        if settings.dev_otp_log_file:
            path = Path(settings.dev_otp_log_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(f"{utcnow().isoformat()} {phone} {purpose} {code}\n")


def generate_otp() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def deliver_otp(phone: str, code: str, purpose: str) -> None:
    """Hand the code to the configured gateway. A gateway failure is a 502 —
    the stored code stays valid and the user can retry (rate limits apply)."""
    from app.modules.identity.otp_providers import get_otp_provider

    try:
        get_otp_provider().send_otp(phone, code, purpose)
    except Exception:
        logger.exception("OTP delivery failed (%s)", purpose)
        raise HTTPException(status_code=502, detail="otp delivery failed, try again") from None


def hash_otp(phone: str, code: str) -> str:
    # Keyed HMAC, not bare sha256(phone:code): the secret stops offline
    # rainbow-table lookups over the 10^6 code space if otp_codes leaks.
    return hmac.new(
        settings.otp_secret.encode(), f"{phone}:{code}".encode(), hashlib.sha256
    ).hexdigest()


@dataclass
class UserContext:
    user_id: int
    tenant_id: int | None
    phone: str
    full_name: str
    role: str
    email: str | None = None
    email_verified_at: datetime | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "platform_admin"


def log_dev_email_otp(email: str, purpose: str, code: str) -> None:
    if settings.env == "dev" and settings.dev_log_otp:
        logger.warning("DEV ONLY — EMAIL OTP for %s (%s): %s", email, purpose, code)
        if settings.dev_otp_log_file:
            path = Path(settings.dev_otp_log_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(f"{utcnow().isoformat()} {email} {purpose} {code}\n")


def hash_email_otp(email: str, code: str) -> str:
    return hmac.new(
        settings.otp_secret.encode(), f"email:{email}:{code}".encode(), hashlib.sha256
    ).hexdigest()


def deliver_email_otp(email: str, code: str, purpose: str) -> None:
    import httpx

    from app.modules.identity.email_providers import get_email_otp_provider

    try:
        get_email_otp_provider().send_email_otp(email, code, purpose)
    except httpx.HTTPStatusError as exc:
        logger.error(
            "Email OTP provider rejected request (%s): status=%s body=%s",
            purpose,
            exc.response.status_code,
            exc.response.text[:300],
        )
        raise HTTPException(
            status_code=502, detail="email verification delivery failed, try again"
        ) from None
    except Exception:
        logger.exception("Email OTP delivery failed (%s)", purpose)
        raise HTTPException(
            status_code=502, detail="email verification delivery failed, try again"
        ) from None


def issue_email_otp(db: Session, email: str, purpose: str = "signup") -> None:
    if purpose not in ("login", "signup", "verify_email", "password_reset"):
        raise HTTPException(status_code=422, detail="invalid email verification purpose")
    if settings.env == "prod" and settings.email_otp_provider == "dev":
        raise HTTPException(
            status_code=503,
            detail="live email verification provider (brevo) is not configured yet",
        )
    norm_email = email.strip().lower()
    db.execute(
        text(
            "DELETE FROM email_otp_codes WHERE expires_at <= now() "
            "AND created_at <= now() - interval '1 hour'"
        )
    )
    db.execute(text("DELETE FROM email_verification_tokens WHERE expires_at <= now()"))
    recent = db.scalar(
        select(func.count()).select_from(EmailOtpCode).where(
            EmailOtpCode.email == norm_email,
            EmailOtpCode.created_at > utcnow() - timedelta(hours=1),
        )
    )
    if recent >= settings.otp_hourly_limit:
        raise HTTPException(status_code=429, detail="email verification rate limit exceeded, try later")
    if purpose in ("login", "password_reset"):
        registered = db.execute(
            text("SELECT id FROM find_user_auth_by_email(:e)"),
            {"e": norm_email},
        ).fetchone()
        if registered is None:
            return
    code = generate_otp()
    db.add(
        EmailOtpCode(
            email=norm_email,
            code_hash=hash_email_otp(norm_email, code),
            purpose=purpose,
            expires_at=utcnow() + timedelta(minutes=settings.otp_expire_minutes),
            created_at=utcnow(),
        )
    )
    db.flush()
    try:
        deliver_email_otp(norm_email, code, purpose)
    except Exception:
        db.rollback()
        raise
    db.commit()
    log_dev_email_otp(norm_email, purpose, code)


def _consume_matching_email_otp(db: Session, email: str, code: str, purpose: str) -> None:
    norm_email = email.strip().lower()
    otp = db.scalar(
        select(EmailOtpCode)
        .where(
            EmailOtpCode.email == norm_email,
            EmailOtpCode.purpose == purpose,
            EmailOtpCode.consumed_at.is_(None),
            EmailOtpCode.expires_at > utcnow(),
        )
        .order_by(EmailOtpCode.id.desc())
    )
    if otp is None or not hmac.compare_digest(otp.code_hash, hash_email_otp(norm_email, code)):
        if otp is not None:
            db.execute(
                text(
                    "UPDATE email_otp_codes SET verify_attempts = verify_attempts + 1, "
                    "consumed_at = CASE WHEN verify_attempts + 1 >= :max THEN now() "
                    "ELSE consumed_at END "
                    "WHERE id = :id AND consumed_at IS NULL"
                ),
                {"max": settings.otp_max_verify_attempts, "id": otp.id},
            )
            db.commit()
        raise HTTPException(status_code=401, detail="invalid email or code")
    consumed = db.execute(
        text(
            "UPDATE email_otp_codes SET consumed_at = now() "
            "WHERE id = :id AND consumed_at IS NULL RETURNING id"
        ),
        {"id": otp.id},
    ).fetchone()
    if consumed is None:
        raise HTTPException(status_code=401, detail="invalid email or code")


def verify_email_otp_for_purpose(db: Session, email: str, code: str, purpose: str = "signup") -> str:
    if purpose not in ("signup", "verify_email", "password_reset"):
        raise HTTPException(status_code=422, detail="invalid verification purpose")
    norm_email = email.strip().lower()
    _consume_matching_email_otp(db, norm_email, code, purpose)
    token = secrets.token_urlsafe(48)
    db.add(
        EmailVerificationToken(
            token=token,
            email=norm_email,
            purpose=purpose,
            expires_at=utcnow() + timedelta(minutes=15),
            created_at=utcnow(),
        )
    )
    db.commit()
    return token


def consume_email_verification_token(db: Session, email: str, token: str, purpose: str) -> None:
    norm_email = email.strip().lower()
    row = db.execute(
        text(
            "UPDATE email_verification_tokens SET consumed_at = now() "
            "WHERE token = :t AND email = :e AND purpose = :purpose "
            "AND consumed_at IS NULL AND expires_at > now() RETURNING token"
        ),
        {"t": token, "e": norm_email, "purpose": purpose},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="invalid or expired email verification token")


def verify_user_email_code(
    db: Session, *, ctx: UserContext, email: str, code: str
) -> UserContext:
    norm_email = email.strip().lower()
    _consume_matching_email_otp(db, norm_email, code, "verify_email")
    try:
        row = db.execute(
            text(
                "SELECT id, tenant_id, phone, full_name, role, email, email_verified_at "
                "FROM auth_mark_email_verified(:uid, :e)"
            ),
            {"uid": ctx.user_id, "e": norm_email},
        ).fetchone()
    except IntegrityError as e:
        db.rollback()
        diag = getattr(getattr(e, "orig", None), "diag", None)
        if diag is not None and getattr(diag, "constraint_name", None) == "uq_users_email":
            raise HTTPException(status_code=409, detail="email already registered") from None
        raise HTTPException(status_code=409, detail="email already registered") from None
    if row is None:
        raise HTTPException(status_code=404, detail="user not found")
    if ctx.tenant_id is not None:
        from app.modules.marketplace.models import AuditLog

        set_tenant_guc(db, ctx.tenant_id)
        db.add(
            AuditLog(
                actor_user_id=ctx.user_id,
                actor_tenant_id=ctx.tenant_id,
                action="auth.email_verified",
                target_type="user",
                target_id=ctx.user_id,
                detail_json={"email_domain": norm_email.split("@")[-1]},
                created_at=utcnow(),
            )
        )
    db.commit()
    return UserContext(
        user_id=row[0],
        tenant_id=row[1],
        phone=row[2],
        full_name=row[3],
        role=row[4],
        email=row[5],
        email_verified_at=row[6],
    )


def issue_otp(db: Session, phone: str, purpose: str = "login") -> None:
    if purpose not in ("login", "signup", "password_reset"):
        raise HTTPException(status_code=422, detail="invalid otp purpose")
    # Opportunistic cleanup: expired codes older than the hourly rate-limit
    # window (newer ones are still counted) and expired session tokens.
    db.execute(
        text(
            "DELETE FROM otp_codes WHERE expires_at <= now() "
            "AND created_at <= now() - interval '1 hour'"
        )
    )
    db.execute(text("DELETE FROM session_tokens WHERE expires_at <= now()"))
    db.execute(text("DELETE FROM purpose_tokens WHERE expires_at <= now()"))
    recent = db.scalar(
        select(func.count()).select_from(OtpCode).where(
            OtpCode.phone == phone,
            OtpCode.created_at > utcnow() - timedelta(hours=1),
        )
    )
    if recent >= settings.otp_hourly_limit:
        raise HTTPException(status_code=429, detail="otp rate limit exceeded, try later")
    code = generate_otp()
    db.add(
        OtpCode(
            phone=phone,
            code_hash=hash_otp(phone, code),
            purpose=purpose,
            expires_at=utcnow() + timedelta(minutes=settings.otp_expire_minutes),
            created_at=utcnow(),
        )
    )
    db.commit()
    log_dev_otp(phone, purpose, code)
    deliver_otp(phone, code, purpose)


def _consume_matching_otp(db: Session, phone: str, code: str, purpose: str) -> None:
    otp = db.scalar(
        select(OtpCode)
        .where(
            OtpCode.phone == phone,
            OtpCode.purpose == purpose,
            OtpCode.consumed_at.is_(None),
            OtpCode.expires_at > utcnow(),
        )
        .order_by(OtpCode.id.desc())
    )
    if otp is None or not hmac.compare_digest(otp.code_hash, hash_otp(phone, code)):
        if otp is not None:
            db.execute(
                text(
                    "UPDATE otp_codes SET verify_attempts = verify_attempts + 1, "
                    "consumed_at = CASE WHEN verify_attempts + 1 >= :max THEN now() "
                    "ELSE consumed_at END "
                    "WHERE id = :id AND consumed_at IS NULL"
                ),
                {"max": settings.otp_max_verify_attempts, "id": otp.id},
            )
            db.commit()
        raise HTTPException(status_code=401, detail="invalid phone or code")
    consumed = db.execute(
        text(
            "UPDATE otp_codes SET consumed_at = now() "
            "WHERE id = :id AND consumed_at IS NULL RETURNING id"
        ),
        {"id": otp.id},
    ).fetchone()
    if consumed is None:
        raise HTTPException(status_code=401, detail="invalid phone or code")


def verify_otp_for_purpose(db: Session, phone: str, code: str, purpose: str) -> str:
    if purpose not in ("signup", "password_reset"):
        raise HTTPException(status_code=422, detail="invalid verification purpose")
    _consume_matching_otp(db, phone, code, purpose)
    token = secrets.token_urlsafe(48)
    db.add(
        PurposeToken(
            token=token,
            phone=phone,
            purpose=purpose,
            expires_at=utcnow() + timedelta(minutes=15),
            created_at=utcnow(),
        )
    )
    db.commit()
    return token


def consume_purpose_token(db: Session, phone: str, token: str, purpose: str) -> None:
    row = db.execute(
        text(
            "UPDATE purpose_tokens SET consumed_at = now() "
            "WHERE token = :t AND phone = :p AND purpose = :purpose "
            "AND consumed_at IS NULL AND expires_at > now() RETURNING token"
        ),
        {"t": token, "p": phone, "purpose": purpose},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="invalid or expired verification token")


def authenticate_password(
    db: Session,
    phone: str | None = None,
    password: str = "",
    *,
    email: str | None = None,
) -> tuple[str, UserContext]:
    now = utcnow()
    if email is not None and email.strip():
        norm_email = email.strip().lower()
        attempt_key = f"email:{norm_email}"
        err_detail = "invalid email or password"
        lookup_sql = (
            "SELECT id, tenant_id, phone, full_name, role, password_hash, email, email_verified_at "
            "FROM find_user_auth_by_email(:k)"
        )
        lookup_val = norm_email
    else:
        attempt_key = phone or ""
        err_detail = "invalid phone or password"
        lookup_sql = (
            "SELECT id, tenant_id, phone, full_name, role, password_hash, email, email_verified_at "
            "FROM find_user_auth_by_phone(:k)"
        )
        lookup_val = attempt_key

    attempt = db.get(AuthLoginAttempt, attempt_key)
    if attempt is not None and attempt.locked_until is not None and attempt.locked_until > now:
        raise HTTPException(status_code=429, detail="too many failed attempts, try again later")

    user_row = db.execute(text(lookup_sql), {"k": lookup_val}).fetchone()
    ok = verify_password(password, user_row[5] if user_row is not None else None)
    if not ok or user_row is None:
        prev_count = (
            attempt.failed_count
            if attempt is not None
            and (attempt.locked_until is None or attempt.locked_until <= now)
            and attempt.updated_at > now - timedelta(minutes=settings.login_lockout_minutes)
            else 0
        )
        new_count = prev_count + 1
        lock_ts = (
            now + timedelta(minutes=settings.login_lockout_minutes)
            if new_count >= settings.login_max_attempts
            else None
        )
        db.execute(
            text(
                "INSERT INTO auth_login_attempts (phone, failed_count, locked_until, updated_at) "
                "VALUES (:p, :c, :l, :u) "
                "ON CONFLICT (phone) DO UPDATE SET failed_count = :c, locked_until = :l, updated_at = :u"
            ),
            {"p": attempt_key, "c": new_count, "l": lock_ts, "u": now},
        )
        db.commit()
        if lock_ts is not None:
            raise HTTPException(status_code=429, detail="too many failed attempts, try again later")
        raise HTTPException(status_code=401, detail=err_detail)

    db.execute(text("DELETE FROM auth_login_attempts WHERE phone = :p"), {"p": attempt_key})
    token = secrets.token_urlsafe(48)
    db.add(
        SessionToken(
            token=token,
            user_id=user_row[0],
            tenant_id=user_row[1],
            expires_at=now + timedelta(days=settings.session_days),
            created_at=now,
        )
    )
    db.commit()
    return token, UserContext(
        user_id=user_row[0],
        tenant_id=user_row[1],
        phone=user_row[2],
        full_name=user_row[3],
        role=user_row[4],
        email=user_row[6],
        email_verified_at=user_row[7],
    )


def reset_user_password(
    db: Session,
    *,
    phone: str | None = None,
    email: str | None = None,
    new_password: str,
    otp_verification_token: str | None = None,
    email_verification_token: str | None = None,
    code: str | None = None,
) -> None:
    if email is not None and email.strip():
        norm_email = email.strip().lower()
        ver_tok = email_verification_token or otp_verification_token
        if ver_tok:
            consume_email_verification_token(db, norm_email, ver_tok, "password_reset")
        elif code:
            _consume_matching_email_otp(db, norm_email, code, "password_reset")
        else:
            raise HTTPException(status_code=422, detail="email_verification_token or code is required")
        pw_hash = hash_password(new_password)
        row = db.execute(
            text("SELECT user_id, tenant_id FROM auth_reset_password_by_email(:e, :h)"),
            {"e": norm_email, "h": pw_hash},
        ).fetchone()
        audit_detail = {"email_domain": norm_email.split("@")[-1]}
    else:
        if not phone:
            raise HTTPException(status_code=422, detail="email or phone is required")
        if otp_verification_token:
            consume_purpose_token(db, phone, otp_verification_token, "password_reset")
        elif code:
            _consume_matching_otp(db, phone, code, "password_reset")
        else:
            raise HTTPException(status_code=422, detail="otp_verification_token or code is required")
        pw_hash = hash_password(new_password)
        row = db.execute(
            text("SELECT user_id, tenant_id FROM auth_reset_password(:p, :h)"),
            {"p": phone, "h": pw_hash},
        ).fetchone()
        audit_detail = {"phone_last4": phone[-4:]}

    if row is None:
        db.rollback()
        raise HTTPException(status_code=401, detail="invalid reset request")
    if row[1] is not None:
        from app.modules.marketplace.models import AuditLog

        set_tenant_guc(db, row[1])
        db.add(
            AuditLog(
                actor_user_id=row[0],
                actor_tenant_id=row[1],
                action="auth.password_reset",
                target_type="user",
                target_id=row[0],
                detail_json=audit_detail,
                created_at=utcnow(),
            )
        )
    db.commit()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:80] or "seller"


def signup_business(
    db: Session,
    *,
    phone: str,
    password: str,
    business_name: str,
    full_name: str,
    role: str,
    trade_hub_id: int | None,
    trade_hub_slug: str | None,
    pan: str | None,
    vat_registered: bool,
    otp_verification_token: str | None = None,
    otp_code: str | None = None,
    email: str | None = None,
    email_verification_token: str | None = None,
    email_otp_code: str | None = None,
) -> tuple[str, UserContext]:
    norm_email: str | None = None
    email_verified_at = None
    if email is not None and email.strip():
        norm_email = email.strip().lower()
        if email_verification_token:
            consume_email_verification_token(db, norm_email, email_verification_token, "signup")
        elif email_otp_code:
            _consume_matching_email_otp(db, norm_email, email_otp_code, "signup")
        else:
            raise HTTPException(status_code=422, detail="email verification proof required")
        email_verified_at = utcnow()

    phone_verified = False
    if otp_verification_token:
        consume_purpose_token(db, phone, otp_verification_token, "signup")
        phone_verified = True
    elif otp_code:
        _consume_matching_otp(db, phone, otp_code, "signup")
        phone_verified = True
    elif email_verified_at is None:
        raise HTTPException(status_code=422, detail="verify either business email or phone before signup")

    resolved_hub_id = trade_hub_id
    if resolved_hub_id is None and trade_hub_slug:
        resolved_hub_id = db.scalar(
            text("SELECT id FROM trade_hubs WHERE slug = :s"),
            {"s": trade_hub_slug.strip().lower()},
        )
        if resolved_hub_id is None:
            raise HTTPException(status_code=422, detail="unknown trade_hub_slug")

    pw_hash = hash_password(password)
    base_slug = _slugify(business_name)
    try:
        row = db.execute(
            text(
                "SELECT tenant_id, user_id, seller_slug FROM auth_signup_create("
                ":phone, :pw, :bname, :fname, :role, :hub, :pan, :vat, :slug, :email, :evat)"
            ),
            {
                "phone": phone,
                "pw": pw_hash,
                "bname": business_name.strip(),
                "fname": full_name.strip(),
                "role": role,
                "hub": resolved_hub_id,
                "pan": pan,
                "vat": vat_registered,
                "slug": base_slug,
                "email": norm_email,
                "evat": email_verified_at,
            },
        ).fetchone()
    except IntegrityError as e:
        db.rollback()
        diag = getattr(getattr(e, "orig", None), "diag", None)
        cname = getattr(diag, "constraint_name", None) if diag is not None else None
        if cname == "uq_tenants_pan":
            raise HTTPException(status_code=409, detail="PAN already registered") from None
        if cname == "uq_users_email":
            raise HTTPException(status_code=409, detail="email already registered") from None
        raise HTTPException(status_code=409, detail="phone already registered") from None

    tenant_id, user_id, _ = int(row[0]), int(row[1]), row[2]
    token = secrets.token_urlsafe(48)
    now = utcnow()
    db.add(
        SessionToken(
            token=token,
            user_id=user_id,
            tenant_id=tenant_id,
            expires_at=now + timedelta(days=settings.session_days),
            created_at=now,
        )
    )
    from app.modules.marketplace.models import AuditLog

    set_tenant_guc(db, tenant_id)
    db.add(
        AuditLog(
            actor_user_id=user_id,
            actor_tenant_id=tenant_id,
            action="auth.signup",
            target_type="tenant",
            target_id=tenant_id,
            detail_json={
                "role": role,
                "has_pan": pan is not None,
                "has_verified_email": norm_email is not None,
                "has_verified_phone": phone_verified,
            },
            created_at=now,
        )
    )
    db.commit()
    return token, UserContext(
        user_id=user_id,
        tenant_id=tenant_id,
        phone=phone,
        full_name=full_name.strip(),
        role="owner",
        email=norm_email,
        email_verified_at=email_verified_at,
    )


def verify_email_otp(db: Session, email: str, code: str) -> tuple[str, UserContext]:
    norm_email = email.strip().lower()
    user_row = db.execute(
        text(
            "SELECT id, tenant_id, phone, full_name, role, password_hash, email, email_verified_at "
            "FROM find_user_auth_by_email(:e)"
        ),
        {"e": norm_email},
    ).fetchone()
    if user_row is None:
        # No user-existence leak: same error as a wrong code.
        raise HTTPException(status_code=401, detail="invalid email or code")
    _consume_matching_email_otp(db, norm_email, code, "login")
    token = secrets.token_urlsafe(48)
    now = utcnow()
    db.add(
        SessionToken(
            token=token,
            user_id=user_row[0],
            tenant_id=user_row[1],
            expires_at=now + timedelta(days=settings.session_days),
            created_at=now,
        )
    )
    db.commit()
    return token, UserContext(
        user_id=user_row[0],
        tenant_id=user_row[1],
        phone=user_row[2],
        full_name=user_row[3],
        role=user_row[4],
        email=user_row[6],
        email_verified_at=user_row[7],
    )


def verify_otp(db: Session, phone: str, code: str) -> tuple[str, UserContext]:
    user_row = db.execute(
        text(
            "SELECT id, tenant_id, phone, full_name, role, email, email_verified_at "
            "FROM find_user_by_phone(:p)"
        ),
        {"p": phone},
    ).fetchone()
    if user_row is None:
        # No user-existence leak: same error as a wrong code.
        raise HTTPException(status_code=401, detail="invalid phone or code")
    _consume_matching_otp(db, phone, code, "login")
    token = secrets.token_urlsafe(48)
    db.add(
        SessionToken(
            token=token,
            user_id=user_row[0],
            tenant_id=user_row[1],
            expires_at=utcnow() + timedelta(days=settings.session_days),
            created_at=utcnow(),
        )
    )
    db.commit()
    return token, UserContext(
        user_id=user_row[0], tenant_id=user_row[1], phone=user_row[2],
        full_name=user_row[3], role=user_row[4],
        email=user_row[5], email_verified_at=user_row[6],
    )


def get_current_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> UserContext:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    st = db.get(SessionToken, authorization.removeprefix("Bearer ").strip())
    if st is None or st.revoked_at is not None or st.expires_at <= utcnow():
        raise HTTPException(status_code=401, detail="invalid or expired token")
    row = db.execute(
        text(
            "SELECT tenant_id, phone, full_name, role, password_changed_at, email, email_verified_at "
            "FROM find_user_by_id(:i)"
        ),
        {"i": st.user_id},
    ).fetchone()
    if row is None or (row[4] is not None and st.created_at < row[4]):
        raise HTTPException(status_code=401, detail="invalid or expired token")
    ctx = UserContext(
        user_id=st.user_id,
        tenant_id=row[0],
        phone=row[1],
        full_name=row[2],
        role=row[3],
        email=row[5],
        email_verified_at=row[6],
    )
    # Bind the request's DB session to the tenant for RLS. Transaction-local:
    # cleared at commit/rollback, never leaks across pooled connections.
    if ctx.is_admin:
        set_admin_guc(db)
    elif ctx.tenant_id is not None:
        set_tenant_guc(db, ctx.tenant_id)
    return ctx


def require_platform_admin(ctx: UserContext = Depends(get_current_user)) -> UserContext:
    if not ctx.is_admin:
        raise HTTPException(status_code=403, detail="platform admin required")
    return ctx


def require_tenant_owner(ctx: UserContext = Depends(get_current_user)) -> UserContext:
    if ctx.role != "owner" or ctx.tenant_id is None:
        raise HTTPException(status_code=403, detail="tenant owner required")
    return ctx


def ensure_seller_active(db: Session, ctx: UserContext) -> Tenant:
    """ECA 2081 seller gate: supplier + PAN/VAT KYC verified + signed contract.
    Consumed by seller-config endpoints here and by catalog/order endpoints in M2."""
    tenant = ensure_supplier(db, ctx)
    if tenant.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="seller_not_active: PAN/VAT KYC not verified")
    if db.scalar(select(SellerContract).where(SellerContract.tenant_id == tenant.id)) is None:
        raise HTTPException(status_code=403, detail="seller_not_active: ECA 2081 contract not accepted")
    return tenant


def ensure_supplier(db: Session, ctx: UserContext) -> Tenant:
    """Supplier-kind check without the full seller gate (read paths)."""
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant is None or not (tenant.kind == "supplier" or tenant.can_sell):
        raise HTTPException(status_code=403, detail="supplier tenant required")
    return tenant


def ensure_buyer(db: Session, ctx: UserContext) -> Tenant:
    """Buyer capability check: allows wholesalers and dual-role ('both') tenants."""
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant is None or not (tenant.kind == "wholesaler" or tenant.can_buy):
        raise HTTPException(status_code=403, detail="buyer account required")
    return tenant


def ensure_wholesaler(db: Session, ctx: UserContext) -> Tenant:
    """Borrower-side check: consents and credit files belong to buyers
    (business model §8: banks buy verified files on dealers)."""
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant is None or tenant.kind != "wholesaler":
        raise HTTPException(status_code=403, detail="wholesaler account required")
    return tenant
