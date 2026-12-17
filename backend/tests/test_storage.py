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
