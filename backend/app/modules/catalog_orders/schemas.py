import re
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, field_validator

from app.core.nepali import translate_devanagari_digits

Unit = Literal["kg", "coil", "bundle", "piece", "foot", "bora", "carton"]

# Exact quantities: '12', '12.5' or '25/2' — digits, optional decimal part,
# optional whole fraction. Never phone-style separator stripping.
QTY_RE = re.compile(r"^\d+(\.\d+)?(/\d+)?$")


class CatalogImportReport(BaseModel):
    mode: str
    rows_ok: int
    errors: list[dict]


class ProductUnitOut(BaseModel):
    unit: str
    per_base: str  # "500" or "95/2"


class TierPriceOut(BaseModel):
    tier: str
    unit: str
    price_paisa: int


class ProductOut(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    units: list[ProductUnitOut]
    prices: list[TierPriceOut]


class BuyerCatalogRowOut(BaseModel):
    product_id: int
    sku: str
    name: str
    category: str
    unit: str
    price_paisa: int


class OrderLineIn(BaseModel):
    product_id: int
    unit: Unit
    qty: str  # exact: "12", "12.5" or "25/2" — never a float

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: str) -> str:
        v = translate_devanagari_digits(v).strip()
        if not QTY_RE.match(v):
            raise ValueError("qty must be like '12', '12.5' or '25/2'") from None
        try:
            f = Fraction(v)  # only reachable zero case: denominator '0'
        except ZeroDivisionError:
            raise ValueError("qty must be like '12', '12.5' or '25/2'") from None
        if f <= 0:
            raise ValueError("qty must be positive")
        return v


class OrderIn(BaseModel):
    supplier_tenant_id: int
    lines: list[OrderLineIn]

    @field_validator("lines")
    @classmethod
    def _lines(cls, v: list[OrderLineIn]) -> list[OrderLineIn]:
        if not v:
            raise ValueError("at least one line is required")
        return v


class OrderLineOut(BaseModel):
    id: int
    product_id: int
    unit: str
    qty: str
    price_paisa: int
    line_total_paisa: int


class OrderOut(BaseModel):
    id: int
    state: str
    supplier_tenant_id: int
    buyer_tenant_id: int
    total_paisa: int
    created_at: str
    lines: list[OrderLineOut]


def frac_str(num: int, den: int) -> str:
    return str(num) if den == 1 else f"{num}/{den}"
