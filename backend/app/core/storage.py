"""Write-once object storage for immutable documents (AGENTS.md §2, M4).

Two backends behind one protocol:
- local: content-addressed files with O_CREAT|O_EXCL — dev and pytest, no
  extra containers; an existing key can never be overwritten.
- s3: S3-compatible (MinIO / Nepal-hosted) via boto3 with IfNoneMatch='*'
  puts for the same write-once guarantee. Selected by env config:
  HIMAGIRI_STORAGE_BACKEND=local|s3.
"""

import os
import re
from typing import Protocol

from app.core.config import settings

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


class ObjectExistsError(Exception):
    """The key already exists — storage is write-once, immutable."""


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...


def _check_key(key: str) -> None:
    if not _KEY_RE.match(key) or ".." in key:
        raise ValueError(f"invalid storage key: {key!r}")


class LocalObjectStore:
    def __init__(self, root: str) -> None:
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _path(self, key: str) -> str:
        _check_key(key)
        return os.path.join(self.root, *key.split("/"))

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # O_CREAT|O_EXCL: immutability at the syscall level — no overwrite
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        except FileExistsError:
            raise ObjectExistsError(key) from None
        try:
            os.write(fd, data)
        finally:
            os.close(fd)

    def get(self, key: str) -> bytes:
        with open(self._path(key), "rb") as f:
            return f.read()

    def exists(self, key: str) -> bool:
        return os.path.exists(self._path(key))


class S3ObjectStore:
    """S3-compatible backend (MinIO / Nepal-hosted S3). boto3 is imported
    lazily so the local backend never requires it."""

    def __init__(self, endpoint: str, bucket: str, access_key_id: str, secret_access_key: str) -> None:
        import boto3  # lazy: only needed when storage_backend=s3

        self.bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )

    def put(self, key: str, data: bytes) -> None:
        _check_key(key)
        try:
            self._client.put_object(Bucket=self.bucket, Key=key, Body=data, IfNoneMatch="*")
        except Exception as ex:
            # boto3 surfaces conditional-put conflicts as ClientError with
            # code 412 (ConditionalRequestConflict on newer S3)
            code = getattr(ex, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in (409, 412) or "Condition" in str(ex):
                raise ObjectExistsError(key) from None
            raise

    def get(self, key: str) -> bytes:
        return self._client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def exists(self, key: str) -> bool:
        import botocore.exceptions

        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
            return True
        except botocore.exceptions.ClientError:
            return False


def get_object_store() -> ObjectStore:
    if settings.storage_backend == "local":
        return LocalObjectStore(settings.storage_local_root)
    if settings.storage_backend == "s3":
        return S3ObjectStore(
            settings.s3_endpoint, settings.s3_bucket,
            settings.s3_access_key_id, settings.s3_secret_access_key,
        )
    raise ValueError(f"unknown storage backend: {settings.storage_backend!r}")
