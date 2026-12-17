"""Safe marketplace image validation (magic bytes + Pillow decode) and key helpers."""

import io
import uuid

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

MAX_MARKET_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB strict limit


def detect_and_verify_image(raw: bytes) -> tuple[str, str]:
    """Validate size <= 5 MB, true header magic bytes, AND Pillow image decode."""
    if not raw or len(raw) == 0:
        raise HTTPException(status_code=422, detail="empty image file")
    if len(raw) > MAX_MARKET_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="image exceeds 5 MB limit")

    if raw.startswith(b"\xff\xd8\xff"):
        ext, mime = "jpg", "image/jpeg"
        expected_fmt = "JPEG"
    elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
        ext, mime = "png", "image/png"
        expected_fmt = "PNG"
    elif len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        ext, mime = "webp", "image/webp"
        expected_fmt = "WEBP"
    else:
        raise HTTPException(status_code=415, detail="only JPEG, PNG, or WebP images are accepted")

    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = (img.format or "").upper()
            img.verify()
        if fmt != expected_fmt:
            raise ValueError("format mismatch")
    except (OSError, ValueError, SyntaxError, UnidentifiedImageError):
        raise HTTPException(status_code=415, detail="corrupt or spoofed image payload") from None

    return ext, mime


def product_image_key(tenant_id: int, product_id: int, ext: str) -> str:
    return f"marketplace/products/{tenant_id}/{product_id}/{uuid.uuid4().hex}.{ext}"


def seller_logo_key(tenant_id: int, ext: str) -> str:
    return f"marketplace/logos/{tenant_id}/{uuid.uuid4().hex}.{ext}"
