"""ObjectStore: write-once content-addressed storage (local FS default, S3
adapter for staging/production)."""

import pytest

from app.core.storage import LocalObjectStore, ObjectExistsError, get_object_store


def test_put_get_exists_roundtrip(tmp_path):
    s = LocalObjectStore(str(tmp_path))
    s.put("1/bilty/abc.bin", b"hello")
    assert s.get("1/bilty/abc.bin") == b"hello"
    assert s.exists("1/bilty/abc.bin")
    assert not s.exists("1/bilty/other.bin")


def test_existing_key_can_never_be_overwritten(tmp_path):
    """Immutability: write-once via O_CREAT|O_EXCL (AGENTS.md M4 scope)."""
    s = LocalObjectStore(str(tmp_path))
    s.put("k.bin", b"first")
    with pytest.raises(ObjectExistsError):
        s.put("k.bin", b"second")
    assert s.get("k.bin") == b"first"


def test_get_missing_raises(tmp_path):
    s = LocalObjectStore(str(tmp_path))
    with pytest.raises(FileNotFoundError):
        s.get("nope.bin")


def test_factory_returns_local_backend_by_default(monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_local_root", str(tmp_path))
    assert isinstance(get_object_store(), LocalObjectStore)


def test_factory_rejects_unknown_backend(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "storage_backend", "ftp")
    with pytest.raises(ValueError):
        get_object_store()


def test_put_rejects_traversal_keys(tmp_path):
    """A key is a storage address, not a path the caller controls."""
    s = LocalObjectStore(str(tmp_path))
    with pytest.raises(ValueError):
        s.put("../escape.bin", b"x")
    with pytest.raises(ValueError):
        s.put("a/../../escape.bin", b"x")


def test_db_object_store_write_once_security_and_migration_roundtrip(monkeypatch, reset, app_conn_factory):
    import os
    import subprocess
    import sys
    from pathlib import Path

    import psycopg
    from sqlalchemy import create_engine, text

    from app.core.config import settings
    from app.core.storage import DbObjectStore

    monkeypatch.setattr(settings, "storage_backend", "db")
    s = get_object_store()
    assert isinstance(s, DbObjectStore)

    payload = b"\x89PNG\r\n\x1a\nfakepngpayload"
    s.put("marketplace/products/1/2/sample.png", payload)
    assert s.exists("marketplace/products/1/2/sample.png")
    assert s.get("marketplace/products/1/2/sample.png") == payload
    assert not s.exists("marketplace/products/1/2/missing.png")

    with pytest.raises(ObjectExistsError):
        s.put("marketplace/products/1/2/sample.png", b"overwrite-attempt")
    assert s.get("marketplace/products/1/2/sample.png") == payload

    with pytest.raises(FileNotFoundError):
        s.get("marketplace/products/1/2/missing.png")

    # Direct table scan/enumeration by himagiri_app must fail cleanly (REVOKE ALL enforced)
    with app_conn_factory() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT key FROM object_blobs")

    # Isolated migration roundtrip: 0012 -> 0011 -> 0012
    owner_url = os.environ["HIMAGIRI_DB_OWNER_URL"]
    base_url = owner_url.rsplit("/", 1)[0]
    migr_db = "himagiri_migr_0012"
    admin_eng = create_engine(f"{base_url}/postgres", isolation_level="AUTOCOMMIT")
    with admin_eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {migr_db}"))
        c.execute(text(f"CREATE DATABASE {migr_db}"))
    backend_dir = Path(__file__).resolve().parents[1]
    try:
        env = {**os.environ, "HIMAGIRI_DB_OWNER_URL": f"{base_url}/{migr_db}"}
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0012_db_object_storage"], cwd=backend_dir, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0011_brevo_email"], cwd=backend_dir, check=True, env=env)
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "0012_db_object_storage"], cwd=backend_dir, check=True, env=env)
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
