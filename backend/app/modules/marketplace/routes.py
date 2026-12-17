"""Public B2B Marketplace, Seller Catalog CMS & Photos, Bulk Cart, RFQs, WhatsApp Inquiries & Tracking."""

import re
import secrets
import time
from collections import defaultdict, deque
from fractions import Fraction
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.money import line_total_paisa
from app.core.nepali import normalize_digits
from app.core.storage import get_object_store
from app.core.timeutil import utcnow
from app.modules.catalog_orders.models import Order, OrderLine, Product, ProductUnit
from app.modules.catalog_orders.schemas import frac_str
from app.modules.identity.auth import (
    UserContext,
    ensure_buyer,
    ensure_seller_active,
    ensure_supplier,
    get_current_user,
    require_platform_admin,
    require_tenant_owner,
)
from app.modules.identity.models import Tenant
from app.modules.marketplace.media import (
    detect_and_verify_image,
    product_image_key,
    seller_logo_key,
)
from app.modules.marketplace.models import (
    AuditLog,
    BuyerAddress,
    CartItem,
    MarketCategory,
    MarketplaceSlab,
    ProductImage,
    Rfq,
    RfqQuote,
    SellerProfile,
    TradeHub,
    WhatsappInquiry,
)
from app.modules.marketplace.schemas import (
    SLUG_RE,
    BuyerAddressIn,
    CartCheckoutIn,
    CartItemAddIn,
    CartItemUpdateIn,
    DirectBulkOrderIn,
    InquiryStatusIn,
    RfqCreateIn,
    RfqQuoteIn,
    SellerProductIn,
    SellerProfileIn,
    WhatsappInquiryConvertIn,
    WhatsappInquiryIn,
)
from app.modules.subscriptions import service as subscriptions

router = APIRouter()

# Per-IP in-memory sliding window limiter (60 req/min default via settings.market_search_rpm)
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def reset_rate_limiter() -> None:
    _RATE_BUCKETS.clear()


def _enforce_search_rate_limit(request: Request) -> None:
    ip = (request.client.host if request.client else "") or "local"
    now = time.monotonic()
    q = _RATE_BUCKETS[ip]
    cutoff = now - 60.0
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= settings.market_search_rpm:
        raise HTTPException(status_code=429, detail="search rate limit exceeded, try again shortly")
    q.append(now)


def _optional_user(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
) -> UserContext | None:
    if not authorization:
        return None
    try:
        return get_current_user(db=db, authorization=authorization)
    except HTTPException:
        return None


def _card_dict(row) -> dict:
    return {
        "product_id": int(row[0]),
        "supplier_tenant_id": int(row[1]),
        "seller_slug": row[2],
        "seller_name": row[3],
        "seller_phone": row[4],
        "trust_seal": bool(row[5]),
        "hub_slug": row[6],
        "hub_name": row[7],
        "sku": row[8],
        "slug": row[9],
        "name": row[10],
        "title_np": row[11],
        "category": row[12],
        "brand": row[13],
        "default_unit": row[14],
        "moq": frac_str(int(row[15]), int(row[16])),
        "moq_num": int(row[15]),
        "moq_den": int(row[16]),
        "indicative_min_paisa": row[17],
        "indicative_max_paisa": row[18],
        "delivery_note": row[19],
        "is_festival_deal": bool(row[20]),
        "festival_tag": row[21],
        "primary_image_id": int(row[22]) if row[22] is not None else None,
    }


