"""Bilty PDF rendering (deterministic) with embedded Noto Sans + Devanagari.

All money is paisa ints formatted via format_npr; BS/AD dates are passed in
pre-computed from the deterministic lookup. Names are rendered with the
bundled Noto Sans (Latin) and Noto Sans Devanagari (Nepali) TTFs, so
supplier/buyer/item names keep their script instead of being stripped to
latin-1. Text runs are split by script and shaped with HarfBuzz (fpdf2's
shaping engine, `uharfbuzz`), so Devanagari conjuncts and matras print
correctly.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

from app.core.money import format_npr

_FONT_DIR = Path(__file__).parent / "fonts"
# Devanagari block + the zero-width joiners used inside Devanagari clusters
_DEVA_RE = re.compile(r"[\u0900-\u097F\u200c\u200d]")

FONT_LATIN = "NotoSans"
FONT_DEVA = "NotoSansDevanagari"


def _add_fonts(pdf: FPDF) -> None:
    pdf.add_font(FONT_LATIN, "", _FONT_DIR / "NotoSans-Regular.ttf")
    pdf.add_font(FONT_LATIN, "B", _FONT_DIR / "NotoSans-Bold.ttf")
    pdf.add_font(FONT_LATIN, "I", _FONT_DIR / "NotoSans-Italic.ttf")
    pdf.add_font(FONT_DEVA, "", _FONT_DIR / "NotoSansDevanagari-Regular.ttf")
    pdf.add_font(FONT_DEVA, "B", _FONT_DIR / "NotoSansDevanagari-Bold.ttf")
    pdf.set_text_shaping(True)


def _script_runs(text: str) -> list[tuple[bool, str]]:
    """Split text into (is_devanagari, run) so each run gets a font that has
    its glyphs. Mixed names ("PVC पाइप") therefore render both scripts."""
    runs: list[tuple[bool, str]] = []
    for ch in text:
        deva = bool(_DEVA_RE.match(ch))
        if runs and runs[-1][0] == deva:
            runs[-1] = (deva, runs[-1][1] + ch)
        else:
            runs.append((deva, ch))
    return runs


def _set_font(pdf: FPDF, *, deva: bool, size: float,
              bold: bool = False, italic: bool = False) -> None:
    if deva:
        pdf.set_font(FONT_DEVA, "B" if bold else "", size)
        return
    style = "B" if bold else "I" if italic else ""
    pdf.set_font(FONT_LATIN, style, size)


def _run_width(pdf: FPDF, text: str, *, deva: bool, size: float,
               bold: bool = False, italic: bool = False) -> float:
    _set_font(pdf, deva=deva, size=size, bold=bold, italic=italic)
    return pdf.get_string_width(text)


def _line(pdf: FPDF, text: str, height: float, *, size: float,
          bold: bool = False, italic: bool = False, align: str = "L") -> None:
    """Write one line of possibly mixed-script text, left or right aligned."""
    runs = _script_runs(text)
    if align == "R":
        total = sum(
            _run_width(pdf, run, deva=deva, size=size, bold=bold, italic=italic)
            for deva, run in runs
        )
        pdf.set_x(pdf.w - pdf.r_margin - total)
    for deva, run in runs:
        _set_font(pdf, deva=deva, size=size, bold=bold, italic=italic)
        pdf.write(height, run)
    pdf.ln(height)


def _cell(pdf: FPDF, width: float, height: float, text: str, *, size: float,
          bold: bool = False, align: str = "L") -> None:
    """One table cell, script-split, keeping the next cell's x position.
    Uses cells (not write) so a long name can never wrap across the row."""
    x0, y0 = pdf.get_x(), pdf.get_y()
    if align == "R":
        _set_font(pdf, deva=False, size=size, bold=bold)
        pdf.cell(width, height, text, align="R", new_x="RIGHT", new_y="TOP")
        pdf.set_xy(x0 + width, y0)
        return
    for deva, run in _script_runs(text):
        _set_font(pdf, deva=deva, size=size, bold=bold)
        pdf.cell(pdf.get_string_width(run), height, run, new_x="RIGHT", new_y="TOP")
    pdf.set_xy(x0 + width, y0)


@dataclass
class BiltyLine:
    sku: str
    name: str
    unit: str
    qty: str
    rate_paisa: int
    amount_paisa: int


@dataclass
class BiltyData:
    bilty_no: str
    generated_at: datetime
    ad_date: str
    bs_date: str
    consignor_name: str
    consignor_pan: str
    consignor_phone: str
    consignee_name: str
    consignee_pan: str
    consignee_phone: str
    consignment_id: int
    order_id: int
    delivery_address: str
    zone_name: str
    vehicle_no: str
    carrier_name: str
    carrier_phone: str
    capacity_kg: int
    insurance_number: str
    insurance_declared_value_paisa: int
    lines: list[BiltyLine] = field(default_factory=list)
    goods_value_paisa: int = 0
    freight_paisa: int = 0
    total_paisa: int = 0


def render_bilty_pdf(data: BiltyData) -> bytes:
    pdf = FPDF(format="A4")
    _add_fonts(pdf)
    # Determinism: fixed creation date (part of the input) instead of now(),
    # so identical input renders identical bytes for the hash chain.
    pdf.set_creation_date(data.generated_at)
    pdf.set_title(f"Bilty {data.bilty_no}")
    pdf.set_author("Himagiri")
    pdf.set_producer("Himagiri")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    _line(pdf, "HIMAGIRI - CONSIGNMENT NOTE (BILTY)", 8, size=14, bold=True)
    _line(pdf, f"Bilty No: {data.bilty_no}", 7, size=11, bold=True)
    _line(pdf, f"Date (AD): {data.ad_date}    Date (BS): {data.bs_date}", 6, size=10)
    pdf.ln(3)

    for label, name, pan, phone in (
        ("CONSIGNOR (from)", data.consignor_name, data.consignor_pan, data.consignor_phone),
        ("CONSIGNEE (to)", data.consignee_name, data.consignee_pan, data.consignee_phone),
    ):
        _line(pdf, label, 6, size=9, bold=True)
        _line(pdf, f"{name}    PAN: {pan or '-'}    Ph: {phone}", 6, size=10)
    _line(pdf, f"Delivery: {data.delivery_address}  ({data.zone_name})", 6, size=10)
    pdf.ln(2)

    _line(pdf, "TRUCK / LOAD", 6, size=9, bold=True)
    _line(pdf, f"Carrier: {data.carrier_name} (Ph: {data.carrier_phone})    "
               f"Vehicle: {data.vehicle_no or '-'}    Capacity: {data.capacity_kg} kg",
          6, size=10)
    _line(pdf, "Insurance (Muluki Dewani Samhita 2074, s.606): "
               f"{data.insurance_number} — declared value "
               f"{format_npr(data.insurance_declared_value_paisa)}", 6, size=10)
    pdf.ln(3)

    _line(pdf, "GOODS", 6, size=9, bold=True)
    _set_font(pdf, deva=False, size=9, bold=True)
    pdf.cell(38, 6, "SKU")
    pdf.cell(72, 6, "Item")
    pdf.cell(22, 6, "Qty")
    pdf.cell(29, 6, "Rate", align="R")
    pdf.cell(29, 6, "Amount", align="R", new_x="LMARGIN", new_y="NEXT")
    for line in data.lines:
        _cell(pdf, 38, 6, line.sku, size=10)
        _cell(pdf, 72, 6, line.name, size=10)
        _cell(pdf, 22, 6, f"{line.qty} {line.unit}", size=10)
        _cell(pdf, 29, 6, format_npr(line.rate_paisa), size=10, align="R")
        _cell(pdf, 29, 6, format_npr(line.amount_paisa), size=10, align="R")
        pdf.ln(6)

    pdf.ln(2)
    _line(pdf, f"Goods value: {format_npr(data.goods_value_paisa)}", 6, size=10)
    _line(pdf, f"Freight (prepaid): {format_npr(data.freight_paisa)}", 6, size=10)
    _line(pdf, f"Total: {format_npr(data.total_paisa)}", 6, size=10, bold=True)
    pdf.ln(4)
    _line(pdf, "Official VAT billing remains in the seller's IRD-listed "
               "accounting system (TallyPrime/BUSY). This document is a "
               "transport consignment note, not a tax invoice.",
          5, size=8, italic=True)
    return bytes(pdf.output())
