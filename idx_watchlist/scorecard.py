"""Next-day results: reads saved watchlists and records what happened to each pick.

A result is read from the file date after the pick's data date. Picks are never
recalculated.
"""

import codecs
import os
from datetime import date
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from idx_watchlist.config import Settings
from idx_watchlist.load import CODE, DataError, LoadResult
from idx_watchlist.pricing import net_return
from idx_watchlist.report import WATCHLIST_COLUMNS

SCORECARD_COLUMNS: tuple[str, ...] = (
    "data_date",
    "result_date",
    CODE,
    "label",
    "screener_rank",
    "regression_rank",
    "predicted_net",
    "entry_open",
    "Penutupan",
    "gross_return",
    "net_return",
    "status",
)
SCORECARD_FILE = "scorecard.csv"
# Only dated files: not copies such as `watchlist_2026-12-22 - Copy.csv`, and not `ranked_`.
WATCHLIST_PATTERN = "watchlist_????-??-??.csv"
SCORED, NOT_TRADED, NO_OPEN = "scored", "not traded", "no open price"
# The watchlist values that `run` never leaves blank.
_ALWAYS_FILLED = (CODE, "label", "screener_rank", "screener_score", "Penutupan", "break_even")

# The number columns of each file. Every other column is text.
_WATCHLIST_NUMBERS = {
    "screener_rank": "Int64",
    "screener_score": float,
    "regression_rank": "Int64",
    "predicted_gross": float,
    "predicted_net": float,
    "Penutupan": float,
    "volatility": float,
    "volume_surge": float,
    "foreign_flow": float,
    "break_even": "Int64",
    "est_ara": "Int64",
    "est_arb": "Int64",
}
_SCORECARD_NUMBERS = {
    "screener_rank": "Int64",
    "regression_rank": "Int64",
    "predicted_net": float,
    "entry_open": float,
    "Penutupan": float,
    "gross_return": float,
    "net_return": float,
}


def read_watchlists(output_dir: Path) -> pd.DataFrame:
    """The picks of every saved watchlist, oldest file first."""
    tables = []
    for path in sorted(output_dir.glob(WATCHLIST_PATTERN)):
        table = _read(path, WATCHLIST_COLUMNS, _WATCHLIST_NUMBERS)
        if table is None:
            continue
        _require_columns(path, table, WATCHLIST_COLUMNS)
        # Always filled by `run`, so a blank one means a damaged file. A line cut off part
        # way loses at least one of them before it can put a wrong value in the scorecard.
        _require_values(path, table, _ALWAYS_FILLED)
        _parse_dates(path, table, ("data_date", "forecast_date"))
        if not table.empty:
            tables.append(table[list(WATCHLIST_COLUMNS)])
    if not tables:
        return pd.DataFrame(columns=list(WATCHLIST_COLUMNS))
    return pd.concat(tables, ignore_index=True)


def read_scorecard(output_dir: Path) -> pd.DataFrame:
    """The results recorded so far."""
    path = output_dir / SCORECARD_FILE
    if not path.exists() or _is_blank(path.read_bytes()):
        return pd.DataFrame(columns=list(SCORECARD_COLUMNS))
    table = _read(path, SCORECARD_COLUMNS, _SCORECARD_NUMBERS)
    _require_columns(path, table, SCORECARD_COLUMNS)
    # New rows are appended by position, so the order matters too.
    if tuple(table.columns) != SCORECARD_COLUMNS:
        raise DataError(f"{path.name}: the columns are not in the order the tool writes them")
    _require_values(path, table, (CODE,))
    unknown = table.loc[~table["status"].isin((SCORED, NOT_TRADED, NO_OPEN)), "status"]
    if not unknown.empty:
        raise DataError(f"{path.name}: column 'status' has an unknown value {unknown.iloc[0]!r}")
    _parse_dates(path, table, ("data_date", "result_date"))
    return table


