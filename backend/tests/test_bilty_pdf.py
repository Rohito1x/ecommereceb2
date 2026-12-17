"""Bilty PDF rendering: deterministic bytes, print-ready fields, NPR money,
BS + AD dates, PANs, insurance reference."""

import io
from datetime import UTC, datetime

from pypdf import PdfReader

from app.modules.compliance.bilty import (
    BiltyData,
    BiltyLine,
    render_bilty_pdf,
)

FIXED_TS = datetime(2026, 12, 14, 11, 30, tzinfo=UTC)


def _sample() -> BiltyData:
    return BiltyData(
        bilty_no="HIM-001-000001",
        generated_at=FIXED_TS,
        ad_date="2026-12-14",
        bs_date="2083-08-29 (Mangsir 13)",
        consignor_name="Birgunj Wires Pvt Ltd",
        consignor_pan="987654321",
        consignor_phone="9841000001",
        consignee_name="Kalanki Hardware",
        consignee_pan="111222333",
        consignee_phone="9842000001",
        consignment_id=1,
        order_id=1,
        delivery_address="Shop 12, Kalanki",
        zone_name="Kalanki-Balkhu",
        vehicle_no="BA 2 KHA 1234",
        carrier_name="Gopal Yatayat",
        carrier_phone="9851000010",
        capacity_kg=10000,
        insurance_number="INS-2074-221",
        insurance_declared_value_paisa=5_000_000,
        lines=[
            BiltyLine(
                sku="ROD-TMT", name="Jaggo TMT 12mm", unit="bundle",
                qty="2", rate_paisa=14_500_000, amount_paisa=29_000_000,
            )
        ],
        goods_value_paisa=29_000_000,
        freight_paisa=50_000,
        total_paisa=29_050_000,
    )


def _text(pdf: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


def test_identical_input_gives_identical_bytes():
    assert render_bilty_pdf(_sample()) == render_bilty_pdf(_sample())


def test_pdf_magic_and_print_fields():
    pdf = render_bilty_pdf(_sample())
    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    assert "HIM-001-000001" in text          # bilty number
    assert "2026-12-14" in text               # AD date
    assert "2083-08-29 (Mangsir 13)" in text   # BS date from the lookup table
    assert "Birgunj Wires Pvt Ltd" in text    # consignor
    assert "Kalanki Hardware" in text         # consignee
    assert "987654321" in text                # consignor PAN
    assert "111222333" in text                # consignee PAN
    assert "INS-2074-221" in text             # s606 insurance reference
    assert "NPR 50,000.00" in text            # declared value
    assert "Jaggo TMT 12mm" in text
    assert "2 bundle" in text
    assert "NPR 290,000.00" in text            # goods value
    assert "NPR 500.00" in text                # freight
    assert "NPR 290,500.00" in text             # total
    assert "BA 2 KHA 1234" in text             # vehicle


def test_devanagari_names_and_items_render_without_latin1_stripping():
    """Nepali supplier, buyer and item names survive in the PDF text layer
    (embedded Noto Devanagari) instead of becoming '?' placeholders.

    HarfBuzz shaping reorders matras into unmapped glyphs, so pypdf can emit
    control chars between syllables; the base consonants must still be intact.
    """
    data = _sample()
    data.consignor_name = "बिरगंज वायर्स"
    data.consignee_name = "काठमाडौं हार्डवेयर"
    data.delivery_address = "पसल १२, कालंकी"
    data.lines[0].name = "जग्गो TMT १२ मिमी"
    text = _text(render_bilty_pdf(data))
    readable = "".join(ch for ch in text if not ("\x00" <= ch <= "\x1f"))
    assert "बिरगंज वायर्स" in readable
    assert "काठमाडौं हार्डवेयर" in readable
    assert "जग्गो" in readable and "TMT" in readable and "१२" in readable
    assert "?" not in readable  # no latin-1 replacement happened
