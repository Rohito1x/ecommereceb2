"""Pydantic schemas for the public B2B marketplace, seller CMS, cart, RFQs & tracking."""

import re
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, field_validator

from app.core.nepali import normalize_digits, translate_devanagari_digits
from app.modules.catalog_orders.schemas import QTY_RE, Unit

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PHONE_RE = re.compile(r"^\d{9,10}$")


def _positive_qty(v: str) -> str:
    v = translate_devanagari_digits(v).strip()
    if not QTY_RE.match(v):
        raise ValueError("qty must be like '12', '12.5' or '25/2'") from None
    try:
        f = Fraction(v)
    except ZeroDivisionError:
        raise ValueError("qty must be like '12', '12.5' or '25/2'") from None
    if f <= 0:
        raise ValueError("qty must be positive")
    return v


class SellerProfileIn(BaseModel):
    slug: str
    trade_hub_slug: str
    delivery_note: str = ""
    is_published: bool = True

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        s = v.strip().lower()
        if not SLUG_RE.match(s) or len(s) > 90:
            raise ValueError("slug must be lowercase letters, numbers, and hyphens")
        return s


class SlabIn(BaseModel):
    unit: Unit
    min_qty: str
    price_paisa: int

    @field_validator("min_qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)

    @field_validator("price_paisa")
    @classmethod
    def _price(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("price_paisa must be positive")
        return v


class SellerProductIn(BaseModel):
    sku: str
    name: str
    title_np: str = ""
    category: str
    brand: str = ""
    hsn_code: str = ""
    slug: str | None = None
    default_unit: Unit = "piece"
    moq: str = "1"
    indicative_min_paisa: int | None = None
    indicative_max_paisa: int | None = None
    delivery_note: str = ""
    specs_json: dict | None = None
    is_published: bool = True
    is_festival_deal: bool = False
    festival_tag: str | None = None
    slabs: list[SlabIn] = []

    @field_validator("moq")
    @classmethod
    def _moq(cls, v: str) -> str:
        return _positive_qty(v)


class CartItemAddIn(BaseModel):
    product_id: int
    unit: Unit
    qty: str

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)


class CartItemUpdateIn(BaseModel):
    qty: str

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)


class CartCheckoutIn(BaseModel):
    supplier_tenant_id: int | None = None
    address_id: int | None = None
    delivery_address_text: str | None = None


class BuyerAddressIn(BaseModel):
    label: str
    district: str
    hub_slug: str | None = None
    address_line: str
    contact_phone: str
    is_default: bool = False

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        d = normalize_digits(v)
        if not PHONE_RE.match(d):
            raise ValueError("contact_phone must be 9-10 digits")
        return d


class DirectBulkOrderIn(BaseModel):
    product_id: int
    unit: Unit
    qty: str
    delivery_address_text: str | None = None

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)


class RfqCreateIn(BaseModel):
    product_id: int | None = None
    category: str
    title: str
    unit: Unit
    qty: str
    target_price_paisa: int | None = None
    trade_hub_slug: str
    notes: str = ""

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)

    @field_validator("target_price_paisa")
    @classmethod
    def _target(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("target_price_paisa must be positive")
        return v


class RfqQuoteIn(BaseModel):
    unit: Unit | None = None
    qty: str | None = None
    unit_price_paisa: int
    delivery_days: int = 3
    notes: str = ""

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str | None) -> str | None:
        return _positive_qty(v) if v is not None else None

    @field_validator("unit_price_paisa")
    @classmethod
    def _price(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("unit_price_paisa must be positive")
        return v

    @field_validator("delivery_days")
    @classmethod
    def _days(cls, v: int) -> int:
        if v < 0:
            raise ValueError("delivery_days must be >= 0")
        return v


class WhatsappInquiryIn(BaseModel):
    product_id: int
    unit: Unit
    qty: str
    price_ref_paisa: int | None = None

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        return _positive_qty(v)


class WhatsappInquiryConvertIn(BaseModel):
    buyer_phone: str | None = None
    buyer_tenant_id: int | None = None
    unit: Unit | None = None
    qty: str | None = None
    price_paisa: int | None = None

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str | None) -> str | None:
        return _positive_qty(v) if v is not None else None


class InquiryStatusIn(BaseModel):
    status: Literal["new", "contacted", "converted", "closed"]
