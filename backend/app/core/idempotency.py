from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.models import IdempotencyKey


def require_idempotency(db: Session, key: str, endpoint: str, tenant_id: int | None = None) -> None:
    """Enforce AGENTS.md §3.2, scoped per tenant: the same key may be reused
    by different tenants, but never twice by one tenant on one endpoint.
    Unauthenticated/pre-tenant callers pass tenant_id=None; the NULLS NOT
    DISTINCT index keeps NULL-scoped keys colliding. Inserting the key in the
    caller's transaction means a replay either sees the committed key (409)
    or races on the unique index (409) — a mutation can never run twice.

    shortcut: replay returns 409, not the original 200 body; upgrade to cached
    response replay if clients retry after network timeouts in anger."""
    try:
        db.add(
            IdempotencyKey(endpoint=endpoint, key=key, tenant_id=tenant_id, created_at=utcnow())
        )
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="duplicate idempotency key") from None
