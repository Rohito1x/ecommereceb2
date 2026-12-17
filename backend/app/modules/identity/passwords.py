"""Argon2id password hashing and constant-time verification helpers."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_PH = PasswordHasher()
# Precomputed dummy hash so missing-user logins perform a full Argon2id check.
_DUMMY_HASH = _PH.hash("himagiri-dummy-constant-time-check")


def validate_password_strength(password: str) -> str:
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    if len(password) > 128:
        raise ValueError("password must be at most 128 characters")
    return password


def hash_password(password: str) -> str:
    validate_password_strength(password)
    return _PH.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not password or len(password) > 128:
        _PH.verify(_DUMMY_HASH, "wrong")
        return False
    target = stored_hash or _DUMMY_HASH
    try:
        ok = _PH.verify(target, password)
        return bool(ok and stored_hash)
    except (VerifyMismatchError, InvalidHashError):
        return False
