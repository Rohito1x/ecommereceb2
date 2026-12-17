"""Money is BIGINT paisa everywhere. Never floats, never JS numbers."""

import re
from fractions import Fraction

from app.core.nepali import translate_devanagari_digits

# AGENTS.md SaaS tiers (NPR/month → paisa)
SAAS_PRICES_PAISA: dict[str, int] = {
    "starter": 250_000,       # NPR 2,500
    "growth": 500_000,        # NPR 5,000
    "multi_branch": 900_000,  # NPR 9,000
}

_NPR_RE = re.compile(r"^\d+(\.\d{1,2})?$")


def format_npr(paisa: int) -> str:
    """Tabular NPR rendering: paisa int → 'NPR 2,500.00'."""
    sign = "-" if paisa < 0 else ""
    paisa = abs(int(paisa))
    return f"{sign}NPR {paisa // 100:,}.{paisa % 100:02d}"


def npr_str_to_paisa(value: str) -> int:
    """Exact NPR text → paisa int. '1250.50' and '१२५०.५०' → 125050.
    Accepts at most 2 decimals (sub-paisa precision is rejected, never
    silently rounded). Strict: only digits and one optional decimal point —
    separators are never stripped, so '1-2'/'1 2' are invalid. No floats."""
    s = translate_devanagari_digits(value).strip()
    if not _NPR_RE.match(s):
        raise ValueError(f"invalid NPR amount: {value!r}")
    whole, _, frac = s.partition(".")
    frac = (frac + "00")[:2]
    return int(whole) * 100 + int(frac)


def line_total_paisa(qty: Fraction, price_paisa: int) -> int:
    """Exact rational qty × integer paisa, rounded half-up to whole paisa
    (NPR has no half-paisa). qty must be positive."""
    total = qty * int(price_paisa)
    return (2 * total.numerator + total.denominator) // (2 * total.denominator)