def score_picks(
    picks: pd.DataFrame,
    loaded: LoadResult,
    recorded: pd.DataFrame,
    s: Settings,
) -> tuple[pd.DataFrame, list[str]]:
    """The results of the picks not yet in `recorded`, and what could not be scored."""
    done = set(zip(recorded["data_date"], recorded[CODE]))
    open_picks: dict[date, dict[str, dict]] = {}  # data date -> code -> pick
    for pick in picks.to_dict("records"):
        if (pick["data_date"], pick[CODE]) not in done:
            open_picks.setdefault(pick["data_date"], {}).setdefault(pick[CODE], pick)

    next_date = dict(pairwise(loaded.dates))
    kept = loaded.rows
    prices = dict(zip(zip(kept["date"], kept[CODE]), zip(kept["entry_open"], kept["Penutupan"])))
    negative = loaded.dropped[loaded.dropped["reason"] == "negative volume"]
    unusable = set(zip(negative["date"], negative[CODE]))

    results, warnings = [], []
    for day, of_day in sorted(open_picks.items()):
        not_scored = f"{len(of_day)} pick(s) not scored"
        if day not in loaded.dates:
            warnings.append(f"Picks of {day}: that date is not in the loaded files, {not_scored}")
            continue
        if day not in next_date:
            warnings.append(f"Waiting: no file after {day} yet, {not_scored}")
            continue
        after = next_date[day]
        if after in loaded.gaps:
            warnings.append(
                f"Picks of {day}: a day seems to be missing before {after}, {not_scored}. "
                "Add the missing file and score again"
            )
            continue
        for code, pick in of_day.items():
            if (after, code) in unusable:
                warnings.append(
                    f"{code} on {after}: dropped for negative volume, pick of {day} not scored"
                )
                continue
            results.append(_result(pick, after, prices.get((after, code)), s))

    table = pd.DataFrame(results, columns=list(SCORECARD_COLUMNS))
    return table.astype(_SCORECARD_NUMBERS), warnings


def append_scorecard(new_rows: pd.DataFrame, output_dir: Path) -> Path:
    """Add rows at the end of the scorecard. Rows already there are not rewritten."""
    path = output_dir / SCORECARD_FILE
    output_dir.mkdir(parents=True, exist_ok=True)
    existing = path.read_bytes() if path.exists() else b""
    blank = _is_blank(existing)
    # A blank file holds no rows, so it is started again, with the header on the first line.
    # newline="" stops Windows from writing a blank line after every row.
    with path.open("w" if blank else "a", encoding="utf-8", newline="") as file:
        if not blank and not existing.endswith((b"\n", b"\r")):
            file.write(os.linesep)
        new_rows.to_csv(file, index=False, header=blank)
    return path


def _is_blank(content: bytes) -> bool:
    """Nothing but white space, with or without a byte order mark."""
    return not content.removeprefix(codecs.BOM_UTF8).strip()


def _result(pick: dict, result_date: date, prices: tuple[float, float] | None, s: Settings) -> dict:
    """One scorecard row. `prices` is (entry open, close), or None without a row that day."""
    entry_open = close = gross = net = np.nan
    if prices is None:
        status = NOT_TRADED
    else:
        entry_open, close = prices
        if pd.isna(entry_open):
            status = NO_OPEN
        else:
            status = SCORED
            gross = close / entry_open - 1
            net = net_return(gross, s)
    from_pick = ("data_date", CODE, "label", "screener_rank", "regression_rank", "predicted_net")
    return {column: pick[column] for column in from_pick} | {
        "result_date": result_date,
        "entry_open": entry_open,
        "Penutupan": close,
        "gross_return": gross,
        "net_return": net,
        "status": status,
    }


def _read(path: Path, columns: tuple[str, ...], numbers: dict) -> pd.DataFrame | None:
    """Read one of the tool's CSV files. None if the file is completely empty."""
    try:
        return pd.read_csv(
            path,
            encoding="utf-8-sig",  # Excel may add a byte order mark
            dtype={column: numbers.get(column, str) for column in columns},
            # Only a blank number is missing: NA and NULL are possible stock codes.
            keep_default_na=False,
            na_values={column: [""] for column in numbers},
        )
    except pd.errors.EmptyDataError:
        return None
    except (ValueError, TypeError) as error:
        raise DataError(f"cannot read {path.name}: {error}") from error


def _require_columns(path: Path, table: pd.DataFrame, columns: tuple[str, ...]) -> None:
    missing = [column for column in columns if column not in table.columns]
    if missing:
        raise DataError(f"{path.name}: missing column(s): {', '.join(missing)}")


def _require_values(path: Path, table: pd.DataFrame, columns: tuple[str, ...]) -> None:
    for column in columns:
        if (table[column].isna() | (table[column] == "")).any():
            raise DataError(f"{path.name}: column {column!r} has a blank value")


def _parse_dates(path: Path, table: pd.DataFrame, columns: tuple[str, ...]) -> None:
    """Turn `2026-12-22` text into dates, in place."""
    for column in columns:
        try:
            days = [date.fromisoformat(str(text)) for text in table[column]]
        except ValueError as error:
            raise DataError(f"{path.name}: column {column!r}: {error}") from error
        table[column] = pd.Series(days, index=table.index, dtype=object)
