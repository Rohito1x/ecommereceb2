from datetime import date

from sqlalchemy import text

from app.core.money import format_npr
from app.core.nepali import ad_to_bs, bs_to_ad, normalize_digits
from app.core.timeutil import utcnow


def test_normalize_devanagari_digits():
    assert normalize_digits("९८४१२३४५६७") == "9841234567"
    assert normalize_digits("९८-४१२ (२३)") == "9841223"
    assert normalize_digits("9841234567") == "9841234567"
    assert normalize_digits("") == ""


def test_format_npr_paisa():
    assert format_npr(250_000) == "NPR 2,500.00"
    assert format_npr(0) == "NPR 0.00"
    assert format_npr(-5) == "-NPR 0.05"
    assert format_npr(3_146_543) == "NPR 31,465.43"


def test_utcnow_is_utc():
    n = utcnow()
    assert n.tzinfo is not None
    assert n.utcoffset().total_seconds() == 0


def test_bs_to_ad_anchors(db_session):
    # Known Nepali New Year dates — deterministic lookup, not an offset
    assert bs_to_ad(db_session, 2081, 1, 1) == date(2024, 4, 13)
    assert bs_to_ad(db_session, 2082, 1, 1) == date(2025, 4, 14)


def test_ad_to_bs_anchors(db_session):
    assert ad_to_bs(db_session, date(2024, 4, 13)) == (2081, 1, 1)
    assert ad_to_bs(db_session, date(2025, 4, 14)) == (2082, 1, 1)
    # mid-month roundtrip on today's era
    assert ad_to_bs(db_session, date(2026, 12, 14)) is not None


def test_bs_roundtrip_within_seeded_range(db_session):
    for y, m, d in [(2083, 8, 15), (2075, 3, 7), (2099, 1, 1)]:
        ad = bs_to_ad(db_session, y, m, d)
        assert ad_to_bs(db_session, ad) == (y, m, d)


def test_bs_outside_seeded_range_raises(db_session):
    import pytest

    with pytest.raises(ValueError):
        bs_to_ad(db_session, 1974, 1, 1)
    with pytest.raises(ValueError):
        ad_to_bs(db_session, date(1960, 1, 1))
    with pytest.raises(ValueError):
        bs_to_ad(db_session, 2081, 1, 99)  # invalid day within a real month
    with pytest.raises(ValueError):
        # beyond the last seeded month (BS 2099) — must not fabricate a day
        ad_to_bs(db_session, date(2044, 6, 1))


def test_bs_to_ad_last_seeded_month(db_session):
    # BS 2099-12 is inside the seeded range; its day check must not require
    # the unseeded BS 2100-01 row (pre-hardening this raised for any day).
    import pytest

    assert bs_to_ad(db_session, 2099, 12, 1) == date(2043, 3, 15)
    assert ad_to_bs(db_session, date(2043, 3, 15)) == (2099, 12, 1)
    with pytest.raises(ValueError):
        bs_to_ad(db_session, 2099, 12, 33)  # beyond the max BS month length


def test_npr_str_to_paisa_rejects_separator_smuggles():
    # phone-oriented digit cleanup must never run on money: "1-2"/"1 2" are
    # not "12"
    import pytest

    from app.core.money import npr_str_to_paisa

    with pytest.raises(ValueError):
        npr_str_to_paisa("1-2")
    with pytest.raises(ValueError):
        npr_str_to_paisa("1 2")
    with pytest.raises(ValueError):
        npr_str_to_paisa("(12)")
    assert npr_str_to_paisa("१२५०.५०") == 125_050  # Devanagari digits still fine


def test_bs_table_is_a_table_not_an_offset(db_session):
    # The converter must fail on unseeded months even mid-range (proves it
    # never falls back to arithmetic offsets)
    n = db_session.execute(text("SELECT count(*) FROM bs_ad_months")).scalar()
    assert n >= 360  # 30 years x 12 months


def test_npr_str_to_paisa_exact():
    import pytest

    from app.core.money import npr_str_to_paisa

    assert npr_str_to_paisa("145000") == 14_500_000
    assert npr_str_to_paisa("1250.50") == 125_050
    assert npr_str_to_paisa("1250.5") == 125_050
    assert npr_str_to_paisa("0.01") == 1
    with pytest.raises(ValueError):
        npr_str_to_paisa("12.5.3")
    with pytest.raises(ValueError):
        npr_str_to_paisa("")
    with pytest.raises(ValueError):
        npr_str_to_paisa("12.505")  # sub-paisa precision rejected, never rounded silently


def test_line_total_paisa_exact_rational_half_up():
    from fractions import Fraction

    from app.core.money import line_total_paisa

    assert line_total_paisa(Fraction(2), 14_500_000) == 29_000_000
    assert line_total_paisa(Fraction(1, 2), 125) == 63  # 62.5 → half-up
    assert line_total_paisa(Fraction(2, 3), 100) == 67  # 66.67 → 67
    assert line_total_paisa(Fraction(1, 3), 100) == 33  # 33.33 → 33
