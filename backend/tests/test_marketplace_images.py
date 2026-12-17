"""Marketplace image upload, validation, safe media streaming, and FORCE RLS tests."""

import io

from PIL import Image


def _make_img(fmt: str = "PNG", color: tuple[int, int, int] = (20, 80, 140)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format=fmt)
    return buf.getvalue()


def _create_active_seller(client, admin_headers, login, *, phone: str, pan: str, slug: str, verified: bool = True):
    r = client.post(
        "/platform/tenants",
        json={
            "kind": "supplier",
            "name": f"Seller {slug}",
            "pan": pan,
            "vat_registered": True,
            "saas_tier": "starter",
            "owner_phone": phone,
            "owner_name": "Seller Owner",
        },
        headers={**admin_headers, "Idempotency-Key": f"make-{phone}"},
    )
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    if verified:
        assert client.post(
            f"/platform/tenants/{tid}/kyc/verify",
            json={},
            headers={**admin_headers, "Idempotency-Key": f"kyc-{phone}"},
        ).status_code == 200
    hdr = {"Authorization": f"Bearer {login(phone)}"}
    if verified:
        assert client.post(
            "/tenants/me/contract/accept",
            headers={**hdr, "Idempotency-Key": f"ctr-{phone}"},
        ).status_code == 200
        assert client.put(
            "/market/sellers/profile",
            json={"slug": slug, "trade_hub_slug": "birgunj", "delivery_note": "Same-day dispatch"},
            headers=hdr,
        ).status_code == 200
    return tid, hdr


def _create_product(client, hdr, sku="WIR-001", is_published=True):
    r = client.post(
        "/market/sellers/products",
        json={
            "sku": sku,
            "name": "FR PVC Copper Wire 2.5 sqmm",
            "title_np": "तामाको तार २.५ वर्ग मिमि",
            "category": "wires",
            "brand": "Rathi",
            "hsn_code": "8544",
            "default_unit": "coil",
            "moq": "5",
            "indicative_min_paisa": 240000,
            "indicative_max_paisa": 265000,
            "is_published": is_published,
            "slabs": [{"unit": "coil", "min_qty": "5", "price_paisa": 250000}],
        },
        headers={**hdr, "Idempotency-Key": f"prod-{sku}-{is_published}"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_image_validation_limits_and_safe_streaming(client, admin_headers, login, app_conn_factory):
    _, sup_hdr = _create_active_seller(client, admin_headers, login, phone="9841333001", pan="987654331", slug="rathi-birgunj")
    _, other_hdr = _create_active_seller(client, admin_headers, login, phone="9841333002", pan="987654332", slug="other-ktm")
    prod = _create_product(client, sup_hdr, sku="WIR-IMG-1", is_published=False)
    pid = prod["id"]

    # Bad magic bytes -> 415
    bad = client.post(
        f"/market/sellers/products/{pid}/images",
        files={"file": ("evil.png", b"not-a-real-image", "image/png")},
        headers={**sup_hdr, "Idempotency-Key": "img-bad-1"},
    )
    assert bad.status_code == 415

    # Spoofed PNG signature with corrupt body -> 415
    spoof = client.post(
        f"/market/sellers/products/{pid}/images",
        files={"file": ("spoof.png", b"\x89PNG\r\n\x1a\n" + b"garbage-bytes", "image/png")},
        headers={**sup_hdr, "Idempotency-Key": "img-bad-2"},
    )
    assert spoof.status_code == 415

    # >5 MB -> 413
    too_big = client.post(
        f"/market/sellers/products/{pid}/images",
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * (5 * 1024 * 1024 + 100), "image/png")},
        headers={**sup_hdr, "Idempotency-Key": "img-big"},
    )
    assert too_big.status_code == 413

    # Cross-tenant upload blocked (404 via RLS)
    cross = client.post(
        f"/market/sellers/products/{pid}/images",
        files={"file": ("wire.png", _make_img("PNG"), "image/png")},
        headers={**other_hdr, "Idempotency-Key": "img-cross"},
    )
    assert cross.status_code == 404

    # Upload JPEG, PNG, WebP cleanly up to 5 images max
    ids = []
    formats = [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp"), ("PNG", "image/png"), ("JPEG", "image/jpeg")]
    for idx, (fmt, mime) in enumerate(formats):
        up = client.post(
            f"/market/sellers/products/{pid}/images",
            files={"file": (f"p{idx}.{fmt.lower()}", _make_img(fmt), mime)},
            headers={**sup_hdr, "Idempotency-Key": f"img-ok-{idx}"},
        )
        assert up.status_code == 201, up.text
        ids.append(up.json()["id"])

    # 6th image -> 409
    sixth = client.post(
        f"/market/sellers/products/{pid}/images",
        files={"file": ("extra.png", _make_img("PNG"), "image/png")},
        headers={**sup_hdr, "Idempotency-Key": "img-6th"},
    )
    assert sixth.status_code == 409

    # Unpublished product image MUST return 404 on /market/media/{id}
    assert client.get(f"/market/media/{ids[0]}").status_code == 404

    # Path traversal rejected
    assert client.get("/market/media/..%2fetc").status_code in (404, 422)

    # Raw himagiri_app without tenant GUC sees 0 rows in product_images (FORCE RLS)
    with app_conn_factory() as conn:
        assert conn.execute("SELECT count(*) FROM product_images").fetchone()[0] == 0

    # Publish product + switch primary photo
    pub = client.patch(
        f"/market/sellers/products/{pid}",
        json={
            "sku": "WIR-IMG-1",
            "name": "FR PVC Copper Wire 2.5 sqmm",
            "category": "wires",
            "default_unit": "coil",
            "moq": "5",
            "is_published": True,
        },
        headers=sup_hdr,
    )
    assert pub.status_code == 200
    assert client.patch(f"/market/sellers/products/{pid}/images/{ids[2]}/primary", headers=sup_hdr).status_code == 200

    # Published photo now streams with security & cache headers
    media = client.get(f"/market/media/{ids[2]}")
    assert media.status_code == 200
    assert media.headers["content-type"].startswith("image/webp")
    assert "max-age=86400" in media.headers["cache-control"]
    assert media.headers["x-content-type-options"] == "nosniff"

    # Detail endpoint exposes ordered integer image_ids starting with new primary, never raw S3 keys
    detail = client.get(f"/market/products/{prod['slug']}")
    assert detail.status_code == 200
    assert detail.json()["image_ids"][0] == ids[2]
    assert "marketplace/products" not in detail.text

    # Delete cross-tenant blocked, owner delete works
    assert client.delete(f"/market/sellers/products/{pid}/images/{ids[0]}", headers=other_hdr).status_code == 404
    assert client.delete(f"/market/sellers/products/{pid}/images/{ids[0]}", headers=sup_hdr).status_code == 200

    # Seller logo upload + stream
    logo_up = client.post(
        "/market/sellers/logo",
        files={"file": ("logo.png", _make_img("PNG"), "image/png")},
        headers={**sup_hdr, "Idempotency-Key": "logo-1"},
    )
    assert logo_up.status_code == 200
    logo_get = client.get("/market/sellers/rathi-birgunj/logo")
    assert logo_get.status_code == 200
    assert logo_get.headers["x-content-type-options"] == "nosniff"
