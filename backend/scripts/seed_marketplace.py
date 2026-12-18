"""Idempotent Nepal B2B Marketplace & Catalog Seeder (18+ products, 5 hubs, MinIO/ObjectStore photos).

Run inside backend container or dev shell:
    uv run python scripts/seed_marketplace.py

Safe to re-run: looks up tenants, users, seller profiles, products, slabs, and
images by natural keys so nothing is duplicated. Keeps anchor corridor supplier
(9801000001) at its exact 10 SKUs for corridor E2E while publishing 18+ rich
marketplace SKUs across all 5 Nepal trade hubs with crisp locally-generated
PNG product images and seller logos.
"""

import io
import os
import re
import sys
import uuid
from datetime import timedelta
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.money import SAAS_PRICES_PAISA
from app.core.storage import get_object_store
from app.core.timeutil import utcnow
from app.modules.catalog_orders.models import Product, ProductUnit
from app.modules.identity.models import SellerContract, Tenant, User
from app.modules.identity.passwords import hash_password
from app.modules.identity.terms import SELLER_CONTRACT_VERSION, TERMS_SHA256
from app.modules.marketplace.models import (
    BuyerAddress,
    MarketplaceSlab,
    ProductImage,
    Rfq,
    RfqQuote,
    SellerProfile,
    TradeHub,
)
from app.modules.subscriptions.models import TenantSubscription

DEFAULT_OWNER_URL = "postgresql+psycopg://b2b_user:user@127.0.0.1:5432/himagiri_dev"
OWNER_URL = os.environ.get("HIMAGIRI_DB_OWNER_URL", DEFAULT_OWNER_URL)
FONTS_DIR = Path(__file__).resolve().parents[1] / "app" / "modules" / "compliance" / "fonts"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        FONTS_DIR / ("NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf"),
        FONTS_DIR / "NotoSansDevanagari-Regular.ttf",
    ]
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


_CATEGORY_THEMES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], str]] = {
    "wires": ((15, 23, 42), (217, 119, 6), "COPPER CABLE"),
    "pipes": ((12, 74, 110), (14, 165, 233), "PRESSURE PIPE"),
    "steel": ((39, 39, 42), (239, 68, 68), "FE-500D STEEL"),
    "switchgear": ((30, 41, 59), (16, 185, 129), "CIRCUIT GUARD"),
    "fasteners": ((24, 24, 27), (245, 158, 11), "HEAVY FASTENER"),
    "electricals": ((17, 24, 39), (56, 189, 248), "PRO LIGHTING"),
}


