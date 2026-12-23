"""Reads and checks .xlsx files."""

import re
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

CODE = "Kode Saham"
TRADED = "Tanggal Perdagangan Terakhir"
TEXT_COLUMNS = (CODE, "Remarks", TRADED)
NUMBER_COLUMNS = (
    "Sebelumnya",
    "Open Price",
    "First Trade",
    "Tertinggi",
    "Terendah",
    "Penutupan",
    "Selisih",
    "Volume",
    "Nilai",
    "Frekuensi",
    "Offer",
    "Bid",
    "Foreign Sell",
    "Foreign Buy",
)
REQUIRED_COLUMNS: tuple[str, ...] = TEXT_COLUMNS + NUMBER_COLUMNS

MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "Mei": 5,
    "Jun": 6,
    "Jul": 7,
    "Agu": 8,
    "Sep": 9,
    "Okt": 10,
    "Nov": 11,
    "Des": 12,
}
REMARKS_POSITIONS = 30
# A missing day is suspected when more than this share of the codes in two files
# break the Sebelumnya / Penutupan chain (planning.md, Q8).
GAP_MISMATCH_PCT = 5


class DataError(Exception):
    """A problem in the data that stops the run."""


@dataclass(frozen=True)
class LoadResult:
    rows: pd.DataFrame  # kept rows, sorted by date then Kode Saham
    dates: tuple[date, ...]  # every file date, ascending
    dropped: pd.DataFrame  # date, Kode Saham, reason
    gaps: frozenset[date]  # file dates that follow a suspected missing day
    warnings: tuple[str, ...]
    remarks: pd.DataFrame  # position (1-30), characters, new_on_latest


def parse_idx_date(text: str) -> date:
    """Read a date such as `14 Des 2026`."""
    match = re.fullmatch(r"(\d{1,2}) ([A-Za-z]{3}) (\d{4})", str(text).strip())
    if match and match[2] in MONTHS:
        try:
            return date(int(match[3]), MONTHS[match[2]], int(match[1]))
        except ValueError:  # a day the month does not have
            pass
    raise DataError(f"unreadable date: {text!r}")


def read_day(path: Path) -> tuple[date, pd.DataFrame]:
    """Read one file. Returns its date (the latest trading date) and every row."""
    try:
        # pandas' default missing values would turn a code such as NULL into a blank.
        frame = pd.read_excel(path, engine="openpyxl", dtype=object, keep_default_na=False)
    except Exception as error:  # openpyxl raises many types for a damaged or locked file
        raise DataError(f"cannot read {path.name}: {error}") from error

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise DataError(f"{path.name}: missing column(s): {', '.join(missing)}")
    if frame.empty:
        raise DataError(f"{path.name}: no rows")

    for column in TEXT_COLUMNS:
        blank = frame[column].isna() | (frame[column].astype(str).str.strip() == "")
        if blank.any():
            code = frame.at[blank.idxmax(), CODE]
            raise DataError(f"{path.name}: column {column!r} has a blank value ({CODE} {code!r})")
        frame[column] = frame[column].astype(str)
    frame[CODE] = frame[CODE].str.strip()

    for column in NUMBER_COLUMNS:
        numbers = pd.to_numeric(frame[column], errors="coerce")
        bad = ~np.isfinite(numbers)
        if bad.any():
            first = bad.idxmax()
            raise DataError(
                f"{path.name}: column {column!r} has a blank or non-numeric value "
                f"{frame.at[first, column]!r} ({CODE} {frame.at[first, CODE]})"
            )
        frame[column] = numbers

    repeated = frame.loc[frame[CODE].duplicated(), CODE].unique()
    if len(repeated):
        raise DataError(f"{path.name}: {CODE} listed more than once: {', '.join(repeated)}")

    try:
        day = max(parse_idx_date(text) for text in frame[TRADED])
    except DataError as error:
        raise DataError(f"{path.name}: column {TRADED!r} has an {error}") from error
    return day, frame


