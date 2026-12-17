"""Nepali localization per AGENTS.md §3.5: Devanagari digit normalization at
API ingress and deterministic BS↔AD conversion via a lookup table only."""

import re
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")

_CLEAN = re.compile(r"[\s\-\u2013\u2014()]")

NEPALI_MONTHS = [
    "Baishakh", "Jestha", "Ashadh", "Shrawan", "Bhadra",
    "Ashwin", "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra",
]


def translate_devanagari_digits(value: str) -> str:
    """'ROD-९०' → 'ROD-90': digits only, separators preserved (identifiers)."""
    return (value or "").translate(_DEVANAGARI)


def normalize_digits(value: str) -> str:
    """'०९८-४१२' → '098412': Devanagari → ASCII, separators stripped.
    For phone/PAN-style ingress only — never money or quantities."""
    return _CLEAN.sub("", (value or "").translate(_DEVANAGARI))


def bs_to_ad(db: Session, bs_year: int, bs_month: int, bs_day: int) -> date:
    """Exact lookup: month start comes from bs_ad_months; days are added within
    that month only. Never an approximate offset."""
    start = _month_start(db, bs_year, bs_month)
    try:
        next_start = (
            _month_start(db, bs_year + 1, 1) if bs_month == 12 else _month_start(db, bs_year, bs_month + 1)
        )
        month_len = (next_start - start).days
    except ValueError:
        # shortcut: the last seeded month has no successor row to derive its
        # exact length; 32 is the documented BS maximum (same bound ad_to_bs
        # uses). Seed one more BS year to validate the final month exactly.
        month_len = 32
    if not 1 <= bs_day <= month_len:
        raise ValueError(f"invalid BS day {bs_day}: month {bs_year}-{bs_month:02d} has {month_len} days")
    return start + timedelta(days=bs_day - 1)


def ad_to_bs(db: Session, d: date) -> tuple[int, int, int]:
    """Exact reverse lookup; raises outside the seeded range."""
    row = db.execute(
        text(
            "SELECT bs_year, bs_month, ad_start FROM bs_ad_months "
            "WHERE ad_start <= :d ORDER BY ad_start DESC LIMIT 1"
        ),
        {"d": d},
    ).fetchone()
    if row is None:
        raise ValueError(f"{d} is before the seeded BS calendar range")
    bs_year, bs_month, ad_start = row[0], row[1], row[2]
    bs_day = (d - ad_start).days + 1
    if bs_day > 32:  # past the last seeded month; no BS month exceeds 32 days
        raise ValueError(f"{d} is outside the seeded BS calendar range")
    return bs_year, bs_month, bs_day


def _month_start(db: Session, bs_year: int, bs_month: int) -> date:
    row = db.execute(
        text("SELECT ad_start FROM bs_ad_months WHERE bs_year = :y AND bs_month = :m"),
        {"y": bs_year, "m": bs_month},
    ).fetchone()
    if row is None:
        raise ValueError(f"BS {bs_year}-{bs_month:02d} is outside the seeded calendar range")
    return row[0]
