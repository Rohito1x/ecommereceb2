"""Postgres-only outbox worker (SKIP LOCKED, no Redis/Kafka/Celery)."""

from sqlalchemy import text

from app import worker
from app.core.config import settings


def _enqueue(db_session, topic, n=1, attempts=0):
    import json

    for i in range(n):
        db_session.execute(
            text("INSERT INTO outbox_events (topic, payload, attempts, created_at) "
                 "VALUES (:t, CAST(:p AS jsonb), :a, now())"),
            {"t": topic, "p": json.dumps({"i": i}), "a": attempts},
        )
    db_session.commit()


def test_tick_processes_events(db_session):
    _enqueue(db_session, "load.sealed", n=3)
    processed = worker.tick(db_session)
    assert processed == 3
    rows = db_session.execute(
        text("SELECT processed_at IS NOT NULL, attempts FROM outbox_events ORDER BY id")
    ).fetchall()
    assert all(done and attempts == 0 for done, attempts in rows)


def test_failing_handler_retries_then_dies(db_session, monkeypatch):
    calls = {"n": 0}

    def boom(db, payload):
        calls["n"] += 1
        raise RuntimeError("handler exploded")

    monkeypatch.setitem(worker.HANDLERS, "load.sealed", boom)
    _enqueue(db_session, "load.sealed", n=1)
    assert worker.tick(db_session) == 0  # not processed, attempts bumped
    row = db_session.execute(
        text("SELECT processed_at IS NULL, attempts FROM outbox_events")
    ).fetchone()
    assert row[0] is True and row[1] == 1

    # handler fixed → the event is picked up on the next tick
    monkeypatch.setitem(worker.HANDLERS, "load.sealed", lambda db, payload: None)
    assert worker.tick(db_session) == 1
    assert db_session.execute(text("SELECT processed_at IS NOT NULL FROM outbox_events")).scalar()

    # dead: at the attempts cap the row is never selected again
    _enqueue(db_session, "load.sealed", n=1, attempts=settings.outbox_max_attempts)
    assert worker.tick(db_session) == 0


def test_tick_batches(db_session, monkeypatch):
    monkeypatch.setattr(settings, "outbox_batch", 2)
    _enqueue(db_session, "load.sealed", n=5)
    assert worker.tick(db_session) == 2
    assert worker.tick(db_session) == 2
    assert worker.tick(db_session) == 1
    assert worker.tick(db_session) == 0


def test_unknown_topic_uses_default_logger(db_session, capsys):
    _enqueue(db_session, "mystery.topic", n=1)
    assert worker.tick(db_session) == 1
    assert "mystery.topic" in capsys.readouterr().out
