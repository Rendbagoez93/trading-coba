"""Commands: check, run, score."""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from idx_watchlist.config import ConfigError, Settings, load_settings
from idx_watchlist.features import add_features, add_target
from idx_watchlist.load import DataError, LoadResult, load_folder
from idx_watchlist.model import predict
from idx_watchlist.report import (
    build_ranked,
    build_watchlist,
    header_lines,
    table_lines,
    write_ranked,
    write_watchlist,
)
from idx_watchlist.scorecard import (
    append_scorecard,
    read_scorecard,
    read_watchlists,
    score_picks,
)
from idx_watchlist.screen import rank_candidates, screen
from idx_watchlist.volatility import add_volatility, filter_volatility


def main(argv: Sequence[str] | None = None, config_path: Path = Path("config.toml")) -> int:
    """Run one command and return the exit code."""
    parser = argparse.ArgumentParser(prog="idx_watchlist")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="load every file and report data problems")
    commands.add_parser("run", help="write the watchlist for the next trading day")
    commands.add_parser("score", help="record what happened to earlier picks")
    command = {"check": _check, "run": _run, "score": _score}[parser.parse_args(argv).command]

    try:
        command(load_settings(config_path))
    except ConfigError as error:
        _show(f"Config error: {error}", sys.stderr)
        return 1
    except DataError as error:
        _show(f"Data error: {error}", sys.stderr)
        return 1
    except OSError as error:
        problem = f"{error.filename}: {error.strerror}" if error.filename else str(error)
        _show(
            f"File error: {problem}\nIf the file is open in Excel, close it and run the "
            "command again.",
            sys.stderr,
        )
        return 1
    return 0


def _check(s: Settings) -> None:
    _show("\n".join(_report(load_folder(s.raw_dir))))


def _run(s: Settings) -> None:
    """Write the files for the latest data date, then print the watchlist."""
    loaded = load_folder(s.raw_dir)
    day = loaded.dates[-1]
    rows = add_features(loaded.rows, s)
    rows = add_target(rows, loaded.dates, loaded.gaps)
    rows = screen(rows, s)
    rows = filter_volatility(add_volatility(rows, s), s)
    ranked = rank_candidates(rows, day)
    model = predict(rows, day, s)

    everything = build_ranked(ranked, model, day, len(loaded.dates), s)
    watchlist = build_watchlist(ranked, model, day, len(loaded.dates), s)
    # Written before anything is printed, so a failed write never looks like success.
    ranked_path = write_ranked(everything, day, s)
    watchlist_path = write_watchlist(watchlist, day, s)

    lines = header_lines(loaded, rows, ranked, model, s)
    lines += ["", *table_lines(watchlist)]
    lines += ["", f"Watchlist saved to {watchlist_path}"]
    lines.append(f"All ranked stocks saved to {ranked_path}")
    _show("\n".join(lines))


def _score(s: Settings) -> None:
    """Add the results of earlier picks to the scorecard."""
    picks = read_watchlists(s.output_dir)
    if picks.empty:
        _show(f"Nothing to score: there are no earlier picks in {s.output_dir}")
        return

    recorded = read_scorecard(s.output_dir)
    new_rows, warnings = score_picks(picks, load_folder(s.raw_dir), recorded, s)
    lines = [f"New scorecard rows: {len(new_rows)}"]
    if not new_rows.empty:
        path = append_scorecard(new_rows, s.output_dir)
        lines += [
            f"  {status}  {count}" for status, count in new_rows["status"].value_counts().items()
        ]
        lines.append(f"Added to {path}")
    if warnings:
        lines += ["", *warnings]
    _show("\n".join(lines))


def _show(text: str, stream: TextIO | None = None) -> None:
    """Print as ASCII, so that any Windows console can show it."""
    print(text.encode("ascii", "backslashreplace").decode("ascii"), file=stream)


def _report(result: LoadResult) -> list[str]:
    kept = Counter(result.rows["date"])
    dropped = Counter(result.dropped["date"])
    lines = [
        f"Files: {len(result.dates)}, from {result.dates[0]} to {result.dates[-1]}",
        "",
        "Rows per date",
        f"  {'date':<10}  {'read':>7}  {'dropped':>7}  {'kept':>7}",
    ]
    counts = [(str(day), dropped[day], kept[day]) for day in result.dates]
    counts.append(("total", len(result.dropped), len(result.rows)))
    lines += [f"  {name:<10}  {out + left:>7}  {out:>7}  {left:>7}" for name, out, left in counts]

    reasons = Counter(result.dropped["reason"])
    lines += ["", "Dropped rows by reason"]
    lines += [f"  {reason}  {count}" for reason, count in sorted(reasons.items())] or ["  none"]
    lines += ["", f"Kept rows with no open price: {result.rows['entry_open'].isna().sum()}"]

    lines += ["", f"Warnings: {len(result.warnings)}"]
    lines += [f"  {warning}" for warning in result.warnings]

    lines += [
        "",
        "Remarks (not decoded: the meaning of each position is unknown)",
        f"  {'position':>8}  {'characters':<40}  new on latest date",
    ]
    lines += [
        f"  {row.position:>8}  {row.characters!r:<40}  {row.new_on_latest!r}"
        for row in result.remarks.itertuples()
    ]
    return lines