def load_folder(raw_dir: Path) -> LoadResult:
    """Read and check every .xlsx file in the folder."""
    # Excel creates a `~$` file while a workbook is open.
    paths = sorted(path for path in raw_dir.glob("*.xlsx") if not path.name.startswith("~$"))
    if not paths:
        raise DataError(f"no .xlsx files in {raw_dir}")

    days: dict[date, tuple[Path, pd.DataFrame]] = {}
    for path in paths:
        day, frame = read_day(path)
        if day in days:
            raise DataError(f"{days[day][0].name} and {path.name} both have the date {day}")
        days[day] = (path, frame)

    dates = tuple(sorted(days))
    every_row = pd.concat([days[day][1].assign(date=day) for day in dates], ignore_index=True)
    every_row = every_row.sort_values(["date", CODE], ignore_index=True)

    reason = pd.Series("", index=every_row.index)
    reason[every_row["Volume"] == 0] = "volume 0"
    reason[every_row["Volume"] < 0] = "negative volume"
    reason[every_row[TRADED].map(parse_idx_date) != every_row["date"]] = "not traded on file date"
    kept = reason == ""
    dropped = every_row.loc[~kept, ["date", CODE]].assign(reason=reason[~kept])

    rows = every_row.loc[kept].reset_index(drop=True)
    first_trade = rows["First Trade"].where(rows["First Trade"] > 0)
    rows["entry_open"] = rows["Open Price"].where(rows["Open Price"] > 0, first_trade).astype(float)

    gaps, gap_warnings = _check_gaps(every_row, dates)
    return LoadResult(
        rows=rows,
        dates=dates,
        dropped=dropped.reset_index(drop=True),
        gaps=gaps,
        warnings=(
            *_check_remarks_length(days),
            *_check_selisih(every_row),
            *_check_units(rows),
            *gap_warnings,
        ),
        remarks=_list_remarks(every_row, dates[-1]),
    )


def _check_remarks_length(days: dict[date, tuple[Path, pd.DataFrame]]) -> list[str]:
    """One warning for each file with Remarks values of an unexpected length."""
    warnings = []
    for day in sorted(days):
        path, frame = days[day]
        wrong = int((frame["Remarks"].str.len() != REMARKS_POSITIONS).sum())
        if wrong:
            warnings.append(
                f"{path.name}: Remarks values that are not {REMARKS_POSITIONS} "
                f"characters long: {wrong}"
            )
    return warnings


def _check_selisih(every_row: pd.DataFrame) -> list[str]:
    change = every_row["Penutupan"] - every_row["Sebelumnya"]
    wrong = every_row.assign(change=change)[every_row["Selisih"] != change]
    return [
        f"{row[CODE]} on {row['date']}: Selisih is {row['Selisih']}, "
        f"but Penutupan - Sebelumnya is {row['change']}"
        for row in wrong.to_dict("records")
    ]


def _check_units(rows: pd.DataFrame) -> list[str]:
    """Nilai / Volume must lie in the day's price range. Kept rows have Volume above 0."""
    # Multiplying rather than dividing keeps the comparison exact at both ends.
    outside = rows[
        (rows["Nilai"] < rows["Terendah"] * rows["Volume"])
        | (rows["Nilai"] > rows["Tertinggi"] * rows["Volume"])
    ]
    return [
        f"{row[CODE]} on {row['date']}: Nilai / Volume is {row['Nilai'] / row['Volume']:,.3f}, "
        f"outside Terendah {row['Terendah']} to Tertinggi {row['Tertinggi']}"
        for row in outside.to_dict("records")
    ]


def _check_gaps(
    every_row: pd.DataFrame, dates: tuple[date, ...]
) -> tuple[frozenset[date], list[str]]:
    """Compare each file's Sebelumnya with the earlier file's Penutupan."""
    gaps = set()
    warnings = []
    for previous, current in pairwise(dates):
        earlier = every_row.loc[every_row["date"] == previous, [CODE, "Penutupan"]]
        later = every_row.loc[every_row["date"] == current, [CODE, "Sebelumnya"]]
        both = later.merge(earlier, on=CODE)
        broken = both[both["Sebelumnya"] != both["Penutupan"]]
        if len(broken) * 100 > GAP_MISMATCH_PCT * len(both):
            gaps.add(current)
            warnings.append(
                f"Suspected missing day before {current}: {len(broken)} of {len(both)} codes "
                f"have a Sebelumnya that differs from the Penutupan on {previous}"
            )
        else:
            warnings.extend(
                f"Note: {row[CODE]} on {current}: Sebelumnya {row['Sebelumnya']} differs from "
                f"Penutupan {row['Penutupan']} on {previous}"
                for row in broken.to_dict("records")
            )
    return frozenset(gaps), warnings


def _list_remarks(every_row: pd.DataFrame, latest: date) -> pd.DataFrame:
    """The characters seen at each Remarks position. Their meaning is not decoded."""
    on_latest = every_row["date"] == latest
    table = []
    for index in range(REMARKS_POSITIONS):
        characters = every_row["Remarks"].str.slice(index, index + 1)
        new = set(characters[on_latest]) - set(characters[~on_latest])
        # A Remarks shorter than the position gives "", which adds nothing to the join.
        table.append(
            {
                "position": index + 1,
                "characters": "".join(sorted(set(characters))),
                "new_on_latest": "".join(sorted(new)),
            }
        )
    return pd.DataFrame(table)
