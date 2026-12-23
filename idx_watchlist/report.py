"""Watchlist output: the two CSV files and the console view.

Nothing here reads data after the data date.
"""

import os
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from idx_watchlist.config import Settings
from idx_watchlist.features import FEATURE_COLUMNS
from idx_watchlist.load import CODE, LoadResult
from idx_watchlist.model import ModelResult
from idx_watchlist.pricing import break_even, price_limits
from idx_watchlist.screen import rejection_counts

WATCHLIST_COLUMNS: tuple[str, ...] = (
    "data_date",
    "forecast_date",
    "label",
    CODE,
    "screener_rank",
    "screener_score",
    "regression_rank",
    "predicted_gross",
    "predicted_net",
    "Penutupan",
    "volatility",
    "volume_surge",
    "foreign_flow",
    "break_even",
    "est_ara",
    "est_arb",
    "warnings",
)
PIPELINE_TEST = "PIPELINE TEST"
NOT_FILTERED = "Special-status filter not applied"
WARNING_SEPARATOR = "; "
# What the figures do not cover (planning.md, Q1, Q2 and Q15). Console only.
NOTES = (
    "  ARA and ARB are estimates from config.toml. Some stocks have traded below the "
    + "estimated ARB.",
    "  Holidays are not checked: the forecast date is the next weekday.",
    "  The meaning of Remarks is not known, so no special status is filtered out. The fees "
    + "are those in config.toml, not confirmed for your account.",
)

# The console view: heading, column, format. The CSV holds every column.
_VIEW = (
    ("Rank", "screener_rank", ".0f"),
    ("Code", CODE, ""),
    ("Score", "screener_score", ".3f"),
    ("Reg", "regression_rank", ".0f"),
    ("Gross", "predicted_gross", "+.2%"),
    ("Net", "predicted_net", "+.2%"),
    ("Close", "Penutupan", ",.0f"),
    ("Volat", "volatility", ".2%"),
    ("Surge", "volume_surge", ".2f"),
    ("Flow", "foreign_flow", "+.2f"),
    ("B/E", "break_even", ",.0f"),
    ("ARA", "est_ara", ",.0f"),
    ("ARB", "est_arb", ",.0f"),
)


def next_weekday(day: date) -> date:
    """The next Monday to Friday after `day`. Holidays are not known."""
    following = day + timedelta(days=1)
    while following.weekday() >= 5:  # Saturday or Sunday
        following += timedelta(days=1)
    return following


def build_watchlist(
    ranked: pd.DataFrame,
    model: ModelResult,
    data_date: date,
    file_count: int,
    s: Settings,
) -> pd.DataFrame:
    """The first `top_n` stocks in screener order."""
    return build_ranked(ranked, model, data_date, file_count, s).head(s.top_n)


def build_ranked(
    ranked: pd.DataFrame,
    model: ModelResult,
    data_date: date,
    file_count: int,
    s: Settings,
) -> pd.DataFrame:
    """Every ranked stock, in screener order, with `WATCHLIST_COLUMNS`."""
    table = ranked.merge(model.predictions, on=CODE, how="left")
    # With the regression skipped, the joined columns hold no numbers at all.
    table = table.astype(
        {"predicted_gross": float, "predicted_net": float, "regression_rank": "Int64"}
    )

    forecast = next_weekday(data_date)
    limits = [price_limits(close, forecast, s) or (pd.NA, pd.NA) for close in table["Penutupan"]]
    # Warnings that apply to every stock.
    shared = ["price limits expired"] if forecast > s.limits_valid_until else []
    table = table.assign(
        data_date=data_date,
        forecast_date=forecast,
        label=_label(file_count, s),
        break_even=[break_even(close, s) for close in table["Penutupan"]],
        est_ara=pd.array([upper for upper, _ in limits], dtype="Int64"),
        est_arb=pd.array([lower for _, lower in limits], dtype="Int64"),
        warnings=[_warnings(row, shared) for row in table.to_dict("records")],
    )
    return table[list(WATCHLIST_COLUMNS)]


