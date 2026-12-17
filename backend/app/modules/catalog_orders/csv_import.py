"""Tally/BUSY catalog CSV import — one row per (sku, unit, tier, price).

Format:
    sku,name,category,unit,units_per_base,tier,price_npr
    ROD-TMT,Jaggo TMT 12mm,steel,bundle,500,gold,145000
    ROD-TMT,,,piece,12,gold,3480

First row of a sku carries name+category; units_per_base defaults to 1.
All amounts are exact (Fraction / paisa int) — no floats anywhere.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from fractions import Fraction

from app.core.money import npr_str_to_paisa
from app.core.nepali import translate_devanagari_digits

from .models import UNITS

HEADER = ["sku", "name", "category", "unit", "units_per_base", "tier", "price_npr"]

# Integer or whole fraction only — never phone-style separator stripping.
PER_BASE_RE = re.compile(r"^\d+(/\d+)?$")


@dataclass
class RowError:
    line: int  # 0 = not tied to a single CSV line (semantic checks)
    errors: list[str] = field(default_factory=list)
    sku: str | None = None


@dataclass
class ProductDraft:
    sku: str
    name: str
    category: str
    units: dict[str, tuple[int, int]] = field(default_factory=dict)  # unit -> (num, den)
    prices: dict[tuple[str, str], int] = field(default_factory=dict)  # (tier, unit) -> paisa


def parse_catalog_csv(text: str) -> tuple[list[ProductDraft], list[RowError], int]:
    """Pure parse + per-row validation. Returns (drafts, errors, rows_ok).
    Semantic checks that need the DB (tier existence) happen in the route."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or [f.strip().lower() for f in reader.fieldnames] != HEADER:
        return [], [RowError(1, [f"header must be exactly: {','.join(HEADER)}"])], 0

    products: dict[str, ProductDraft] = {}
    errors: list[RowError] = []
    rows_ok = 0

    for lineno, row in enumerate(reader, start=2):
        sku = translate_devanagari_digits(row.get("sku") or "").strip()
        name = (row.get("name") or "").strip()
        category = (row.get("category") or "").strip()
        unit = translate_devanagari_digits(row.get("unit") or "").strip()
        per_base_raw = translate_devanagari_digits(row.get("units_per_base") or "").strip() or "1"
        tier = translate_devanagari_digits(row.get("tier") or "").strip()
        price_raw = translate_devanagari_digits(row.get("price_npr") or "").strip()

        errs: list[str] = []
        if not sku:
            errs.append("sku is required")
        if unit not in UNITS:
            errs.append(f"unit must be one of {sorted(UNITS)}")

        per_base: Fraction | None = None
        if unit in UNITS:
            try:
                if not PER_BASE_RE.match(per_base_raw):
                    raise ValueError
                per_base = Fraction(per_base_raw)  # only zero case: 'x/0'
                if per_base <= 0:
                    raise ValueError
            except (ValueError, ZeroDivisionError):
                errs.append("units_per_base must be a positive number like '500' or '95/2'")

        price: int | None = None
        try:
            price = npr_str_to_paisa(price_raw)
        except ValueError:
            errs.append("price_npr must be like '145000' or '1250.50'")
        if not tier:
            errs.append("tier is required")
        if errs:
            errors.append(RowError(lineno, errs, sku or None))
            continue

        draft = products.get(sku)
        if draft is None:
            if not name:
                errors.append(RowError(lineno, ["name is required on the first row of a sku"], sku))
                continue
            if not category:
                errors.append(RowError(lineno, ["category is required on the first row of a sku"], sku))
                continue
            draft = ProductDraft(sku=sku, name=name, category=category)
            products[sku] = draft

        if unit in draft.units:
            # same unit priced for another tier is fine — conversions must agree
            if draft.units[unit] != (per_base.numerator, per_base.denominator):
                errors.append(
                    RowError(lineno, [f"conflicting units_per_base for {unit} on {sku}"], sku)
                )
                continue
        else:
            draft.units[unit] = (per_base.numerator, per_base.denominator)

        if (tier, unit) in draft.prices:
            errors.append(RowError(lineno, [f"price repeated for tier {tier} unit {unit}"], sku))
            continue
        assert price is not None  # validated above
        draft.prices[(tier, unit)] = price
        rows_ok += 1

    return list(products.values()), errors, rows_ok