def _render_product_png(
    *,
    category: str,
    title: str,
    brand: str,
    sku: str,
    hub: str,
    variant: int = 0,
) -> bytes:
    bg_dark, accent, label = _CATEGORY_THEMES.get(category, ((15, 23, 42), (217, 119, 6), "B2B SUPPLY"))
    w, h = 720, 540
    img = Image.new("RGB", (w, h), (248, 250, 252) if variant == 1 else (241, 245, 249))
    draw = ImageDraw.Draw(img)

    # Top header banner
    draw.rectangle((0, 0, w, 92), fill=bg_dark)
    draw.rectangle((0, 88, w, 96), fill=accent)

    font_tag = _load_font(20, bold=True)
    font_title = _load_font(24, bold=True)
    font_meta = _load_font(18, bold=False)

    draw.text((32, 26), f"{brand.upper()}  •  {label}", fill=(255, 255, 255), font=font_tag)
    draw.text((w - 190, 28), hub.upper(), fill=accent, font=font_tag)

    # Central technical product illustration card
    cx, cy = w // 2, 278
    draw.rounded_rectangle((110, 126, w - 110, 426), radius=24, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
    if category == "wires":
        for r in (106, 86, 66, 46):
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=accent if r != 66 else bg_dark, width=10)
        draw.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill=(241, 245, 249), outline=(148, 163, 184), width=3)
    elif category == "pipes":
        for idx, offset in enumerate((-48, 0, 48)):
            col = accent if idx % 2 == 0 else bg_dark
            draw.rounded_rectangle((190, cy + offset - 18, 530, cy + offset + 18), radius=16, fill=col)
            draw.ellipse((505, cy + offset - 18, 535, cy + offset + 18), fill=(226, 232, 240), outline=bg_dark, width=3)
    elif category == "steel":
        for idx, dy in enumerate((-44, 0, 44)):
            draw.rounded_rectangle((175, cy + dy - 12, 545, cy + dy + 12), radius=6, fill=(71, 85, 105))
            for rx in range(195, 535, 26):
                draw.line((rx, cy + dy - 12, rx + 10, cy + dy + 12), fill=accent if idx == 1 else (148, 163, 184), width=4)
    elif category == "switchgear":
        for bx in (215, 310, 405):
            draw.rounded_rectangle((bx, 185, bx + 84, 365), radius=8, fill=(241, 245, 249), outline=bg_dark, width=3)
            draw.rectangle((bx + 20, 245, bx + 64, 285), fill=accent)
            draw.ellipse((bx + 36, 325, bx + 48, 337), fill=bg_dark)
    else:
        for gx in (225, 360, 495):
            draw.regular_polygon((gx, cy, 42), n_sides=6, fill=accent if gx == 360 else bg_dark, outline=(255, 255, 255))
            draw.ellipse((gx - 14, cy - 14, gx + 14, cy + 14), fill=(255, 255, 255))

    # Footer bar
    draw.rectangle((0, 452, w, h), fill=(255, 255, 255))
    draw.line((0, 452, w, 452), fill=(226, 232, 240), width=2)
    short_title = title[:46] + ("..." if len(title) > 46 else "")
    draw.text((32, 464), short_title, fill=(15, 23, 42), font=font_title)
    view_tag = "PRIMARY PACKSHOT" if variant == 0 else "BULK BUNDLE SPEC"
    draw.text((32, 498), f"SKU: {sku}  |  {view_tag}  |  HIMAGIRI B2B VERIFIED", fill=(71, 85, 105), font=font_meta)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _render_logo_png(initials: str, accent: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (256, 256), accent)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((16, 16, 240, 240), radius=36, fill=(15, 23, 42), outline=(255, 255, 255), width=6)
    font = _load_font(84, bold=True)
    draw.text((62, 76), initials[:2].upper(), fill=(255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _slugify(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-")[:90]


def _ensure_demo_user_with_password(
    db: Session,
    *,
    phone: str,
    full_name: str,
    role: str,
    tenant_id: int | None,
    pw_hash: str,
) -> User:
    u = db.scalar(select(User).where(User.phone == phone))
    if u is None:
        u = User(
            tenant_id=tenant_id,
            phone=phone,
            full_name=full_name,
            role=role,
            password_hash=pw_hash,
            created_at=utcnow(),
        )
        db.add(u)
        db.flush()
    else:
        u.password_hash = pw_hash
    return u


def _ensure_seller_tenant(
    db: Session,
    *,
    name: str,
    pan: str,
    owner_phone: str,
    owner_name: str,
    slug: str,
    hub_id: int,
    trust_seal: bool,
    delivery_note: str,
    initials: str,
    accent: tuple[int, int, int],
    pw_hash: str,
    store,
) -> Tenant:
    t = db.scalar(select(Tenant).where(Tenant.pan == pan))
    now = utcnow()
    if t is None:
        t = Tenant(
            kind="supplier",
            name=name,
            pan=pan,
            vat_registered=True,
            kyc_status="verified",
            kyc_verified_at=now,
            monthly_price_paisa=SAAS_PRICES_PAISA["growth"],
            can_buy=False,
            can_sell=True,
            trade_hub_id=hub_id,
            created_at=now,
            updated_at=now,
        )
        db.add(t)
        db.flush()
    else:
        t.kyc_status = "verified"
        t.can_sell = True
        t.trade_hub_id = t.trade_hub_id or hub_id

    _ensure_demo_user_with_password(
        db,
        phone=owner_phone,
        full_name=owner_name,
        role="owner",
        tenant_id=t.id,
        pw_hash=pw_hash,
    )
    if db.scalar(select(SellerContract).where(SellerContract.tenant_id == t.id)) is None:
        db.add(
            SellerContract(
                tenant_id=t.id,
                contract_version=SELLER_CONTRACT_VERSION,
                terms_sha256=TERMS_SHA256,
                accepted_by_user_id=db.scalar(select(User.id).where(User.tenant_id == t.id)),
                accepted_at=now,
            )
        )
    if db.scalar(select(TenantSubscription).where(TenantSubscription.tenant_id == t.id)) is None:
        db.add(
            TenantSubscription(
                tenant_id=t.id,
                plan="growth",
                started_at=now,
                expires_at=now + timedelta(days=30),
                created_at=now,
                updated_at=now,
            )
        )

    sp = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == t.id))
    if sp is None:
        logo_key = f"marketplace/logos/{t.id}/{uuid.uuid4().hex}.png"
        store.put(logo_key, _render_logo_png(initials, accent))
        sp = SellerProfile(
            tenant_id=t.id,
            slug=slug,
            trade_hub_id=hub_id,
            trust_seal=trust_seal,
            response_rate_pct=98 if trust_seal else 92,
            delivery_note=delivery_note,
            logo_key=logo_key,
            logo_mime_type="image/png",
            is_published=True,
            created_at=now,
            updated_at=now,
        )
        db.add(sp)
        db.flush()
    elif not sp.logo_key:
        logo_key = f"marketplace/logos/{t.id}/{uuid.uuid4().hex}.png"
        store.put(logo_key, _render_logo_png(initials, accent))
        sp.logo_key = logo_key
        sp.logo_mime_type = "image/png"
    elif not store.exists(sp.logo_key):
        store.put(sp.logo_key, _render_logo_png(initials, accent))
    return t


CATALOG_ITEMS = [
    # Birgunj Cable & Electrical Hub
    {
        "seller": "birgunj",
        "sku": "RTH-FR-15",
        "name": "Rathi FR PVC Copper Wire 1.5 sqmm (90m Coil)",
        "title_np": "राठी एफआर पीभीसी तामाको तार १.५ वर्ग मिमि (९० मिटर)",
        "category": "wires",
        "brand": "Rathi",
        "hsn_code": "8544",
        "unit": "coil",
        "moq": "10",
        "min_p": 152_000,
        "max_p": 168_000,
        "festival": True,
        "festival_tag": "Dashain",
        "note": "NS 206 certified | Birgunj same-day dispatch",
        "specs": {"conductor": "99.97% Electrolytic Copper", "insulation": "Flame Retardant PVC", "coil_length": "90m", "voltage": "1100V"},
        "slabs": [("10", 164_000), ("50", 157_500), ("150", 152_000)],
    },
    {
        "seller": "birgunj",
        "sku": "RTH-FR-25",
        "name": "Rathi FR PVC Copper Wire 2.5 sqmm (90m Coil)",
        "title_np": "राठी एफआर पीभीसी तामाको तार २.५ वर्ग मिमि (९० मिटर)",
        "category": "wires",
        "brand": "Rathi",
        "hsn_code": "8544",
        "unit": "coil",
        "moq": "10",
        "min_p": 245_000,
        "max_p": 268_000,
        "festival": True,
        "festival_tag": "Dashain",
        "note": "Ideal for power sockets & AC circuits",
        "specs": {"conductor": "Multi-strand Copper", "gauge": "2.5 sqmm", "coil_length": "90m", "standard": "NS / IS 694"},
        "slabs": [("10", 264_000), ("50", 254_000), ("100", 245_000)],
    },
    {
        "seller": "birgunj",
        "sku": "LMB-SUB-40",
        "name": "Lumbini 3-Core Submersible Flat Cable 4.0 sqmm",
        "title_np": "लुम्बिनी ३-कोर सबमर्सिबल फ्ल्याट केबल ४.० वर्ग मिमि",
        "category": "wires",
        "brand": "Lumbini",
        "hsn_code": "8544",
        "unit": "coil",
        "moq": "5",
        "min_p": 610_000,
        "max_p": 665_000,
        "festival": False,
        "festival_tag": None,
        "note": "100m heavy-duty waterproof sheath",
        "specs": {"cores": "3 Core Flat", "cross_section": "4.0 sqmm", "length": "100m"},
        "slabs": [("5", 660_000), ("20", 635_000), ("50", 610_000)],
    },
    {
        "seller": "birgunj",
        "sku": "JNT-ARM-16",
        "name": "Janata 4-Core Armoured Aluminium Cable 16 sqmm",
        "title_np": "जनता ४-कोर आर्मर्ड केबल १६ वर्ग मिमि",
        "category": "wires",
        "brand": "Janata",
        "hsn_code": "8544",
        "unit": "foot",
        "moq": "100",
        "min_p": 19_500,
        "max_p": 22_000,
        "festival": False,
        "festival_tag": None,
        "note": "Underground feeder trunking grade",
        "specs": {"armour": "Galvanized Steel Strip", "cores": "4 Core", "rating": "1.1kV"},
        "slabs": [("100", 21_800), ("500", 20_500), ("1000", 19_500)],
    },
    {
        "seller": "biratnagar",
        "sku": "HML-MCB-32",
        "name": "Himal Switchgear 32A C-Curve Single Pole MCB (Box of 12)",
        "title_np": "हिमाल ३२ एम्पियर सिंगल पोल एमसीबी (१२ थान बक्स)",
        "category": "switchgear",
        "brand": "Himal",
        "hsn_code": "8536",
        "unit": "carton",
        "moq": "4",
        "min_p": 298_000,
        "max_p": 324_000,
        "festival": True,
        "festival_tag": "Tihar",
        "note": "10kA breaking capacity | Box of 12 pcs",
        "specs": {"rating": "32A 240V", "breaking_capacity": "10kA", "pack": "12 pcs/carton"},
        "slabs": [("4", 320_000), ("12", 308_000), ("30", 298_000)],
    },
    {
        "seller": "biratnagar",
        "sku": "HML-RCCB-40",
        "name": "Himal 40A 30mA Double Pole RCCB Earth Leakage Breaker",
        "title_np": "हिमाल ४० एम्पियर ३० एमए आरसीसीबी ब्रेकर",
        "category": "switchgear",
        "brand": "Himal",
        "hsn_code": "8536",
        "unit": "piece",
        "moq": "10",
        "min_p": 148_000,
        "max_p": 165_000,
        "festival": False,
        "festival_tag": None,
        "note": "2-year warranty against manufacturing defects",
        "specs": {"sensitivity": "30mA", "poles": "2P", "current": "40A"},
        "slabs": [("10", 162_000), ("30", 155_000), ("60", 148_000)],
    },
    # Pokhara / Butwal Pipes & Fittings
    {
        "seller": "pokhara",
        "sku": "PNK-CPVC-20",
        "name": "Panchakanya CPVC SDR-11 Hot/Cold Pipe 20mm (3m)",
        "title_np": "पञ्चकन्या सीपीभीसी पाइप २० मिमि (३ मिटर)",
        "category": "pipes",
        "brand": "Panchakanya",
        "hsn_code": "3917",
        "unit": "piece",
        "moq": "25",
        "min_p": 46_000,
        "max_p": 52_500,
        "festival": False,
        "festival_tag": None,
        "note": "NSF/ISO 15877 hot & cold water plumbing",
        "specs": {"sdr": "SDR 11", "length": "3 Meter", "max_temp": "93 C"},
        "slabs": [("25", 52_000), ("100", 49_000), ("250", 46_000)],
    },
    {
        "seller": "pokhara",
        "sku": "PNK-SWR-110",
        "name": "Panchakanya uPVC SWR Ring-Fit Pipe 110mm Type-B (3m)",
        "title_np": "पञ्चकन्या यूपीभीसी एसडब्लुआर पाइप ११० मिमि",
        "category": "pipes",
        "brand": "Panchakanya",
        "hsn_code": "3917",
        "unit": "piece",
        "moq": "15",
        "min_p": 124_000,
        "max_p": 138_000,
        "festival": True,
        "festival_tag": "Dashain",
        "note": "UV stabilized ring-fit drainage pipe",
        "specs": {"diameter": "110mm", "class": "Type B", "joint": "EPDM Ring Fit"},
        "slabs": [("15", 136_000), ("50", 130_000), ("120", 124_000)],
    },
    {
        "seller": "pokhara",
        "sku": "MGL-HDPE-32",
        "name": "Mangalam HDPE PE-80 Coil Pipe 32mm (PN-10, 100m)",
        "title_np": "मंगलम एचडीपीई पाइप ३२ मिमि (१०० मिटर कोइल)",
        "category": "pipes",
        "brand": "Mangalam",
        "hsn_code": "3917",
        "unit": "coil",
        "moq": "3",
        "min_p": 890_000,
        "max_p": 980_000,
        "festival": False,
        "festival_tag": None,
        "note": "Drinking water supply & irrigation grade",
        "specs": {"grade": "PE-80 PN-10", "length": "100m coil", "od": "32mm"},
        "slabs": [("3", 965_000), ("10", 925_000), ("25", 890_000)],
    },
    {
        "seller": "pokhara",
        "sku": "PNK-TEE-20",
        "name": "Panchakanya CPVC 20mm Equal Tee & Elbow Combo Pack (50 pcs)",
        "title_np": "पञ्चकन्या सीपीभीसी २० मिमि टी र एल्बो सेट (५० थान)",
        "category": "pipes",
        "brand": "Panchakanya",
        "hsn_code": "3917",
        "unit": "carton",
        "moq": "5",
        "min_p": 195_000,
        "max_p": 218_000,
        "festival": False,
        "festival_tag": None,
        "note": "25 Tees + 25 90-degree Elbows per carton",
        "specs": {"size": "20mm (3/4 in)", "count": "50 fittings/carton"},
        "slabs": [("5", 215_000), ("15", 205_000), ("40", 195_000)],
    },
    # Butwal & Biratnagar TMT Steel & Fasteners
    {
        "seller": "butwal",
        "sku": "JGD-TMT-12",
        "name": "Jagdamba Fe-500D Ribbed TMT Rebar 12mm (NS 191)",
        "title_np": "जगदम्बा एफई-५००डी डण्डी १२ मिमि",
        "category": "steel",
        "brand": "Jagdamba",
        "hsn_code": "7214",
        "unit": "kg",
        "moq": "500",
        "min_p": 10_100,
        "max_p": 10_900,
        "festival": True,
        "festival_tag": "Dashain",
        "note": "Mill test certificate included | Butwal depot pickup/LTL",
        "specs": {"grade": "Fe-500D", "diameter": "12mm", "standard": "NS 191 / IS 1786"},
        "slabs": [("500", 10_800), ("2000", 10_450), ("5000", 10_100)],
    },
    {
        "seller": "butwal",
        "sku": "AMB-TMT-16",
        "name": "Ambe Ultra Fe-500D Seismic TMT Bar 16mm",
        "title_np": "अम्बे अल्ट्रा एफई-५००डी डण्डी १६ मिमि",
        "category": "steel",
        "brand": "Ambe",
        "hsn_code": "7214",
        "unit": "kg",
        "moq": "500",
        "min_p": 10_000,
        "max_p": 10_800,
        "festival": False,
        "festival_tag": None,
        "note": "High elongation seismic column grade",
        "specs": {"grade": "Fe-500D", "diameter": "16mm", "length": "12m standard"},
        "slabs": [("500", 10_700), ("2500", 10_350), ("5000", 10_000)],
    },
    {
        "seller": "butwal",
        "sku": "HML-BND-20",
        "name": "Galvanized Soft MS Binding Wire 20 SWG (25kg Bora)",
        "title_np": "बाइन्डिङ तार २० गेज (२५ केजी बोरा)",
        "category": "steel",
        "brand": "Siddhartha",
        "hsn_code": "7217",
        "unit": "bora",
        "moq": "5",
        "min_p": 318_000,
        "max_p": 345_000,
        "festival": False,
        "festival_tag": None,
        "note": "Uniform annealed 25kg weather-wrapped bora",
        "specs": {"gauge": "20 SWG", "pack_weight": "25 kg/bora", "finish": "Annealed Black/GI"},
        "slabs": [("5", 342_000), ("20", 330_000), ("50", 318_000)],
    },
    {
        "seller": "butwal",
        "sku": "SHR-ANC-10",
        "name": "Shree Heavy Wedge Anchor Bolt M10x100mm Zinc (Box 100 pcs)",
        "title_np": "हेभी वेज एङ्कर बोल्ट एम१०x१०० मिमि (१०० थान)",
        "category": "fasteners",
        "brand": "Shree",
        "hsn_code": "7318",
        "unit": "carton",
        "moq": "5",
        "min_p": 210_000,
        "max_p": 235_000,
        "festival": False,
        "festival_tag": None,
        "note": "Concrete truss & baseplate anchoring",
        "specs": {"thread": "M10 x 100mm", "finish": "Yellow Zinc Passivated", "qty": "100 pcs/carton"},
        "slabs": [("5", 232_000), ("20", 220_000), ("50", 210_000)],
    },
    {
        "seller": "biratnagar",
        "sku": "NPL-NAIL-3",
        "name": "Birat Heavy GI Wire Nail 3-Inch (25kg Bora)",
        "title_np": "विराट ३-इन्च किला (२५ केजी बोरा)",
        "category": "fasteners",
        "brand": "Birat",
        "hsn_code": "7317",
        "unit": "bora",
        "moq": "4",
        "min_p": 285_000,
        "max_p": 312_000,
        "festival": False,
        "festival_tag": None,
        "note": "Sharp diamond-point formwork nails",
        "specs": {"size": "3 inch (75mm)", "weight": "25 kg/bora"},
        "slabs": [("4", 310_000), ("15", 298_000), ("40", 285_000)],
    },
    # Kathmandu Valley Hub — Switchgear & Electricals
    {
        "seller": "biratnagar",
        "sku": "KMT-LED-50",
        "name": "Koshi Pro Floodlight IP66 50W Industrial LED (Carton of 10)",
        "title_np": "कोशी ५० वाट आईपी६६ फ्लडलाइट (१० थान कार्टुन)",
        "category": "electricals",
        "brand": "Koshi",
        "hsn_code": "9405",
        "unit": "carton",
        "moq": "2",
        "min_p": 940_000,
        "max_p": 1_050_000,
        "festival": True,
        "festival_tag": "Tihar",
        "note": "4kV surge protection + die-cast aluminium body",
        "specs": {"power": "50W 6500K", "protection": "IP66 + 4kV Surge", "pack": "10 pcs/carton"},
        "slabs": [("2", 1_030_000), ("8", 985_000), ("20", 940_000)],
    },
    {
        "seller": "birgunj",
        "sku": "HGD-PVC-20",
        "name": "Himagiri Heavy PVC Electrical Conduit 20mm HMS (Bundle of 25)",
        "title_np": "भारी पीभीसी इलेक्ट्रिक कन्ड्युट पाइप २० मिमि (२५ थान बन्डल)",
        "category": "electricals",
        "brand": "Rathi",
        "hsn_code": "3917",
        "unit": "bundle",
        "moq": "10",
        "min_p": 265_000,
        "max_p": 295_000,
        "festival": False,
        "festival_tag": None,
        "note": "FRLS 25 x 3m lengths per bundle",
        "specs": {"diameter": "20mm HMS", "bundle_qty": "25 pipes x 3m"},
        "slabs": [("10", 290_000), ("30", 278_000), ("80", 265_000)],
    },
    {
        "seller": "pokhara",
        "sku": "PNK-SLV-250",
        "name": "Panchakanya Heavy Duty CPVC Solvent Cement 250ml (Carton of 24)",
        "title_np": "पञ्चकन्या सीपीभीसी सोलभेन्ट सिमेन्ट २५० मि.लि. (२४ थान)",
        "category": "pipes",
        "brand": "Panchakanya",
        "hsn_code": "3506",
        "unit": "carton",
        "moq": "3",
        "min_p": 720_000,
        "max_p": 780_000,
        "festival": False,
        "festival_tag": None,
        "note": "High-pressure fast-set ASTM F493 adhesive",
        "specs": {"volume": "250ml tin", "pack": "24 tins/carton", "standard": "ASTM F493"},
        "slabs": [("3", 775_000), ("10", 745_000), ("25", 720_000)],
    },
]


def run() -> None:
    eng = create_engine(OWNER_URL, echo=False)
    store = get_object_store()
    demo_pw_hash = hash_password("Himagiri#2082")

    with Session(eng) as db:
        hubs = {h.slug: h for h in db.scalars(select(TradeHub))}
        if not hubs:
            raise RuntimeError("trade_hubs not seeded — run `alembic upgrade head` first")

        # Update documented demo accounts with password login support (keeps OTP intact!)
        admin = db.scalar(select(User).where(User.phone == "9800000001"))
        if admin is not None:
            env_admin_email = os.environ.get("HIMAGIRI_ADMIN_EMAIL", "").strip().lower()
            env_admin_pw = os.environ.get("HIMAGIRI_ADMIN_PASSWORD", "")
            if env_admin_email:
                admin.email = env_admin_email
                admin.email_verified_at = utcnow()
            if env_admin_pw:
                admin.password_hash = hash_password(env_admin_pw)
                admin.password_changed_at = utcnow()
            elif not admin.password_hash:
                admin.password_hash = demo_pw_hash

        # Upgrade anchor corridor supplier (9801000001) seller_profile & demo buyer password
        corridor_sup = db.scalar(select(Tenant).where(Tenant.kind == "supplier").order_by(Tenant.id))
        if corridor_sup is not None:
            corridor_sup.can_sell = True
            corridor_sup.trade_hub_id = corridor_sup.trade_hub_id or hubs["birgunj"].id
            sp_c = db.scalar(select(SellerProfile).where(SellerProfile.tenant_id == corridor_sup.id))
            if sp_c is None:
                lk = f"marketplace/logos/{corridor_sup.id}/{uuid.uuid4().hex}.png"
                store.put(lk, _render_logo_png("HH", (217, 119, 6)))
                db.add(
                    SellerProfile(
                        tenant_id=corridor_sup.id,
                        slug="himalayan-birgunj",
                        trade_hub_id=hubs["birgunj"].id,
                        trust_seal=True,
                        response_rate_pct=99,
                        delivery_note="Anchor Birgunj–Kathmandu corridor LTL depot",
                        logo_key=lk,
                        logo_mime_type="image/png",
                        is_published=True,
                        created_at=utcnow(),
                        updated_at=utcnow(),
                    )
                )
            elif sp_c.logo_key and not store.exists(sp_c.logo_key):
                store.put(sp_c.logo_key, _render_logo_png("HH", (217, 119, 6)))
            sup_owner = db.scalar(select(User).where(User.tenant_id == corridor_sup.id, User.role == "owner"))
            if sup_owner is not None:
                sup_owner.password_hash = demo_pw_hash

        # Seed dedicated verified B2B buyer with password + saved Kathmandu addresses
        buyer_t = db.scalar(select(Tenant).where(Tenant.pan == "881000001"))
        if buyer_t is None:
            now = utcnow()
            buyer_t = Tenant(
                kind="wholesaler",
                name="Patan Hardware & Builders Supply",
                pan="881000001",
                vat_registered=True,
                kyc_status="verified",
                kyc_verified_at=now,
                monthly_price_paisa=0,
                can_buy=True,
                can_sell=False,
                trade_hub_id=hubs["kathmandu"].id,
                created_at=now,
                updated_at=now,
            )
            db.add(buyer_t)
            db.flush()
        else:
            buyer_t.kyc_status = "verified"
            buyer_t.can_buy = True
        _ensure_demo_user_with_password(
            db,
            phone="9802000099",
            full_name="Suman Shakya",
            role="owner",
            tenant_id=buyer_t.id,
            pw_hash=demo_pw_hash,
        )
        if db.scalar(select(BuyerAddress).where(BuyerAddress.tenant_id == buyer_t.id)) is None:
            now = utcnow()
            db.add(
                BuyerAddress(
                    tenant_id=buyer_t.id,
                    label="Lagankhel Main Yard",
                    district="Lalitpur",
                    hub_id=hubs["kathmandu"].id,
                    address_line="Satdobato-Lagankhel Ringroad Gate 4",
                    contact_phone="9802000099",
                    is_default=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.add(
                BuyerAddress(
                    tenant_id=buyer_t.id,
                    label="Kalanki Godown #2",
                    district="Kathmandu",
                    hub_id=hubs["kathmandu"].id,
                    address_line="Balkhu Bridge Wholesale Market Bay 7",
                    contact_phone="9802000099",
                    is_default=False,
                    created_at=now,
                    updated_at=now,
                )
            )

        # Ensure multi-hub verified marketplace sellers
        sellers = {
            "birgunj": _ensure_seller_tenant(
                db,
                name="Narayani Cables & Electricals Pvt Ltd",
                pan="882000001",
                owner_phone="9801100001",
                owner_name="Ramesh Agrawal",
                slug="narayani-cables-birgunj",
                hub_id=hubs["birgunj"].id,
                trust_seal=True,
                delivery_note="Same-day Birgunj dispatch | Weekly Kathmandu pooled trucks",
                initials="NC",
                accent=(217, 119, 6),
                pw_hash=demo_pw_hash,
                store=store,
            ),
            "pokhara": _ensure_seller_tenant(
                db,
                name="Annapurna Pipes & Sanitary Wholesale",
                pan="882000002",
                owner_phone="9801100002",
                owner_name="Prakash Adhikari",
                slug="annapurna-pipes-pokhara",
                hub_id=hubs["pokhara"].id,
                trust_seal=True,
                delivery_note="24h Pokhara & Mugling-Kathmandu corridor LTL",
                initials="AP",
                accent=(14, 165, 233),
                pw_hash=demo_pw_hash,
                store=store,
            ),
            "butwal": _ensure_seller_tenant(
                db,
                name="Lumbini Steel & Structural Depot",
                pan="882000003",
                owner_phone="9801100003",
                owner_name="Bikram Thapa",
                slug="lumbini-steel-butwal",
                hub_id=hubs["butwal"].id,
                trust_seal=True,
                delivery_note="Direct factory mill rates | Certified Fe-500D test sheets",
                initials="LS",
                accent=(220, 38, 38),
                pw_hash=demo_pw_hash,
                store=store,
            ),
            "biratnagar": _ensure_seller_tenant(
                db,
                name="Morang Hardware & Industrial Co.",
                pan="882000004",
                owner_phone="9801100004",
                owner_name="Anil Marwari",
                slug="morang-hardware-biratnagar",
                hub_id=hubs["biratnagar"].id,
                trust_seal=False,
                delivery_note="Eastern corridor express LTL & VCTS compliant",
                initials="MH",
                accent=(16, 185, 129),
                pw_hash=demo_pw_hash,
                store=store,
            ),
        }

        seeded_prods: list[Product] = []
        for item in CATALOG_ITEMS:
            seller = sellers[item["seller"]]
            moq_frac = Fraction(item["moq"])
            p = db.scalar(select(Product).where(Product.tenant_id == seller.id, Product.sku == item["sku"]))
            if p is None:
                p = Product(
                    tenant_id=seller.id,
                    sku=item["sku"],
                    name=item["name"],
                    title_np=item["title_np"],
                    category=item["category"],
                    brand=item["brand"],
                    hsn_code=item["hsn_code"],
                    slug=_slugify(f"{item['name']}-{item['sku']}"),
                    specs_json=item["specs"],
                    moq_num=moq_frac.numerator,
                    moq_den=moq_frac.denominator,
                    indicative_min_paisa=item["min_p"],
                    indicative_max_paisa=item["max_p"],
                    default_unit=item["unit"],
                    delivery_note=item["note"],
                    is_published=True,
                    is_festival_deal=item["festival"],
                    festival_tag=item["festival_tag"],
                    created_at=utcnow(),
                )
                db.add(p)
                db.flush()
            else:
                p.is_published = True
                p.title_np = item["title_np"]
                p.indicative_min_paisa = item["min_p"]
                p.indicative_max_paisa = item["max_p"]
                p.is_festival_deal = item["festival"]
                p.festival_tag = item["festival_tag"]

            if db.scalar(select(ProductUnit).where(ProductUnit.product_id == p.id, ProductUnit.unit == item["unit"])) is None:
                db.add(
                    ProductUnit(
                        tenant_id=seller.id,
                        product_id=p.id,
                        unit=item["unit"],
                        per_base_num=1,
                        per_base_den=1,
                        created_at=utcnow(),
                    )
                )

            for qty_str, price_paisa in item["slabs"]:
                q = Fraction(qty_str)
                slab = db.scalar(
                    select(MarketplaceSlab).where(
                        MarketplaceSlab.product_id == p.id,
                        MarketplaceSlab.unit == item["unit"],
                        MarketplaceSlab.min_qty_num == q.numerator,
                        MarketplaceSlab.min_qty_den == q.denominator,
                    )
                )
                if slab is None:
                    db.add(
                        MarketplaceSlab(
                            tenant_id=seller.id,
                            product_id=p.id,
                            unit=item["unit"],
                            min_qty_num=q.numerator,
                            min_qty_den=q.denominator,
                            price_paisa=price_paisa,
                            created_at=utcnow(),
                        )
                    )
                else:
                    slab.price_paisa = price_paisa

            existing_imgs = list(
                db.scalars(select(ProductImage).where(ProductImage.product_id == p.id).order_by(ProductImage.sort_order))
            )
            if not existing_imgs:
                for idx in range(2):
                    png = _render_product_png(
                        category=item["category"],
                        title=item["name"],
                        brand=item["brand"],
                        sku=item["sku"],
                        hub=item["seller"],
                        variant=idx,
                    )
                    key = f"marketplace/products/{seller.id}/{p.id}/{uuid.uuid4().hex}.png"
                    store.put(key, png)
                    db.add(
                        ProductImage(
                            tenant_id=seller.id,
                            product_id=p.id,
                            image_key=key,
                            mime_type="image/png",
                            size_bytes=len(png),
                            sort_order=idx,
                            is_primary=(idx == 0),
                            created_at=utcnow(),
                        )
                    )
                    if idx == 0:
                        p.image_key = key
            else:
                for idx, img_row in enumerate(existing_imgs):
                    if not store.exists(img_row.image_key):
                        png = _render_product_png(
                            category=item["category"],
                            title=item["name"],
                            brand=item["brand"],
                            sku=item["sku"],
                            hub=item["seller"],
                            variant=idx % 2,
                        )
                        store.put(img_row.image_key, png)

            seeded_prods.append(p)

        # Seed one live sample RFQ + competitive quote for morning demo
        if db.scalar(select(Rfq).where(Rfq.tenant_id == buyer_t.id)) is None and seeded_prods:
            now = utcnow()
            rfq = Rfq(
                tenant_id=buyer_t.id,
                product_id=seeded_prods[0].id,
                category="wires",
                title="Dashain Bulk Stock: 200 Coils FR Copper Wire 1.5 sqmm",
                unit="coil",
                qty_num=200,
                qty_den=1,
                target_price_paisa=150_000,
                trade_hub_id=hubs["kathmandu"].id,
                notes="Need VAT invoice from Birgunj depot + weekly pooled truck",
                state="quoted",
                created_at=now,
                updated_at=now,
            )
            db.add(rfq)
            db.flush()
            db.add(
                RfqQuote(
                    rfq_id=rfq.id,
                    tenant_id=sellers["birgunj"].id,
                    buyer_tenant_id=buyer_t.id,
                    unit="coil",
                    qty_num=200,
                    qty_den=1,
                    unit_price_paisa=151_500,
                    total_paisa=200 * 151_500,
                    delivery_days=2,
                    notes="Ready in Birgunj warehouse; free LTL loading onto Friday truck.",
                    state="submitted",
                    created_at=now,
                )
            )

        # Reset any test rate-limit tables if owner runs repeatedly
        db.execute(text("DELETE FROM auth_login_attempts"))
        db.commit()

    print(
        f"Marketplace seeded successfully ({len(CATALOG_ITEMS)} products, 5 hubs, "
        f"storage={settings.storage_backend})."
    )
    print("Demo accounts (Password: Himagiri#2082 OR Dev OTP):")
    print("  Verified Buyer  : 9802000099 (Patan Hardware & Builders Supply)")
    print("  TrustSEAL Seller: 9801100001 (Narayani Cables, Birgunj)")
    print("  TrustSEAL Seller: 9801100002 (Annapurna Pipes, Pokhara)")
    print("  Corridor Seller : 9801000001 (Himalayan Hardware & Electricals)")


if __name__ == "__main__":
    run()
