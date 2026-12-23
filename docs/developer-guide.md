# Developer guide

How the code is laid out and how to change it safely. The approved design is in the [technical document](tech-doc.md), and the reasons for behaviour the design leaves open are in the [build plan](planning.md).

## Set up

```powershell
uv sync
uv run pytest
uv run ruff check .
uv run ruff format .
```

Use uv for every package change (`uv add`, `uv remove`). Do not edit `uv.lock` by hand.

## Data flow

```mermaid
flowchart LR
    raw["data/raw/*.xlsx"] --> load
    load --> features --> screen --> volatility
    volatility --> rank["rank_candidates"] --> report
    volatility --> model --> report
    report --> csv["watchlist and ranked CSV"]
    csv --> scorecard
    load --> scorecard --> card["scorecard.csv"]
```

The stages pass one pandas table along, one row per stock per day. Each stage returns a copy with more columns. `cli.py` chains them.

| Module | Does | Main functions |
|---|---|---|
| `config.py` | Reads and validates `config.toml` | `load_settings` |
| `load.py` | Reads, checks and combines the files | `load_folder` |
| `features.py` | Five ratios and the training target | `add_features`, `add_target` |
| `screen.py` | Stage 1, and the screener score | `screen`, `rank_candidates` |
| `volatility.py` | Stage 2 | `add_volatility`, `filter_volatility` |
| `model.py` | Stage 3 regression | `predict` |
| `pricing.py` | Ticks, fees, price limits | `break_even`, `price_limits`, `net_return` |
| `report.py` | CSV and console output | `build_watchlist`, `header_lines` |
| `scorecard.py` | Next-day results | `read_watchlists`, `score_picks` |
| `cli.py` | `check`, `run`, `score` | `main` |

Columns from the files keep their IDX names. The tool adds:

| Added by | Columns |
|---|---|
| `load` | `date`, `entry_open` |
| `features` | `ret`, `day_range`, `close_position`, `volume_surge`, `foreign_flow`, `target` |
| `screen`, `volatility` | `passed_screen`, `reject_reason`, `volatility`, `passed_volatility` |
| `rank_candidates` | `screener_score`, `screener_rank` |

`predict` returns `predicted_gross`, `predicted_net` and `regression_rank` in a separate table.

All ratios and returns are fractions. Settings ending in `_pct` are percentages.

## Rules that must hold

1. **No look-ahead.** Inputs for day *t* use data up to day *t*. Only `add_target` reads day *t+1*. The regression trains only on earlier dates.
2. **The target uses the next file date**, not the stock's next row. There is none if that date follows a suspected missing day.
3. **Every dropped or rejected row has a reason and is counted.**
4. **Every division is guarded** against zero.
5. **Fees, filters, ticks and price limits come from `config.toml`**, never from constants in code.
6. **Prices use `Decimal`.** With floats, an exact limit such as 186 can round up to 187.
7. **Never guess** the meaning of a column or a `Remarks` code.
8. **Never write to `data/raw`.**

The risks behind rules 1 and 2 are listed in [section 5 of the build plan](planning.md#5-where-look-ahead-could-slip-in).

## Tests

```powershell
uv run pytest
uv run pytest tests/test_screen.py
```

- There is one test file per module.
- Data is made up. `tests/fixtures/builders.py` provides `make_row` and `write_day`, which write small `.xlsx` files to a temporary folder.
- Tests read `tests/fixtures/config.toml`, so changing your own settings does not change the results. The exception is `test_project_config_loads`, which reads the project's `config.toml` and expects `amount_idr` 1,000,000 and `valid_until` 2026-12-31.
- Expected values are worked out by hand, not copied from the code's output.

Write the failing test first, then the code.

## Making changes

### Add a setting

1. Add it to `config.toml` and `tests/fixtures/config.toml`.
2. Add the field to `Settings` and validate it in `load_settings`.
3. Add tests in `tests/test_config.py`.

### Add a screener filter

Add a `(passed, reason)` pair to `checks` in `screen()`. The reason is counted and printed without further changes. Do not put `; ` in it, because that separates reasons.

### Change the CSV columns

Old output files are read back, so treat the columns as a stored format:

- `score` requires every column in `WATCHLIST_COLUMNS` in each saved watchlist. After adding or renaming one, older watchlists stop `score`.
- `scorecard.csv` must have exactly `SCORECARD_COLUMNS`, in that order, because new rows are appended by position.

Plan how existing files are handled before changing either.

### Change the regression inputs

`FEATURE_COLUMNS` in `features.py` sets the inputs. `model.py` and the blank-input warning in `report.py` follow it. The screener score uses its own list, `SCORE_INPUTS` in `screen.py`.

## Known gaps

| Gap | Where |
|---|---|
| Volume surge is not adjusted for share splits | `features.py` |
| `Remarks` is not decoded | `load.py`, `report.py` |
| The ARB rule does not fit every stock | `config.toml`, question Q1 |
| No holiday calendar | `report.next_weekday` |

The open questions, with the default used for each, are in [section 3 of the build plan](planning.md#3-open-questions).

## Claude Code

| Path | Holds |
|---|---|
| `CLAUDE.md` | Project instructions and hard rules |
| `.claude/agents/` | `planner`, `coder`, `reviewer`, `reader` |
| `.claude/rules/` | Rules for data handling and tests |
| `.claude/skills/` | `check-data` and `/daily-run` |
| `.claude/settings.json` | Permissions, including a block on editing `data/raw` |
