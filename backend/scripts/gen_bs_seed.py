"""Regenerates the bs_ad_months INSERT block for migration 0001.

Run: uv run python scripts/gen_bs_seed.py
Data source: the nepali-datetime package (calendar tables, not offsets).
Output is embedded verbatim in the migration so the runtime never depends
on the package. Anchors are asserted against known New Year dates.
"""

from datetime import date

import nepali_datetime

START_BS, END_BS = 2070, 2099

ANCHORS = {
    (2081, 1): date(2024, 4, 13),
    (2082, 1): date(2025, 4, 14),
}


def rows():
    for y in range(START_BS, END_BS + 1):
        for m in range(1, 13):
            ad = nepali_datetime.date(y, m, 1).to_datetime_date()
            if (y, m) in ANCHORS:
                assert ad == ANCHORS[(y, m)], f"anchor mismatch for {y}-{m}: {ad}"
            yield y, m, ad


def main() -> None:
    values = ",\n".join(f"({y}, {m}, DATE '{ad.isoformat()}')" for y, m, ad in rows())
    print("INSERT INTO bs_ad_months (bs_year, bs_month, ad_start) VALUES")
    print(values + ";")


if __name__ == "__main__":
    main()