def header_lines(
    loaded: LoadResult,
    rows: pd.DataFrame,
    ranked: pd.DataFrame,
    model: ModelResult,
    s: Settings,
) -> list[str]:
    """Every line printed before the table. `rows` is the table after both stages."""
    day = loaded.dates[-1]
    forecast = next_weekday(day)
    lines = [
        f"Data date: {day}",
        f"Forecast date: {forecast}",
        f"Label: {_label(len(loaded.dates), s)}",
        "",
        "Notes",
        *NOTES,
    ]
    if forecast > s.limits_valid_until:
        lines.append(
            f"  WARNING: the price limits in config.toml expired on {s.limits_valid_until}. "
            "ARA and ARB are left blank."
        )

    lines += ["", f"Load warnings: {len(loaded.warnings)}"]
    lines += [f"  {warning}" for warning in loaded.warnings]
    lines += ["", "Dropped at load, all files"]
    lines += _counts(dict(sorted(Counter(loaded.dropped["reason"]).items())))

    of_day = rows[rows["date"] == day]
    stages = (
        ("Traded on the data date", len(of_day)),
        ("Passed stage 1 (screener)", of_day["passed_screen"].sum()),
        (
            "Passed stage 2 (volatility)",
            (of_day["passed_screen"] & of_day["passed_volatility"]).sum(),
        ),
        ("Ranked", len(ranked)),
        ("On the watchlist", min(len(ranked), s.top_n)),
    )
    lines += ["", f"Rows on {day} left after each stage"]
    lines += _counts(dict(stages))
    lines += ["", f"Rejected on {day} (a stock with two reasons is counted in both)"]
    lines += _counts(rejection_counts(rows, day))

    lines += [
        "",
        f"Regression training: {model.training_rows} rows over {model.training_days} days",
        f"Left out of training, missing a ratio: {model.missing_ratio}",
        f"Left out of training, no next-day target: {model.missing_target}",
    ]
    if model.skipped_reason:
        lines.append(f"Regression skipped: {model.skipped_reason}")
    unpredicted = (~ranked[CODE].isin(model.predictions[CODE])).sum()
    lines.append(f"Ranked stocks with no prediction: {unpredicted}")
    return lines


def table_lines(table: pd.DataFrame) -> list[str]:
    """The console view: fewer columns than the CSV, with each pick's warnings below."""
    if table.empty:
        return ["No stocks on the watchlist."]

    records = table.to_dict("records")
    cells = [[heading for heading, _, _ in _VIEW]]
    cells += [
        ["-" if pd.isna(row[column]) else format(row[column], spec) for _, column, spec in _VIEW]
        for row in records
    ]
    widths = [max(map(len, column)) for column in zip(*cells)]
    lines = ["  ".join(cell.rjust(width) for cell, width in zip(row, widths)) for row in cells]

    warned = [f"  {row[CODE]}: {row['warnings']}" for row in records if row["warnings"]]
    if warned:
        lines += ["", "Warnings", *warned]
    return lines


def write_watchlist(table: pd.DataFrame, data_date: date, s: Settings) -> Path:
    """Write the watchlist of `data_date`, replacing an earlier one."""
    return _write(table, s.output_dir / f"watchlist_{data_date}.csv")


def write_ranked(table: pd.DataFrame, data_date: date, s: Settings) -> Path:
    """Write every ranked stock of `data_date`, replacing an earlier file."""
    return _write(table, s.output_dir / f"ranked_{data_date}.csv")


def _write(table: pd.DataFrame, path: Path) -> Path:
    """Write the whole file or nothing: a half-written CSV could be scored as if it were whole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # In the same folder, so that replacing is one step. `score` does not match this name.
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        table.to_csv(temporary, index=False, encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        # Name the file the user knows, not the temporary one.
        raise OSError(error.errno, error.strerror or str(error), str(path)) from error
    finally:
        temporary.unlink(missing_ok=True)  # already gone after a successful replace
    return path


def _label(file_count: int, s: Settings) -> str:
    """Stored in every row, so that pipeline-test picks stay recognisable later."""
    if file_count < s.pipeline_test_below_days:
        return f"{PIPELINE_TEST}{WARNING_SEPARATOR}{NOT_FILTERED}"
    return NOT_FILTERED


def _warnings(row: dict, shared: list[str]) -> str:
    """The warnings of one stock. `shared` holds those that apply to every stock."""
    found = []
    if row["Bid"] == 0:
        found.append("no bid")
    if row["Offer"] == 0:
        found.append("no offer")
    if row["predicted_net"] < 0:  # False where there is no prediction
        found.append("below fees")
    found += shared
    # The blank inputs are tested, not the missing prediction, which every stock has
    # when the whole regression is skipped.
    blank = [column for column in FEATURE_COLUMNS if pd.isna(row[column])]
    if blank:
        found.append(f"no prediction, blank input: {', '.join(blank)}")
    return WARNING_SEPARATOR.join(found)


def _counts(counts) -> list[str]:
    """One aligned line for each name and number, or `none`."""
    return [f"  {name:<32}  {count:>5}" for name, count in counts.items()] or ["  none"]
