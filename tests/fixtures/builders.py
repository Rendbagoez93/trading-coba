"""Builds made-up daily summary files for tests."""

from pathlib import Path

import pandas as pd

DATE_COLUMN = "Tanggal Perdagangan Terakhir"


def make_row(code: str, **changes) -> dict:
    """A valid made-up row based on workflow section 4. `write_day` fills in the date.

    Column names with spaces are passed as `**{"Open Price": 0}`.
    """
    row = {
        "Kode Saham": code,
        "Remarks": "-" * 30,
        "Sebelumnya": 1000,
        "Open Price": 1000,
        "First Trade": 1000,
        "Tertinggi": 1060,
        "Terendah": 995,
        "Penutupan": 1045,
        "Selisih": 45,
        "Volume": 30_000_000,
        "Nilai": 31_050_000_000,
        "Frekuensi": 4200,
        "Offer": 1050,
        "Bid": 1045,
        "Foreign Sell": 3_000_000,
        "Foreign Buy": 6_000_000,
    }
    row.update(changes)
    return row


def write_day(folder: Path, day: str, rows: list[dict]) -> Path:
    """Write one `<day>.xlsx` file. Rows without their own trading date get `day`."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day}.xlsx"
    pd.DataFrame([{DATE_COLUMN: day, **row} for row in rows]).to_excel(path, index=False)
    return path