def _slugify(val: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-")
    return s[:90] or f"item-{secrets.token_hex(4)}"


def _nepal_wa_phone(phone: str) -> str:
    digits = normalize_digits(phone or "")
    if len(digits) <= 10 and not digits.startswith("977"):
        return f"977{digits}"
    return digits


def _build_wa_url(seller_phone: str, code: str, product_name: str, qty_text: str, unit: str, price_ref_paisa: int | None) -> tuple[str, str]:
    ref_part = f" (Indicative NPR {price_ref_paisa / 100:,.0f})" if price_ref_paisa else ""
    msg = f"Namaste Himagiri! Inquiry #{code}: {qty_text} {unit} of {product_name}{ref_part}. Please confirm bulk rate & dispatch."
    wa_digits = _nepal_wa_phone(seller_phone)
    url = f"https://wa.me/{wa_digits}?text={quote(msg)}"
    return msg, url


def _sync_primary_product_image(db: Session, product: Product) -> None:
    first = db.scalar(
        select(ProductImage)
        .where(ProductImage.product_id == product.id)
        .order_by(ProductImage.is_primary.desc(), ProductImage.sort_order.asc(), ProductImage.id.asc())
    )
    if first is None:
        product.image_key = None
        return
    if not first.is_primary:
        first.is_primary = True
    product.image_key = first.image_key


def _sync_slabs(db: Session, tenant_id: int, product_id: int, slabs_in: list) -> None:
    for s in slabs_in:
        f = Fraction(s.min_qty)
        existing = db.scalar(
            select(MarketplaceSlab).where(
                MarketplaceSlab.product_id == product_id,
                MarketplaceSlab.unit == s.unit,
                MarketplaceSlab.min_qty_num == f.numerator,
                MarketplaceSlab.min_qty_den == f.denominator,
            )
        )
        if existing is not None:
            existing.price_paisa = s.price_paisa
        else:
            db.add(
                MarketplaceSlab(
                    tenant_id=tenant_id,
                    product_id=product_id,
                    unit=s.unit,
                    min_qty_num=f.numerator,
                    min_qty_den=f.denominator,
                    price_paisa=s.price_paisa,
                    created_at=utcnow(),
                )
            )


def _seller_product_dict(db: Session, p: Product) -> dict:
    imgs = list(
        db.scalars(
            select(ProductImage)
            .where(ProductImage.product_id == p.id)
            .order_by(ProductImage.is_primary.desc(), ProductImage.sort_order.asc(), ProductImage.id.asc())
        )
    )
    slabs = list(
        db.scalars(
            select(MarketplaceSlab)
            .where(MarketplaceSlab.product_id == p.id)
            .order_by(MarketplaceSlab.unit, MarketplaceSlab.min_qty_num)
        )
    )
    return {
        "id": p.id,
        "sku": p.sku,
        "slug": p.slug,
        "name": p.name,
        "title_np": p.title_np,
        "category": p.category,
        "brand": p.brand,
        "hsn_code": p.hsn_code,
        "specs_json": p.specs_json,
        "default_unit": p.default_unit,
        "moq": frac_str(p.moq_num, p.moq_den),
        "moq_num": p.moq_num,
        "moq_den": p.moq_den,
        "indicative_min_paisa": p.indicative_min_paisa,
        "indicative_max_paisa": p.indicative_max_paisa,
        "delivery_note": p.delivery_note,
        "is_published": p.is_published,
        "is_festival_deal": p.is_festival_deal,
        "festival_tag": p.festival_tag,
        "primary_image_id": imgs[0].id if imgs else None,
        "images": [
            {"id": im.id, "sort_order": im.sort_order, "is_primary": im.is_primary, "mime_type": im.mime_type}
            for im in imgs
        ],
        "slabs": [
            {
                "id": s.id,
                "unit": s.unit,
                "min_qty": frac_str(s.min_qty_num, s.min_qty_den),
                "min_qty_num": s.min_qty_num,
                "min_qty_den": s.min_qty_den,
                "price_paisa": s.price_paisa,
            }
            for s in slabs
        ],
    }


def _address_out(a: BuyerAddress, hub_slug: str | None = None, hub_name: str | None = None) -> dict:
    return {
        "id": a.id,
        "label": a.label,
        "district": a.district,
        "hub_id": a.hub_id,
        "hub_slug": hub_slug,
        "hub_name": hub_name,
        "address_line": a.address_line,
        "contact_phone": a.contact_phone,
        "is_default": a.is_default,
    }


def _order_out(o: Order, lines: list[OrderLine]) -> dict:
    return {
        "id": o.id,
        "state": o.state,
        "channel": o.channel,
        "supplier_tenant_id": o.tenant_id,
        "buyer_tenant_id": o.buyer_tenant_id,
        "total_paisa": o.total_paisa,
        "delivery_address_text": o.delivery_address_text,
        "suraksha_status": o.suraksha_status,
        "created_at": o.created_at.isoformat(),
        "lines": [
            {
                "id": line.id,
                "product_id": line.product_id,
                "unit": line.unit,
                "qty": frac_str(line.qty_num, line.qty_den),
                "price_paisa": line.price_paisa,
                "line_total_paisa": line.line_total_paisa,
            }
            for line in lines
        ],
    }


# ---------- Public Storefront Endpoints (SECURITY DEFINER reads only) ----------

@router.get("/market/hubs")
def list_hubs(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(TradeHub).order_by(TradeHub.sort_order, TradeHub.id)).all()
    return [
        {"id": h.id, "slug": h.slug, "name": h.name, "name_np": h.name_np, "district": h.district}
        for h in rows
    ]


@router.get("/market/categories")
def list_categories(db: Session = Depends(get_db)) -> list[dict]:
    cats = db.scalars(select(MarketCategory).order_by(MarketCategory.sort_order, MarketCategory.id)).all()
    cards = db.execute(
        text(
            "SELECT * FROM marketplace_product_cards(NULL, NULL, NULL, NULL, NULL, NULL, false, NULL, NULL, false, NULL, 'relevance', 100)"
        )
    ).fetchall()
    counts: dict[str, int] = defaultdict(int)
    for r in cards:
        counts[r[12]] += 1
    return [
        {
            "id": c.id,
            "slug": c.slug,
            "name": c.name,
            "name_np": c.name_np,
            "description": c.description,
            "product_count": counts.get(c.slug, 0),
        }
        for c in cats
    ]


@router.get("/market/home")
def market_home(db: Session = Depends(get_db)) -> dict:
    hubs = list_hubs(db)
    categories = list_categories(db)
    festival_rows = db.execute(text("SELECT * FROM marketplace_festival_products(NULL)")).fetchall()
    featured_rows = db.execute(
        text(
            "SELECT * FROM marketplace_product_cards(NULL, NULL, NULL, NULL, NULL, NULL, false, NULL, NULL, false, NULL, 'verified', 24)"
        )
    ).fetchall()
    sellers_seen: dict[str, dict] = {}
    for r in featured_rows:
        slug = r[2]
        if slug not in sellers_seen:
            sellers_seen[slug] = {
                "slug": slug,
                "name": r[3],
                "trust_seal": bool(r[5]),
                "hub_slug": r[6],
                "hub_name": r[7],
            }
    return {
        "hubs": hubs,
        "categories": categories,
        "festival_deals": [_card_dict(r) for r in festival_rows],
        "featured_products": [_card_dict(r) for r in featured_rows],
        "verified_sellers": list(sellers_seen.values()),
    }


@router.get("/market/products")
def search_products(
    request: Request,
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=50),
    hub: str | None = Query(default=None, max_length=40),
    min_paisa: int | None = Query(default=None, ge=0),
    max_paisa: int | None = Query(default=None, ge=0),
    max_moq: int | None = Query(default=None, ge=1),
    verified_only: bool = False,
    unit: str | None = Query(default=None, max_length=16),
    brand: str | None = Query(default=None, max_length=100),
    festival_only: bool = False,
    festival_tag: str | None = Query(default=None, max_length=40),
    sort: str = Query(default="relevance"),
    limit: int = Query(default=48, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[dict]:
    _enforce_search_rate_limit(request)
    if sort not in ("relevance", "price_asc", "price_desc", "moq_asc", "verified"):
        sort = "relevance"
    rows = db.execute(
        text(
            "SELECT * FROM marketplace_product_cards("
            ":q, :cat, :hub, :minp, :maxp, :maxmoq, :ver, :unit, :brand, :fest, :ftag, :sort, :lim)"
        ),
        {
            "q": q.strip() if q else None,
            "cat": category.strip() if category else None,
            "hub": hub.strip() if hub else None,
            "minp": min_paisa,
            "maxp": max_paisa,
            "maxmoq": max_moq,
            "ver": verified_only,
            "unit": unit.strip() if unit else None,
            "brand": brand.strip() if brand else None,
            "fest": festival_only,
            "ftag": festival_tag.strip() if festival_tag else None,
            "sort": sort,
            "lim": limit,
        },
    ).fetchall()
    return [_card_dict(r) for r in rows]


@router.get("/market/filters")
def get_market_filters(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=50),
    hub: str | None = Query(default=None, max_length=40),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.execute(
        text(
            "SELECT * FROM marketplace_product_cards("
            ":q, :cat, :hub, NULL, NULL, NULL, false, NULL, NULL, false, NULL, 'relevance', 100)"
        ),
        {
            "q": q.strip() if q else None,
            "cat": category.strip() if category else None,
            "hub": hub.strip() if hub else None,
        },
    ).fetchall()
    brands = sorted({r[13] for r in rows if r[13]})
    units = sorted({r[14] for r in rows if r[14]})
    mins = [int(r[17]) for r in rows if r[17] is not None]
    maxs = [int(r[18]) for r in rows if r[18] is not None]
    hubs = list_hubs(db)
    categories = list_categories(db)
    return {
        "brands": brands,
        "units": units,
        "hubs": hubs,
        "categories": categories,
        "min_price_paisa": min(mins) if mins else 0,
        "max_price_paisa": max(maxs) if maxs else 0,
    }


@router.get("/market/suggest")
def suggest_products(
    request: Request,
    q: str = Query(default="", max_length=100),
    db: Session = Depends(get_db),
) -> list[dict]:
    _enforce_search_rate_limit(request)
    term = q.strip()
    if not term:
        return []
    rows = db.execute(
        text(
            "SELECT * FROM marketplace_product_cards("
            ":q, NULL, NULL, NULL, NULL, NULL, false, NULL, NULL, false, NULL, 'verified', 8)"
        ),
        {"q": term},
    ).fetchall()
    return [
        {
            "product_id": int(r[0]),
            "slug": r[9],
            "name": r[10],
            "title_np": r[11],
            "category": r[12],
            "brand": r[13],
            "seller_name": r[3],
            "primary_image_id": int(r[22]) if r[22] is not None else None,
        }
        for r in rows
    ]


@router.get("/market/products/{slug}")
def product_detail(
    slug: str,
    db: Session = Depends(get_db),
    ctx: UserContext | None = Depends(_optional_user),
) -> dict:
    row = db.execute(
        text("SELECT * FROM marketplace_product_detail(:s)"), {"s": slug}
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="product not found")

    slabs: list[dict] = []
    price_gated = True
    if ctx is not None and ctx.tenant_id is not None:
        slab_rows = db.execute(
            text("SELECT id, unit, min_qty_num, min_qty_den, price_paisa FROM marketplace_product_slabs(:p, :t)"),
            {"p": int(row[0]), "t": ctx.tenant_id},
        ).fetchall()
        viewer = db.get(Tenant, ctx.tenant_id)
        if slab_rows or (viewer is not None and viewer.kyc_status == "verified") or int(row[1]) == ctx.tenant_id:
            price_gated = False
        slabs = [
            {
                "id": int(sr[0]),
                "unit": sr[1],
                "min_qty": frac_str(int(sr[2]), int(sr[3])),
                "min_qty_num": int(sr[2]),
                "min_qty_den": int(sr[3]),
                "price_paisa": int(sr[4]),
            }
            for sr in slab_rows
        ]

    return {
        "product_id": int(row[0]),
        "supplier_tenant_id": int(row[1]),
        "seller_slug": row[2],
        "seller_name": row[3],
        "seller_phone": row[4],
        "trust_seal": bool(row[5]),
        "response_rate_pct": int(row[6]),
        "hub_slug": row[7],
        "hub_name": row[8],
        "sku": row[9],
        "slug": row[10],
        "name": row[11],
        "title_np": row[12],
        "category": row[13],
        "brand": row[14],
        "hsn_code": row[15],
        "specs_json": row[16] or {},
        "default_unit": row[17],
        "moq": frac_str(int(row[18]), int(row[19])),
        "moq_num": int(row[18]),
        "moq_den": int(row[19]),
        "indicative_min_paisa": row[20],
        "indicative_max_paisa": row[21],
        "delivery_note": row[22],
        "is_festival_deal": bool(row[23]),
        "festival_tag": row[24],
        "image_ids": [int(i) for i in (row[25] or [])],
        "slabs": slabs,
        "price_gated": price_gated,
    }


@router.get("/market/media/{image_id}")
def stream_product_media(image_id: int, db: Session = Depends(get_db)) -> Response:
    if image_id <= 0:
        raise HTTPException(status_code=404, detail="media not found")
    row = db.execute(text("SELECT image_key, mime_type FROM marketplace_media_lookup(:id)"), {"id": image_id}).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="media not found")
    store = get_object_store()
    if not store.exists(row[0]):
        raise HTTPException(status_code=404, detail="media not found")
    raw = store.get(row[0])
    return Response(
        content=raw,
        media_type=row[1] or "image/png",
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------- WhatsApp Buy Inquiries ----------

@router.post("/market/whatsapp-inquiries", status_code=201)
def create_whatsapp_inquiry(
    request: Request,
    payload: WhatsappInquiryIn,
    db: Session = Depends(get_db),
    ctx: UserContext | None = Depends(_optional_user),
) -> dict:
    _enforce_search_rate_limit(request)
    code = f"HG-{secrets.token_hex(3).upper()}"
    draft_msg = f"Namaste! Inquiry #{code}: {payload.qty} {payload.unit}"
    row = db.execute(
        text(
            "SELECT inquiry_id, supplier_tenant_id, product_name, seller_name, seller_phone "
            "FROM marketplace_log_whatsapp_inquiry(:pid, :bid, :code, :unit, :qty, :pref, :msg)"
        ),
        {
            "pid": payload.product_id,
            "bid": ctx.tenant_id if ctx else None,
            "code": code,
            "unit": payload.unit,
            "qty": payload.qty,
            "pref": payload.price_ref_paisa,
            "msg": draft_msg,
        },
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="product not found")
    inq_id, _, prod_name, seller_name, seller_phone = int(row[0]), int(row[1]), row[2], row[3], row[4]
    msg, url = _build_wa_url(seller_phone, code, prod_name, payload.qty, payload.unit, payload.price_ref_paisa)
    db.commit()
    return {
        "inquiry_id": inq_id,
        "inquiry_code": code,
        "seller_name": seller_name,
        "message_text": msg,
        "whatsapp_url": url,
    }


@router.get("/market/sellers/inquiries")
def list_seller_inquiries(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    ensure_supplier(db, ctx)
    rows = list(
        db.scalars(
            select(WhatsappInquiry)
            .where(WhatsappInquiry.tenant_id == ctx.tenant_id)
            .order_by(WhatsappInquiry.id.desc())
        )
    )
    return [
        {
            "id": r.id,
            "product_id": r.product_id,
            "inquiry_code": r.inquiry_code,
            "buyer_tenant_id": r.buyer_tenant_id,
            "wa_phone": r.wa_phone,
            "unit": r.unit,
            "qty_text": r.qty_text,
            "price_ref_paisa": r.price_ref_paisa,
            "message_text": r.message_text,
            "status": r.status,
            "draft_order_id": r.draft_order_id,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.patch("/market/sellers/inquiries/{inquiry_id}")
def update_inquiry_status(
    inquiry_id: int,
    payload: InquiryStatusIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_seller_active(db, ctx)
    inq = db.get(WhatsappInquiry, inquiry_id)
    if inq is None or inq.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="inquiry not found")
    inq.status = payload.status
    out = {"id": inq.id, "inquiry_code": inq.inquiry_code, "status": inq.status, "draft_order_id": inq.draft_order_id}
    db.commit()
    return out


@router.post("/market/sellers/inquiries/{inquiry_id}/convert", status_code=201)
def convert_inquiry_to_order(
    inquiry_id: int,
    payload: WhatsappInquiryConvertIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    ensure_seller_active(db, ctx)
    subscriptions.ensure_writable(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /market/sellers/inquiries/{inquiry_id}/convert", ctx.tenant_id)
    inq = db.get(WhatsappInquiry, inquiry_id)
    if inq is None or inq.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="inquiry not found")
    if inq.draft_order_id is not None:
        raise HTTPException(status_code=409, detail="inquiry already converted")

    buyer_tid = payload.buyer_tenant_id or inq.buyer_tenant_id
    if buyer_tid is None and payload.buyer_phone:
        row = db.execute(
            text("SELECT tenant_id FROM find_user_by_phone(:p)"),
            {"p": normalize_digits(payload.buyer_phone)},
        ).fetchone()
        if row is not None and row[0] is not None:
            buyer_tid = int(row[0])
    if buyer_tid is None or buyer_tid == ctx.tenant_id:
        raise HTTPException(status_code=422, detail="valid buyer_tenant_id or registered buyer_phone is required")

    unit = payload.unit or inq.unit
    qty_frac = Fraction(payload.qty or inq.qty_text)
    price = payload.price_paisa or db.execute(
        text("SELECT resolve_marketplace_slab_price(:p, :u, :n, :d)"),
        {"p": inq.product_id, "u": unit, "n": qty_frac.numerator, "d": qty_frac.denominator},
    ).scalar() or inq.price_ref_paisa
    if not price or price <= 0:
        raise HTTPException(status_code=422, detail="confirmed positive unit price_paisa is required")

    ltotal = line_total_paisa(qty_frac, price)
    now = utcnow()
    order = Order(
        tenant_id=ctx.tenant_id,
        buyer_tenant_id=buyer_tid,
        state="draft",
        channel="direct",
        suraksha_status="eligible",
        total_paisa=ltotal,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    line = OrderLine(
        order_id=order.id,
        tenant_id=ctx.tenant_id,
        buyer_tenant_id=buyer_tid,
        product_id=inq.product_id,
        unit=unit,
        qty_num=qty_frac.numerator,
        qty_den=qty_frac.denominator,
        price_paisa=price,
        line_total_paisa=ltotal,
        created_at=now,
    )
    db.add(line)
    db.flush()
    inq.draft_order_id = order.id
    inq.status = "converted"
    out = _order_out(order, [line])
    db.commit()
    return out


# ---------- Seller Profile, Logo, Listings & Photos (max 5/product, 5 MB) ----------

@router.get("/market/sellers/me/profile")
def get_my_seller_profile(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_supplier(db, ctx)
    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == ctx.tenant_id))
    if sp is None:
        return {"configured": False}
    hub = db.get(TradeHub, sp.trade_hub_id)
    return {
        "configured": True,
        "slug": sp.slug,
        "trade_hub_slug": hub.slug if hub else "",
        "trade_hub_name": hub.name if hub else "",
        "trust_seal": sp.trust_seal,
        "response_rate_pct": sp.response_rate_pct,
        "delivery_note": sp.delivery_note,
        "is_published": sp.is_published,
        "has_logo": sp.logo_key is not None,
    }


@router.put("/market/sellers/profile")
def upsert_seller_profile(
    payload: SellerProfileIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_supplier(db, ctx)
    hub = db.scalar(select(TradeHub).where(TradeHub.slug == payload.trade_hub_slug))
    if hub is None:
        raise HTTPException(status_code=422, detail="unknown trade_hub_slug")
    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == ctx.tenant_id))
    if sp is None:
        sp = SellerProfile(
            tenant_id=ctx.tenant_id,
            slug=payload.slug,
            trade_hub_id=hub.id,
            delivery_note=payload.delivery_note.strip(),
            is_published=payload.is_published,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(sp)
    else:
        sp.slug = payload.slug
        sp.trade_hub_id = hub.id
        sp.delivery_note = payload.delivery_note.strip()
        sp.is_published = payload.is_published
        sp.updated_at = utcnow()
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="seller slug already taken") from None
    out = {
        "slug": sp.slug,
        "trade_hub_slug": hub.slug,
        "trust_seal": sp.trust_seal,
        "delivery_note": sp.delivery_note,
        "is_published": sp.is_published,
    }
    db.commit()
    return out


@router.post("/market/sellers/logo")
async def upload_seller_logo(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /market/sellers/logo", ctx.tenant_id)
    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == ctx.tenant_id))
    if sp is None:
        raise HTTPException(status_code=404, detail="configure seller profile first")
    raw = await file.read()
    ext, mime = detect_and_verify_image(raw)
    key = seller_logo_key(ctx.tenant_id, ext)
    get_object_store().put(key, raw)
    sp.logo_key = key
    sp.logo_mime_type = mime
    sp.updated_at = utcnow()
    slug = sp.slug
    db.commit()
    return {"slug": slug, "logo_url": f"/market/sellers/{slug}/logo", "mime_type": mime}


@router.get("/market/sellers/products")
def list_seller_products(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    ensure_supplier(db, ctx)
    prods = list(db.scalars(select(Product).where(Product.tenant_id == ctx.tenant_id).order_by(Product.id.desc())))
    return [_seller_product_dict(db, p) for p in prods]


@router.post("/market/sellers/products", status_code=201)
def create_or_update_seller_product(
    payload: SellerProductIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    ensure_seller_active(db, ctx)
    subscriptions.ensure_writable(db, ctx)
    require_idempotency(db, idempotency_key, "POST /market/sellers/products", ctx.tenant_id)
    subscriptions.enforce_sku_cap(db, ctx.tenant_id, {payload.sku.strip()})

    moq = Fraction(payload.moq)
    slug = _slugify(payload.slug or f"{payload.name}-{payload.sku}")
    p = db.scalar(select(Product).where(Product.tenant_id == ctx.tenant_id, Product.sku == payload.sku.strip()))
    if p is None:
        p = Product(
            tenant_id=ctx.tenant_id,
            sku=payload.sku.strip(),
            name=payload.name.strip(),
            title_np=payload.title_np.strip() or None,
            category=payload.category.strip().lower(),
            brand=payload.brand.strip() or None,
            hsn_code=payload.hsn_code.strip() or None,
            slug=slug,
            specs_json=payload.specs_json,
            moq_num=moq.numerator,
            moq_den=moq.denominator,
            indicative_min_paisa=payload.indicative_min_paisa,
            indicative_max_paisa=payload.indicative_max_paisa,
            default_unit=payload.default_unit,
            delivery_note=payload.delivery_note.strip() or None,
            is_published=payload.is_published,
            is_festival_deal=payload.is_festival_deal,
            festival_tag=payload.festival_tag,
            created_at=utcnow(),
        )
        db.add(p)
        db.flush()
    else:
        p.name = payload.name.strip()
        p.title_np = payload.title_np.strip() or None
        p.category = payload.category.strip().lower()
        p.brand = payload.brand.strip() or None
        p.hsn_code = payload.hsn_code.strip() or None
        p.specs_json = payload.specs_json
        p.moq_num = moq.numerator
        p.moq_den = moq.denominator
        p.indicative_min_paisa = payload.indicative_min_paisa
        p.indicative_max_paisa = payload.indicative_max_paisa
        p.default_unit = payload.default_unit
        p.delivery_note = payload.delivery_note.strip() or None
        p.is_published = payload.is_published
        p.is_festival_deal = payload.is_festival_deal
        p.festival_tag = payload.festival_tag
        db.flush()

    if db.scalar(select(ProductUnit).where(ProductUnit.product_id == p.id, ProductUnit.unit == payload.default_unit)) is None:
        db.add(ProductUnit(tenant_id=ctx.tenant_id, product_id=p.id, unit=payload.default_unit, per_base_num=1, per_base_den=1, created_at=utcnow()))

    _sync_slabs(db, ctx.tenant_id, p.id, payload.slabs)
    db.flush()
    out = _seller_product_dict(db, p)
    db.commit()
    return out


@router.patch("/market/sellers/products/{product_id}")
def update_seller_product(
    product_id: int,
    payload: SellerProductIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_seller_active(db, ctx)
    subscriptions.ensure_writable(db, ctx)
    p = db.get(Product, product_id)
    if p is None or p.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="product not found")
    moq = Fraction(payload.moq)
    p.name = payload.name.strip()
    p.title_np = payload.title_np.strip() or None
    p.category = payload.category.strip().lower()
    p.brand = payload.brand.strip() or None
    p.hsn_code = payload.hsn_code.strip() or None
    p.specs_json = payload.specs_json
    p.moq_num = moq.numerator
    p.moq_den = moq.denominator
    p.indicative_min_paisa = payload.indicative_min_paisa
    p.indicative_max_paisa = payload.indicative_max_paisa
    p.default_unit = payload.default_unit
    p.delivery_note = payload.delivery_note.strip() or None
    p.is_published = payload.is_published
    p.is_festival_deal = payload.is_festival_deal
    p.festival_tag = payload.festival_tag
    if payload.slabs:
        _sync_slabs(db, ctx.tenant_id, p.id, payload.slabs)
    db.flush()
    out = _seller_product_dict(db, p)
    db.commit()
    return out


@router.post("/market/sellers/products/{product_id}/images", status_code=201)
async def upload_product_image(
    product_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /market/sellers/products/{product_id}/images", ctx.tenant_id)
    p = db.get(Product, product_id)
    if p is None or p.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="product not found")

    existing = list(
        db.scalars(select(ProductImage).where(ProductImage.product_id == p.id).order_by(ProductImage.sort_order, ProductImage.id))
    )
    if len(existing) >= 5:
        raise HTTPException(status_code=409, detail="maximum 5 images allowed per product")

    raw = await file.read()
    ext, mime = detect_and_verify_image(raw)
    key = product_image_key(ctx.tenant_id, p.id, ext)
    get_object_store().put(key, raw)

    is_first = len(existing) == 0
    im = ProductImage(
        tenant_id=ctx.tenant_id,
        product_id=p.id,
        image_key=key,
        mime_type=mime,
        size_bytes=len(raw),
        sort_order=(max((x.sort_order for x in existing), default=-1) + 1),
        is_primary=is_first,
        created_at=utcnow(),
    )
    db.add(im)
    try:
        db.flush()
    except Exception as exc:
        db.rollback()
        if "max_product_images_reached" in str(exc):
            raise HTTPException(status_code=409, detail="maximum 5 images allowed per product") from None
        raise
    _sync_primary_product_image(db, p)
    out = {"id": im.id, "product_id": p.id, "is_primary": im.is_primary, "sort_order": im.sort_order, "mime_type": im.mime_type}
    db.commit()
    return out


@router.delete("/market/sellers/products/{product_id}/images/{image_id}")
def delete_product_image(
    product_id: int,
    image_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_seller_active(db, ctx)
    p = db.get(Product, product_id)
    im = db.get(ProductImage, image_id)
    if p is None or p.tenant_id != ctx.tenant_id or im is None or im.product_id != p.id:
        raise HTTPException(status_code=404, detail="image not found")
    db.delete(im)
    db.flush()
    _sync_primary_product_image(db, p)
    db.commit()
    return {"deleted": image_id}


@router.patch("/market/sellers/products/{product_id}/images/{image_id}/primary")
def set_primary_product_image(
    product_id: int,
    image_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    ensure_seller_active(db, ctx)
    p = db.get(Product, product_id)
    target = db.get(ProductImage, image_id)
    if p is None or p.tenant_id != ctx.tenant_id or target is None or target.product_id != p.id:
        raise HTTPException(status_code=404, detail="image not found")
    for sibling in db.scalars(select(ProductImage).where(ProductImage.product_id == p.id)):
        sibling.is_primary = sibling.id == target.id
    p.image_key = target.image_key
    db.commit()
    return {"primary_image_id": target.id}


# Parameterized seller storefront routes MUST be registered after static /market/sellers/* routes.
@router.get("/market/sellers/{slug}")
def public_seller_profile(slug: str, db: Session = Depends(get_db)) -> dict:
    s = db.execute(text("SELECT * FROM marketplace_seller_public(:s)"), {"s": slug}).fetchone()
    if s is None:
        raise HTTPException(status_code=404, detail="seller not found")
    prods = db.execute(text("SELECT * FROM marketplace_seller_products(:s)"), {"s": slug}).fetchall()
    return {
        "tenant_id": int(s[0]),
        "slug": s[1],
        "name": s[2],
        "phone": s[3],
        "trust_seal": bool(s[4]),
        "response_rate_pct": int(s[5]),
        "delivery_note": s[6],
        "hub_slug": s[7],
        "hub_name": s[8],
        "has_logo": bool(s[9]),
        "products": [_card_dict(r) for r in prods],
    }


@router.get("/market/sellers/{slug}/logo")
def stream_seller_logo(slug: str, db: Session = Depends(get_db)) -> Response:
    if not SLUG_RE.match(slug.lower()):
        raise HTTPException(status_code=404, detail="logo not found")
    row = db.execute(text("SELECT logo_key, logo_mime_type FROM marketplace_seller_logo_lookup(:s)"), {"s": slug}).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="logo not found")
    store = get_object_store()
    if not store.exists(row[0]):
        raise HTTPException(status_code=404, detail="logo not found")
    raw = store.get(row[0])
    return Response(
        content=raw,
        media_type=row[1] or "image/png",
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/platform/sellers/{tenant_id}/trust-seal")
def set_seller_trust_seal(
    tenant_id: int,
    trust_seal: bool = Query(...),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
) -> dict:
    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == tenant_id))
    if sp is None:
        raise HTTPException(status_code=404, detail="seller profile not found")
    sp.trust_seal = trust_seal
    sp.updated_at = utcnow()
    db.add(
        AuditLog(
            actor_user_id=ctx.user_id,
            actor_tenant_id=tenant_id,
            action="platform.trust_seal",
            target_type="seller_profile",
            target_id=sp.id,
            detail_json={"trust_seal": trust_seal},
            created_at=utcnow(),
        )
    )
    out = {"tenant_id": tenant_id, "slug": sp.slug, "trust_seal": sp.trust_seal}
    db.commit()
    return out


# ---------- Persistent B2B Bulk Cart & Checkout ----------

def _cart_view_payload(db: Session, tenant_id: int, viewer_verified: bool) -> dict:
    rows = list(db.scalars(select(CartItem).where(CartItem.tenant_id == tenant_id).order_by(CartItem.id)))
    groups_map: dict[int, dict] = {}
    total_items = 0
    grand_total: int | None = 0 if viewer_verified else None

    for item in rows:
        meta = db.execute(
            text(
                "SELECT supplier_tenant_id, seller_slug, seller_name, seller_phone, "
                "product_slug, sku, name, title_np, moq_num, moq_den, "
                "indicative_min_paisa, indicative_max_paisa, primary_image_id, resolved_price_paisa "
                "FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"
            ),
            {
                "pid": item.product_id,
                "u": item.unit,
                "qn": item.qty_num,
                "qd": item.qty_den,
                "vid": tenant_id,
            },
        ).fetchone()
        if meta is None:
            continue
        sup_id = int(meta[0])
        qty_frac = Fraction(item.qty_num, item.qty_den)
        moq_frac = Fraction(int(meta[8]), int(meta[9]))
        unit_price = int(meta[13]) if meta[13] is not None else None
        line_total = line_total_paisa(qty_frac, unit_price) if unit_price is not None else None
        grp = groups_map.setdefault(
            sup_id,
            {
                "supplier_tenant_id": sup_id,
                "seller_slug": meta[1],
                "seller_name": meta[2],
                "seller_phone": meta[3],
                "subtotal_paisa": 0 if viewer_verified else None,
                "items": [],
            },
        )
        grp["items"].append(
            {
                "id": item.id,
                "product_id": item.product_id,
                "product_slug": meta[4],
                "sku": meta[5],
                "name": meta[6],
                "title_np": meta[7],
                "unit": item.unit,
                "qty": frac_str(item.qty_num, item.qty_den),
                "moq": frac_str(int(meta[8]), int(meta[9])),
                "meets_moq": qty_frac >= moq_frac,
                "indicative_min_paisa": meta[10],
                "indicative_max_paisa": meta[11],
                "primary_image_id": int(meta[12]) if meta[12] is not None else None,
                "unit_price_paisa": unit_price,
                "line_total_paisa": line_total,
            }
        )
        total_items += 1
        if viewer_verified:
            if line_total is not None and grp["subtotal_paisa"] is not None:
                grp["subtotal_paisa"] += line_total
            else:
                grp["subtotal_paisa"] = None
            if line_total is not None and grand_total is not None:
                grand_total += line_total
            else:
                grand_total = None

    return {
        "total_items": total_items,
        "kyc_verified": viewer_verified,
        "grand_total_paisa": grand_total,
        "suppliers": list(groups_map.values()),
    }


@router.get("/market/cart")
def get_cart(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    return _cart_view_payload(db, tenant.id, tenant.kyc_status == "verified")


@router.post("/market/cart/items", status_code=201)
def add_to_cart(
    payload: CartItemAddIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    qty = Fraction(payload.qty)
    meta = db.execute(
        text(
            "SELECT supplier_tenant_id, moq_num, moq_den "
            "FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"
        ),
        {
            "pid": payload.product_id,
            "u": payload.unit,
            "qn": qty.numerator,
            "qd": qty.denominator,
            "vid": tenant.id,
        },
    ).fetchone()
    if meta is None:
        raise HTTPException(status_code=404, detail="published product not found")
    if int(meta[0]) == tenant.id:
        raise HTTPException(status_code=422, detail="cannot add own catalog product to buyer cart")
    moq = Fraction(int(meta[1]), int(meta[2]))
    if qty < moq:
        raise HTTPException(status_code=422, detail=f"minimum order quantity is {frac_str(moq.numerator, moq.denominator)} {payload.unit}")

    existing = db.scalar(
        select(CartItem).where(
            CartItem.tenant_id == tenant.id,
            CartItem.product_id == payload.product_id,
            CartItem.unit == payload.unit,
        )
    )
    if existing is not None:
        existing.qty_num = qty.numerator
        existing.qty_den = qty.denominator
        existing.updated_at = utcnow()
    else:
        db.add(
            CartItem(
                tenant_id=tenant.id,
                product_id=payload.product_id,
                unit=payload.unit,
                qty_num=qty.numerator,
                qty_den=qty.denominator,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    db.flush()
    out = _cart_view_payload(db, tenant.id, tenant.kyc_status == "verified")
    db.commit()
    return out


@router.patch("/market/cart/items/{item_id}")
def update_cart_item(
    item_id: int,
    payload: CartItemUpdateIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    item = db.get(CartItem, item_id)
    if item is None or item.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="cart item not found")
    qty = Fraction(payload.qty)
    meta = db.execute(
        text("SELECT moq_num, moq_den FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"),
        {"pid": item.product_id, "u": item.unit, "qn": qty.numerator, "qd": qty.denominator, "vid": tenant.id},
    ).fetchone()
    if meta is not None:
        moq = Fraction(int(meta[0]), int(meta[1]))
        if qty < moq:
            raise HTTPException(status_code=422, detail=f"minimum order quantity is {frac_str(moq.numerator, moq.denominator)}")
    item.qty_num = qty.numerator
    item.qty_den = qty.denominator
    item.updated_at = utcnow()
    db.flush()
    out = _cart_view_payload(db, tenant.id, tenant.kyc_status == "verified")
    db.commit()
    return out


@router.delete("/market/cart/items/{item_id}")
def delete_cart_item(
    item_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    item = db.get(CartItem, item_id)
    if item is None or item.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="cart item not found")
    db.delete(item)
    db.flush()
    out = _cart_view_payload(db, tenant.id, tenant.kyc_status == "verified")
    db.commit()
    return out


@router.post("/market/cart/checkout", status_code=201)
def checkout_cart(
    payload: CartCheckoutIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    if tenant.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="kyc_required: verify PAN to place wholesale orders")
    require_idempotency(db, idempotency_key, "POST /market/cart/checkout", tenant.id)

    addr_text = (payload.delivery_address_text or "").strip()
    if payload.address_id is not None:
        addr = db.get(BuyerAddress, payload.address_id)
        if addr is None or addr.tenant_id != tenant.id:
            raise HTTPException(status_code=404, detail="delivery address not found")
        addr_text = f"{addr.label}: {addr.address_line}, {addr.district} ({addr.contact_phone})"

    items = list(db.scalars(select(CartItem).where(CartItem.tenant_id == tenant.id).order_by(CartItem.id).with_for_update()))
    if not items:
        raise HTTPException(status_code=422, detail="cart is empty")

    grouped: dict[int, list[tuple[CartItem, int, int]]] = defaultdict(list)
    for item in items:
        meta = db.execute(
            text("SELECT supplier_tenant_id, moq_num, moq_den FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"),
            {"pid": item.product_id, "u": item.unit, "qn": item.qty_num, "qd": item.qty_den, "vid": tenant.id},
        ).fetchone()
        if meta is None:
            raise HTTPException(status_code=422, detail=f"product {item.product_id} is no longer published")
        sup_id = int(meta[0])
        if payload.supplier_tenant_id is not None and sup_id != payload.supplier_tenant_id:
            continue
        if sup_id == tenant.id:
            raise HTTPException(status_code=422, detail="cannot checkout own tenant products")
        qty = Fraction(item.qty_num, item.qty_den)
        moq = Fraction(int(meta[1]), int(meta[2]))
        if qty < moq:
            raise HTTPException(status_code=422, detail=f"product {item.product_id} below MOQ")
        price = db.execute(
            text("SELECT resolve_marketplace_slab_price(:pid, :u, :qn, :qd)"),
            {"pid": item.product_id, "u": item.unit, "qn": item.qty_num, "qd": item.qty_den},
        ).scalar()
        if price is None or price <= 0:
            raise HTTPException(status_code=422, detail=f"no wholesale slab rate for product {item.product_id} in {item.unit}")
        lt = line_total_paisa(qty, int(price))
        grouped[sup_id].append((item, int(price), lt))

    if not grouped:
        raise HTTPException(status_code=422, detail="no matching cart items for checkout")

    now = utcnow()
    created_orders: list[dict] = []
    for sup_id, entries in grouped.items():
        subscriptions.ensure_supplier_writable(db, sup_id)
        order = Order(
            tenant_id=sup_id,
            buyer_tenant_id=tenant.id,
            state="draft",
            channel="direct",
            delivery_address_text=addr_text or None,
            suraksha_status="eligible",
            total_paisa=sum(x[2] for x in entries),
            created_at=now,
            updated_at=now,
        )
        db.add(order)
        db.flush()
        lines_out: list[OrderLine] = []
        for item, price, lt in entries:
            ol = OrderLine(
                order_id=order.id,
                tenant_id=sup_id,
                buyer_tenant_id=tenant.id,
                product_id=item.product_id,
                unit=item.unit,
                qty_num=item.qty_num,
                qty_den=item.qty_den,
                price_paisa=price,
                line_total_paisa=lt,
                created_at=now,
            )
            db.add(ol)
            lines_out.append(ol)
            db.delete(item)
        db.flush()
        created_orders.append(_order_out(order, lines_out))

    db.commit()
    return {"orders": created_orders}


@router.post("/market/orders/direct", status_code=201)
def create_direct_bulk_order(
    payload: DirectBulkOrderIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    if tenant.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="kyc_required: verify PAN to place wholesale orders")
    require_idempotency(db, idempotency_key, "POST /market/orders/direct", tenant.id)

    qty = Fraction(payload.qty)
    meta = db.execute(
        text("SELECT supplier_tenant_id, moq_num, moq_den FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"),
        {"pid": payload.product_id, "u": payload.unit, "qn": qty.numerator, "qd": qty.denominator, "vid": tenant.id},
    ).fetchone()
    if meta is None:
        raise HTTPException(status_code=404, detail="published product not found")
    sup_id = int(meta[0])
    if sup_id == tenant.id:
        raise HTTPException(status_code=422, detail="cannot order from own tenant")
    moq = Fraction(int(meta[1]), int(meta[2]))
    if qty < moq:
        raise HTTPException(status_code=422, detail=f"minimum order quantity is {frac_str(moq.numerator, moq.denominator)} {payload.unit}")

    subscriptions.ensure_supplier_writable(db, sup_id)
    price = db.execute(
        text("SELECT resolve_marketplace_slab_price(:pid, :u, :qn, :qd)"),
        {"pid": payload.product_id, "u": payload.unit, "qn": qty.numerator, "qd": qty.denominator},
    ).scalar()
    if price is None or price <= 0:
        raise HTTPException(status_code=422, detail="no wholesale slab rate matches this quantity")

    ltotal = line_total_paisa(qty, int(price))
    now = utcnow()
    order = Order(
        tenant_id=sup_id,
        buyer_tenant_id=tenant.id,
        state="draft",
        channel="direct",
        delivery_address_text=(payload.delivery_address_text or "").strip() or None,
        suraksha_status="eligible",
        total_paisa=ltotal,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    ol = OrderLine(
        order_id=order.id,
        tenant_id=sup_id,
        buyer_tenant_id=tenant.id,
        product_id=payload.product_id,
        unit=payload.unit,
        qty_num=qty.numerator,
        qty_den=qty.denominator,
        price_paisa=int(price),
        line_total_paisa=ltotal,
        created_at=now,
    )
    db.add(ol)
    db.flush()
    out = _order_out(order, [ol])
    db.commit()
    return out


# ---------- Saved Buyer Addresses ----------

@router.get("/market/addresses")
def list_addresses(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    tenant = ensure_buyer(db, ctx)
    hubs = {h.id: h for h in db.scalars(select(TradeHub))}
    addrs = list(
        db.scalars(
            select(BuyerAddress)
            .where(BuyerAddress.tenant_id == tenant.id)
            .order_by(BuyerAddress.is_default.desc(), BuyerAddress.id.desc())
        )
    )
    return [
        _address_out(a, hubs[a.hub_id].slug if a.hub_id in hubs else None, hubs[a.hub_id].name if a.hub_id in hubs else None)
        for a in addrs
    ]


@router.post("/market/addresses", status_code=201)
def create_address(
    payload: BuyerAddressIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    hub = db.scalar(select(TradeHub).where(TradeHub.slug == payload.hub_slug)) if payload.hub_slug else None
    if payload.is_default:
        for existing in db.scalars(select(BuyerAddress).where(BuyerAddress.tenant_id == tenant.id)):
            existing.is_default = False
    now = utcnow()
    addr = BuyerAddress(
        tenant_id=tenant.id,
        label=payload.label.strip(),
        district=payload.district.strip(),
        hub_id=hub.id if hub else None,
        address_line=payload.address_line.strip(),
        contact_phone=payload.contact_phone,
        is_default=payload.is_default,
        created_at=now,
        updated_at=now,
    )
    db.add(addr)
    db.flush()
    out = _address_out(addr, hub.slug if hub else None, hub.name if hub else None)
    db.commit()
    return out


@router.patch("/market/addresses/{address_id}/default")
def set_default_address(
    address_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    target = db.get(BuyerAddress, address_id)
    if target is None or target.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="address not found")
    for a in db.scalars(select(BuyerAddress).where(BuyerAddress.tenant_id == tenant.id)):
        a.is_default = a.id == target.id
    out = _address_out(target)
    db.commit()
    return out


@router.delete("/market/addresses/{address_id}")
def delete_address(
    address_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    target = db.get(BuyerAddress, address_id)
    if target is None or target.tenant_id != tenant.id:
        raise HTTPException(status_code=404, detail="address not found")
    db.delete(target)
    db.commit()
    return {"deleted": address_id}


# ---------- RFQs & Multi-Quote Reverse Marketplace (max 7 quotes/RFQ) ----------

@router.get("/market/rfqs")
def list_rfqs(
    scope: str = Query(default="mine"),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    if scope == "open":
        ensure_supplier(db, ctx)
        rows = db.execute(text("SELECT * FROM marketplace_open_rfqs()")).fetchall()
        return [
            {
                "id": int(r[0]),
                "buyer_tenant_id": int(r[1]),
                "product_id": r[2],
                "category": r[3],
                "title": r[4],
                "unit": r[5],
                "qty": frac_str(int(r[6]), int(r[7])),
                "target_price_paisa": r[8],
                "hub_slug": r[9],
                "hub_name": r[10],
                "notes": r[11],
                "state": r[12],
                "quote_count": int(r[13]),
                "created_at": r[14].isoformat(),
            }
            for r in rows
            if int(r[1]) != ctx.tenant_id
        ]

    tenant = ensure_buyer(db, ctx)
    hubs = {h.id: h for h in db.scalars(select(TradeHub))}
    rfqs = list(db.scalars(select(Rfq).where(Rfq.tenant_id == tenant.id).order_by(Rfq.id.desc())))
    out = []
    for r in rfqs:
        qcount = len(list(db.scalars(select(RfqQuote.id).where(RfqQuote.rfq_id == r.id))))
        hub = hubs.get(r.trade_hub_id)
        out.append(
            {
                "id": r.id,
                "product_id": r.product_id,
                "category": r.category,
                "title": r.title,
                "unit": r.unit,
                "qty": frac_str(r.qty_num, r.qty_den),
                "target_price_paisa": r.target_price_paisa,
                "hub_slug": hub.slug if hub else "",
                "hub_name": hub.name if hub else "",
                "notes": r.notes,
                "state": r.state,
                "quote_count": qcount,
                "created_at": r.created_at.isoformat(),
            }
        )
    return out


@router.post("/market/rfqs", status_code=201)
def create_rfq(
    payload: RfqCreateIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    require_idempotency(db, idempotency_key, "POST /market/rfqs", tenant.id)
    hub = db.scalar(select(TradeHub).where(TradeHub.slug == payload.trade_hub_slug))
    if hub is None:
        raise HTTPException(status_code=422, detail="unknown trade_hub_slug")
    qty = Fraction(payload.qty)
    now = utcnow()
    rfq = Rfq(
        tenant_id=tenant.id,
        product_id=payload.product_id,
        category=payload.category.strip().lower(),
        title=payload.title.strip(),
        unit=payload.unit,
        qty_num=qty.numerator,
        qty_den=qty.denominator,
        target_price_paisa=payload.target_price_paisa,
        trade_hub_id=hub.id,
        notes=payload.notes.strip(),
        state="open",
        created_at=now,
        updated_at=now,
    )
    db.add(rfq)
    db.flush()
    out = {
        "id": rfq.id,
        "product_id": rfq.product_id,
        "category": rfq.category,
        "title": rfq.title,
        "unit": rfq.unit,
        "qty": frac_str(rfq.qty_num, rfq.qty_den),
        "target_price_paisa": rfq.target_price_paisa,
        "hub_slug": hub.slug,
        "hub_name": hub.name,
        "notes": rfq.notes,
        "state": rfq.state,
        "quote_count": 0,
        "created_at": rfq.created_at.isoformat(),
    }
    db.commit()
    return out


@router.get("/market/rfqs/{rfq_id}")
def get_rfq_detail(
    rfq_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    rfq = db.get(Rfq, rfq_id)
    if rfq is None:
        # Supplier with an open marketplace RFQ? Let active sellers read anonymized RFQ summary cleanly.
        summary = db.execute(text("SELECT * FROM marketplace_rfq_summary(:r)"), {"r": rfq_id}).fetchone()
        if summary is None:
            raise HTTPException(status_code=404, detail="rfq not found")
        ensure_supplier(db, ctx)
        my_q = db.scalar(select(RfqQuote).where(RfqQuote.rfq_id == rfq_id, RfqQuote.tenant_id == ctx.tenant_id))
        return {
            "id": int(summary[0]),
            "viewer_role": "seller",
            "product_id": summary[2],
            "unit": summary[3],
            "qty": frac_str(int(summary[4]), int(summary[5])),
            "state": summary[6],
            "quote_count": int(summary[7]),
            "quotes": [
                {
                    "id": my_q.id,
                    "supplier_tenant_id": my_q.tenant_id,
                    "unit": my_q.unit,
                    "qty": frac_str(my_q.qty_num, my_q.qty_den),
                    "unit_price_paisa": my_q.unit_price_paisa,
                    "total_paisa": my_q.total_paisa,
                    "delivery_days": my_q.delivery_days,
                    "notes": my_q.notes,
                    "state": my_q.state,
                }
            ] if my_q else [],
        }

    sup_names = {int(r[0]): r[1] for r in db.execute(text("SELECT id, name FROM supplier_directory()")).fetchall()}
    quotes = list(db.scalars(select(RfqQuote).where(RfqQuote.rfq_id == rfq.id).order_by(RfqQuote.id)))
    hub = db.get(TradeHub, rfq.trade_hub_id)
    return {
        "id": rfq.id,
        "viewer_role": "buyer",
        "product_id": rfq.product_id,
        "category": rfq.category,
        "title": rfq.title,
        "unit": rfq.unit,
        "qty": frac_str(rfq.qty_num, rfq.qty_den),
        "target_price_paisa": rfq.target_price_paisa,
        "hub_slug": hub.slug if hub else "",
        "hub_name": hub.name if hub else "",
        "notes": rfq.notes,
        "state": rfq.state,
        "quote_count": len(quotes),
        "quotes": [
            {
                "id": q.id,
                "supplier_tenant_id": q.tenant_id,
                "supplier_name": sup_names.get(q.tenant_id, f"Supplier #{q.tenant_id}"),
                "unit": q.unit,
                "qty": frac_str(q.qty_num, q.qty_den),
                "unit_price_paisa": q.unit_price_paisa,
                "total_paisa": q.total_paisa,
                "delivery_days": q.delivery_days,
                "notes": q.notes,
                "state": q.state,
            }
            for q in quotes
        ],
    }


@router.post("/market/rfqs/{rfq_id}/quotes", status_code=201)
def submit_rfq_quote(
    rfq_id: int,
    payload: RfqQuoteIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    ensure_seller_active(db, ctx)
    subscriptions.ensure_writable(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /market/rfqs/{rfq_id}/quotes", ctx.tenant_id)

    summary = db.execute(text("SELECT * FROM marketplace_rfq_summary(:r)"), {"r": rfq_id}).fetchone()
    if summary is None:
        raise HTTPException(status_code=404, detail="rfq not found")
    buyer_tid = int(summary[1])
    if buyer_tid == ctx.tenant_id:
        raise HTTPException(status_code=403, detail="cannot quote your own RFQ")
    if summary[6] not in ("open", "quoted"):
        raise HTTPException(status_code=409, detail="rfq is no longer open for quotes")
    if int(summary[7]) >= 7:
        raise HTTPException(status_code=409, detail="rfq quote cap reached (max 7 quotes)")

    unit = payload.unit or summary[3]
    if unit != summary[3]:
        raise HTTPException(status_code=422, detail=f"quote unit must match RFQ unit ({summary[3]})")
    qty = Fraction(payload.qty) if payload.qty else Fraction(int(summary[4]), int(summary[5]))
    total_paisa = line_total_paisa(qty, payload.unit_price_paisa)

    q = RfqQuote(
        rfq_id=rfq_id,
        tenant_id=ctx.tenant_id,
        buyer_tenant_id=buyer_tid,
        unit=unit,
        qty_num=qty.numerator,
        qty_den=qty.denominator,
        unit_price_paisa=payload.unit_price_paisa,
        total_paisa=total_paisa,
        delivery_days=payload.delivery_days,
        notes=payload.notes.strip(),
        state="submitted",
        created_at=utcnow(),
    )
    db.add(q)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="already quoted this RFQ") from None
    except Exception as exc:
        db.rollback()
        if "rfq_quote_cap_reached" in str(exc):
            raise HTTPException(status_code=409, detail="rfq quote cap reached (max 7 quotes)") from None
        raise
    db.execute(text("SELECT marketplace_rfq_mark_quoted(:r)"), {"r": rfq_id})
    out = {
        "id": q.id,
        "rfq_id": q.rfq_id,
        "supplier_tenant_id": q.tenant_id,
        "unit": q.unit,
        "qty": frac_str(q.qty_num, q.qty_den),
        "unit_price_paisa": q.unit_price_paisa,
        "total_paisa": q.total_paisa,
        "delivery_days": q.delivery_days,
        "state": q.state,
    }
    db.commit()
    return out


@router.post("/market/rfqs/{rfq_id}/quotes/{quote_id}/accept", status_code=201)
def accept_rfq_quote(
    rfq_id: int,
    quote_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    tenant = ensure_buyer(db, ctx)
    if tenant.kyc_status != "verified":
        raise HTTPException(status_code=403, detail="kyc_required: verify PAN to accept wholesale quotes")
    require_idempotency(db, idempotency_key, f"POST /market/rfqs/{rfq_id}/quotes/{quote_id}/accept", tenant.id)

    rfq = db.scalar(select(Rfq).where(Rfq.id == rfq_id, Rfq.tenant_id == tenant.id).with_for_update())
    if rfq is None:
        raise HTTPException(status_code=404, detail="rfq not found")
    if rfq.state not in ("open", "quoted"):
        raise HTTPException(status_code=409, detail="rfq already awarded or closed")

    quotes = list(db.scalars(select(RfqQuote).where(RfqQuote.rfq_id == rfq.id).with_for_update()))
    winner = next((q for q in quotes if q.id == quote_id), None)
    if winner is None:
        raise HTTPException(status_code=404, detail="quote not found")
    if winner.tenant_id == tenant.id:
        raise HTTPException(status_code=403, detail="cannot accept own quote")

    subscriptions.ensure_supplier_writable(db, winner.tenant_id)
    now = utcnow()
    for q in quotes:
        q.state = "accepted" if q.id == winner.id else "rejected"
    rfq.state = "awarded"
    rfq.updated_at = now

    order = Order(
        tenant_id=winner.tenant_id,
        buyer_tenant_id=tenant.id,
        state="draft",
        channel="rfq",
        suraksha_status="eligible",
        total_paisa=winner.total_paisa,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    lines_out: list[OrderLine] = []
    if rfq.product_id is not None:
        ol = OrderLine(
            order_id=order.id,
            tenant_id=winner.tenant_id,
            buyer_tenant_id=tenant.id,
            product_id=rfq.product_id,
            unit=winner.unit,
            qty_num=winner.qty_num,
            qty_den=winner.qty_den,
            price_paisa=winner.unit_price_paisa,
            line_total_paisa=winner.total_paisa,
            created_at=now,
        )
        db.add(ol)
        lines_out.append(ol)
        db.flush()
    out = _order_out(order, lines_out)
    db.commit()
    return out


# ---------- Live Order Tracking & Buyer B2B Dashboard ----------

@router.get("/market/orders/{order_id}/tracking")
def track_order(
    order_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(get_current_user),
) -> dict:
    row = db.execute(
        text("SELECT * FROM marketplace_order_tracking(:oid, :vid, :adm)"),
        {"oid": order_id, "vid": ctx.tenant_id or 0, "adm": ctx.is_admin},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="order not found")

    state = row[1]
    cons_id = row[12]
    vcts_ack = row[15]
    pod_verified_at = row[17]
    load_state = row[19]
    sealed_at = row[22]
    departed_at = row[23]
    delivered_at = row[25]
    checkposts = row[28] or []

    stages = [
        {"key": "placed", "label": "Order Placed", "done": True, "at": row[10].isoformat()},
        {"key": "confirmed", "label": "Supplier Confirmed", "done": state == "confirmed", "at": row[11].isoformat() if state == "confirmed" else None},
        {"key": "packed", "label": "Consignment Booked", "done": cons_id is not None, "at": row[14].isoformat() if row[14] else None},
        {"key": "sealed_vcts", "label": "Truck Loaded & VCTS Sealed", "done": bool(vcts_ack or sealed_at), "at": (row[16] or sealed_at).isoformat() if (row[16] or sealed_at) else None},
        {"key": "in_transit", "label": "In Transit", "done": load_state in ("in_transit", "delivered_pending_verification", "delivered") or bool(checkposts), "at": departed_at.isoformat() if departed_at else None},
        {"key": "delivered", "label": "Delivered (Photo + OTP POD)", "done": bool(pod_verified_at or load_state == "delivered"), "at": (pod_verified_at or delivered_at).isoformat() if (pod_verified_at or delivered_at) else None},
    ]

    return {
        "order_id": int(row[0]),
        "state": state,
        "channel": row[2],
        "supplier_tenant_id": int(row[3]),
        "supplier_name": row[4],
        "seller_slug": row[5],
        "buyer_tenant_id": int(row[6]),
        "total_paisa": int(row[7]),
        "delivery_address_text": row[8],
        "suraksha_status": row[9],
        "consignment_id": int(cons_id) if cons_id is not None else None,
        "freight_status": row[13],
        "vcts_ack_number": vcts_ack,
        "load_id": int(row[18]) if row[18] is not None else None,
        "load_state": load_state,
        "vehicle_no": row[20],
        "carrier_name": row[21],
        "bilty_doc_id": int(row[26]) if row[26] is not None else None,
        "pod_photo_doc_id": int(row[27]) if row[27] is not None else None,
        "checkposts": checkposts,
        "stages": stages,
    }


@router.get("/market/dashboard")
def buyer_dashboard(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    recent_rows = db.execute(
        text("SELECT * FROM marketplace_buyer_recent_orders(:bid, 12)"),
        {"bid": tenant.id},
    ).fetchall()
    recent_orders = [
        {
            "order_id": int(r[0]),
            "state": r[1],
            "channel": r[2],
            "supplier_tenant_id": int(r[3]),
            "supplier_name": r[4],
            "seller_slug": r[5],
            "total_paisa": int(r[6]),
            "suraksha_status": r[7],
            "freight_status": r[8],
            "vcts_ack_number": r[9],
            "load_state": r[10],
            "pod_verified": r[11] is not None,
            "created_at": r[12].isoformat(),
        }
        for r in recent_rows
    ]

    rfqs = list(db.scalars(select(Rfq).where(Rfq.tenant_id == tenant.id).order_by(Rfq.id.desc()).limit(10)))
    rfqs_out = []
    for rfq in rfqs:
        qcount = len(list(db.scalars(select(RfqQuote.id).where(RfqQuote.rfq_id == rfq.id))))
        rfqs_out.append(
            {
                "id": rfq.id,
                "title": rfq.title,
                "category": rfq.category,
                "qty": frac_str(rfq.qty_num, rfq.qty_den),
                "unit": rfq.unit,
                "state": rfq.state,
                "quote_count": qcount,
                "created_at": rfq.created_at.isoformat(),
            }
        )

    cart_count = len(list(db.scalars(select(CartItem.id).where(CartItem.tenant_id == tenant.id))))
    addr_count = len(list(db.scalars(select(BuyerAddress.id).where(BuyerAddress.tenant_id == tenant.id))))
    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == tenant.id))

    # Quick-reorder candidates from buyer's recent lines (via SECURITY DEFINER metadata check)
    recent_lines = list(
        db.scalars(
            select(OrderLine)
            .where(OrderLine.buyer_tenant_id == tenant.id)
            .order_by(OrderLine.id.desc())
            .limit(20)
        )
    )
    reorder_items: list[dict] = []
    seen_prods: set[int] = set()
    for ol in recent_lines:
        if ol.product_id in seen_prods:
            continue
        meta = db.execute(
            text(
                "SELECT product_slug, name, title_np, seller_name, primary_image_id, resolved_price_paisa "
                "FROM marketplace_cart_item_view(:pid, :u, :qn, :qd, :vid)"
            ),
            {"pid": ol.product_id, "u": ol.unit, "qn": ol.qty_num, "qd": ol.qty_den, "vid": tenant.id},
        ).fetchone()
        if meta is None:
            continue
        seen_prods.add(ol.product_id)
        reorder_items.append(
            {
                "product_id": ol.product_id,
                "slug": meta[0],
                "name": meta[1],
                "title_np": meta[2],
                "seller_name": meta[3],
                "unit": ol.unit,
                "qty": frac_str(ol.qty_num, ol.qty_den),
                "primary_image_id": int(meta[4]) if meta[4] is not None else None,
                "unit_price_paisa": int(meta[5]) if meta[5] is not None else None,
            }
        )
        if len(reorder_items) >= 6:
            break

    return {
        "tenant_id": tenant.id,
        "business_name": tenant.name,
        "kyc_status": tenant.kyc_status,
        "can_buy": bool(tenant.can_buy or tenant.kind == "wholesaler"),
        "can_sell": bool(tenant.can_sell or tenant.kind == "supplier"),
        "trust_seal": bool(sp.trust_seal) if sp else False,
        "cart_count": cart_count,
        "address_count": addr_count,
        "active_order_count": sum(1 for o in recent_orders if o["load_state"] != "delivered"),
        "recent_orders": recent_orders,
        "recent_rfqs": rfqs_out,
        "quick_reorder": reorder_items,
    }
