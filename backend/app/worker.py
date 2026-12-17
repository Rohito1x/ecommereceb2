"""Postgres-only transactional outbox worker (AGENTS.md §2).

Claims a batch with SELECT ... FOR UPDATE SKIP LOCKED so any number of
worker processes share the table without Redis/Kafka/Celery. A handler
failure bumps `attempts`; at `outbox_max_attempts` the event stops being
selected (kept for inspection, never silently dropped).

Handlers receive (db, payload) and run with the platform admin GUC —
same trust level as migrations, so they may read across tenants. They only
ever create instructions (e.g. a settlement instruction); money moves
solely through human confirmations.

Handlers registered by topic; the default logs to stdout.
"""

import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.ledger.handlers import handle_pod_verified

Handler = Callable[[Session, dict[str, Any]], None]

HANDLERS: dict[str, Handler] = {"pod.verified": handle_pod_verified}


def _default_handler(topic: str, payload: dict[str, Any]) -> None:
    print(f"[outbox] {topic}: {payload}", flush=True)


def tick(db: Session) -> int:
    """Process one batch; returns the number of events processed."""
    rows = db.execute(
        text(
            "SELECT id, topic, payload FROM outbox_events "
            "WHERE processed_at IS NULL AND attempts < :max_attempts "
            "ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED"
        ),
        {"max_attempts": settings.outbox_max_attempts, "batch": settings.outbox_batch},
    ).fetchall()
    processed: list[int] = []
    for event_id, topic, payload in rows:
        handler = HANDLERS.get(topic)
        try:
            # platform-infra context for cross-tenant handlers; a handler
            # commit clears it, so re-set before each event
            db.execute(text("SELECT set_config('app.is_admin', 'on', true)"))
            if handler is None:
                _default_handler(topic, payload)
            else:
                handler(db, payload)
            processed.append(event_id)
        except Exception:  # noqa: BLE001 — a failing handler must never kill
            # the worker; the event's attempts count is its dead-letter path
            db.execute(
                text("UPDATE outbox_events SET attempts = attempts + 1 WHERE id = :id"),
                {"id": event_id},
            )
    if processed:
        db.execute(
            text("UPDATE outbox_events SET processed_at = now() WHERE id = ANY(:ids)"),
            {"ids": processed},
        )
    db.commit()
    return len(processed)


def run_forever() -> None:
    from app.core.db import SessionLocal

    print("[outbox] worker started (postgres-only, SKIP LOCKED)", flush=True)
    while True:
        db = SessionLocal()
        try:
            tick(db)
        finally:
            db.rollback()
            db.close()
        time.sleep(settings.outbox_poll_seconds)


if __name__ == "__main__":
    run_forever()
