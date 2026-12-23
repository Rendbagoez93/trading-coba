"""Commands: check, run, score."""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from idx_watchlist.config import ConfigError, load_settings
from idx_watchlist.load import DataError, LoadResult, load_folder


def main(argv: Sequence[str] | None = None, config_path: Path = Path("config.toml")) -> int:
    """Run one command and return the exit code."""
    parser = argparse.ArgumentParser(prog="idx_watchlist")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="load every file and report data problems")
    parser.parse_args(argv)

    try:
        result = load_folder(load_settings(config_path).raw_dir)
    except ConfigError as error:
        _show(f"Config error: {error}", sys.stderr)
        return 1
    except DataError as error:
        _show(f"Data error: {error}", sys.stderr)
        return 1
    _show("\n".join(_report(result)))
    return 0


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
