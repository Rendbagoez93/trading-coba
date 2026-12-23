# Build Plan: IDX Watchlist Tool (v1)

Status: **DRAFT**, 22 December 2026. Companion to `prd-overview.md` (what), `tech-doc.md` (how it is built) and `workflow.md` (what happens on each run).

**Goal:** `check`, `run` and `score` work on the 7 files in `data/raw/` and meet the 7-day success criteria in PRD section 8.

## 1. How to use this plan

Work through the phases in order. They follow tech-doc section 12, with a phase 0 for the baseline and a phase 7 for final verification. Tick a box only when its command has been run and gave the stated result.

For each phase:

1. `coder` writes the tests listed, runs them and sees them fail, then writes the code until they pass.
2. `coder` runs `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`.
3. `reviewer` checks the change against this plan, the docs and section 5 (look-ahead).
4. `coder` fixes the findings. The next phase starts after the exit criterion is met.

If a phase needs a behaviour this plan does not cover, stop and ask. `planner` then updates the plan.

### Rules for every phase

- Use uv only. Never edit `data/raw` or `uv.lock` by hand.
- Never guess the meaning of a column or a `Remarks` code.
- Inputs for day *t* use data up to day *t*. Only the target uses day *t+1*.
- Tests use made-up data and values worked out by hand. Real files are used only for the read-only runs in the exit criteria.
- Fees, filters, ticks and price limits come from `config.toml`, never from constants in code.
- Every dropped or rejected row has a reason and is counted.
- No automatic orders, scraping or live alerts.

## 2. What the data showed

The 7 files were profiled read-only on 22 December 2026.

| Finding | Effect on the build |
|---|---|
| 7 files, 6,621 rows (945 on 14 Dec, then 946 a day), 28 identical columns, no nulls | Expected totals for phase 2 |
| `Tanggal Perdagangan Terakhir` is text, such as `14 Des 2026`. Only `Des` has been seen | `load` needs its own date parser before January files arrive (Q7) |
| Every row carries its file's date, even with `Volume` 0 | The "did not trade on that date" rule removes nothing so far. `Volume` above 0 does the work: 777 rows dropped, 5,844 kept |
| No duplicate codes, no `Selisih` mismatches, no `Nilai / Volume` outside the day's range | These checks should print zero problems |
| `Open Price` and `First Trade` are always 0 together | The documented fallback never helps on these files |
| 1,737 of 5,844 traded rows have no open price, but only 11 of the 508 that pass stage 1 | They get no target and cannot be scored at the open (Q4) |
| `Open Price` and `First Trade` differ on 215 to 288 rows a day. The reason is unknown | Q3 |
| 107 traded rows above Rp14 went below the 7% lower limit. None went below 10% | The ARB rule in the docs does not fit every stock (Q1) |
| Prices follow the tick table, and no rise exceeds the ARA tiers | Those config values fit the data |
| `Sebelumnya` equals the previous file's `Penutupan` for every code except PRDA (17 to 18 Dec). One new code appears on 15 Dec | No sign of a missing day. A few mismatches are normal |
| `Remarks` is always 30 characters | Meaning still unknown (Q15) |

**Rows left after each stage**

| Date (Dec) | 14 | 15 | 16 | 17 | 18 | 21 | 22 | Total |
|---|---|---|---|---|---|---|---|---|
| Pass stage 1 | 84 | 78 | 64 | 68 | 81 | 70 | 63 | 508 |
| Also pass stage 2 | 51 | 61 | 53 | 58 | 73 | 63 | 56 | 415 |
| Also have 3 or more previous days | 0 | 0 | 0 | 57 | 73 | 63 | 56 | 249 |

Training has at most 57 + 73 + 63 = 193 rows, minus those with no open price the next day. They cover only 3 market days, so the regression output proves that the code runs and nothing more.

## 3. Open questions

The build uses the default until you answer. "Blocks" names work that cannot be called finished without an answer.

| # | Question | Blocks | Default until answered |
|---|---|---|---|
| Q1 | The docs say ARB is 7% above Rp14, but 107 rows traded below that and stopped at or above 10%. Which stocks have a different limit, and how are they identified? PACK is one: it passed stage 1 on 22 Dec and traded below the 7% limit that day | Trusting ARB prices | Use 7% from `config.toml` and call it "estimated". Every watchlist notes that some stocks have traded below it |
| Q2 | Limits expire on 31 Dec 2026. What are the new limits, and which days is IDX closed? | Limit prices from January | The forecast date is the next weekday, and the output says holidays are not checked. If it is after `valid_until`, warn and leave limits blank. **Risk:** if 31 Dec is not a trading day, the 30 Dec run shows limits that may already have changed |
| Q3 | What is the difference between `Open Price` and `First Trade`? Which is closer to the price you would get when buying at the open? | Trusting targets and results | Documented rule: `Open Price`, then `First Trade` if it is 0 |
| Q4 | How should a pick that traded but has no open price be recorded? The docs cover only "not traded" | None | Status `no open price`, result left blank, counted separately |
| Q5 | Does the date in `watchlist_YYYY-MM-DD.csv` mean the data date or the forecast date? | None | The data date, which is known for certain. Both dates are columns in the file |
| Q6 | Do days with `Volume` 0 count in the volume average and the volatility? | None | No. Workflow step 2 drops those rows, so "previous days" means days the stock traded |
| Q7 | Workflow section 7 lets only three problems stop a run. What about an unreadable date, a blank or non-numeric value, or an empty folder? | None | Stop and name the file, column and value. Accept Jan, Feb, Mar, Apr, Mei, Jun, Jul, Agu, Sep, Okt, Nov, Des. Anything else stops |
| Q8 | How many `Sebelumnya` mismatches mean a missing day? | None | More than 5% of the codes in both files. The highest seen so far is 1 code, about 0.1%. Fewer are listed as a note |
| Q9 | What happens to a stock that passes both stages but has under 3 previous days, so no volume surge? | None | It is not ranked, and is counted as "fewer than 3 previous days". None on 22 Dec |
| Q10 | What if no stock is left after stage 1 or 2? | None | Write a CSV with only the header, print counts per reason, exit normally |
| Q11 | May `score` and `run` be repeated? | None | `score` skips a pick already recorded (same data date and code). `run` replaces only the watchlist for the latest data date |
| Q12 | What if the file for the day after a pick is missing? | None | Leave the pick unscored and warn. It is scored once the missing file is added |
| Q13 | How few training rows are too few? | None | Skip the regression below 7 rows, because it estimates 6 numbers. This is a mathematical minimum, not a sign of quality |
| Q14 | PRD section 8 compares picks with the average of **all** passing stocks, but the watchlist keeps only 10. Should `run` also save every passing stock each day? | Starting the 40-day count | Answered 23 December: yes. `run` saves every ranked stock in `ranked_YYYY-MM-DD.csv` |
| Q15 | What does each `Remarks` position mean (SE-00013/BEI/11-2026)? What are your actual fee rates? | Relying on picks | Filter not applied, and every watchlist says so. Default fees |

### Choices the docs leave to the builder

- **Net prediction:** use the scorecard formula, `(1 + gross) × (1 - sell) / (1 + buy) - 1`, so predictions and results are comparable. For +0.6% it gives +0.135%, which matches the "about +0.14%" in the workflow.
- **Percentile rank:** rank divided by the number of ranked stocks, ties share the average, higher is better for all four inputs.
- **Equal scores:** ordered by `Kode Saham`.
- **Ranks:** both ranks are among all of today's ranked stocks, so a pick may show regression rank 23.
- **EWMA start:** the first `r²` of each stock. This matches the 69% in PRD section 5 (0.94⁶ = 0.690).

## 4. Column names added by the tool

IDX columns keep their original names. All ratios and returns are fractions (0.045 means 4.5%).

| Added in | Columns |
|---|---|
| `load` | `date`, `entry_open` (`Open Price`, else `First Trade`, else blank) |
| `features` | `ret`, `day_range`, `close_position`, `volume_surge`, `foreign_flow`, `target` |
| `screen` | `passed_screen`, `reject_reason`, later `screener_score`, `screener_rank` |
| `volatility` | `volatility`, `passed_volatility` |
| `model` | `predicted_gross`, `predicted_net`, `regression_rank` |

## 5. Where look-ahead could slip in

`reviewer` checks this list in every phase from 2 onwards.

| Risk | Guard |
|---|---|
| The volume average includes day *t* itself or later days | Average only rows before *t* |
| Volatility calculated once for the whole history | One trailing value per stock per day |
| Percentile ranks calculated across dates | Rank within one date only |
| The next-day price used as an input | Only `add_target` reads day *t+1*. `target` is never in the input list |
| The target uses the stock's next row instead of the next file date | Match on the next file date. No row there means no target |
| The gap check compares *t* with *t+1* | Its result may only remove targets, never change inputs |
| Training includes the day being forecast | Training uses only dates before it |
| `exclude_symbols` and thresholds chosen today are applied to past days | Accepted for training in v1. Must not be used to claim past performance |
| Old watchlists recreated with newer data | `run` writes only the latest date. `score` reads saved watchlists and never recalculates picks |

---

## Phase 0: Baseline

**Goal:** a known starting point. **Files:** none.

- [x] Run `uv sync`, then `uv lock --check`. Both succeed.
- [x] Run `uv run ruff check .`. It passes.
- [x] Run `uv run pytest`. It reports no tests collected, which is expected at this point.
- [x] Run `git status --short`. Nothing under `data/raw` or `output` is listed.
- [x] Delete `main.py` and make the first commit.

**Exit:** the four commands give the results above.

---

## Phase 1: `config` and `pricing`

**Goal:** validated settings, and correct ticks, fees and limits.
**Files:** `idx_watchlist/config.py`, `idx_watchlist/pricing.py`, `tests/test_config.py` (new), `tests/test_pricing.py`.

```python
# config.py
class ConfigError(ValueError)
@dataclass(frozen=True) Tier:  max_price: int; ara_pct, ara_idr, arb_pct, arb_idr: float | None
@dataclass(frozen=True) Tick:  below: int; size: int
@dataclass(frozen=True) Settings:
    raw_dir, output_dir: Path
    capital_idr, lot_size: int
    buy_pct, sell_pct: float                 # percent, as in config.toml
    min_value_idr, min_frequency, min_price: int
    min_volatility_pct: float
    exclude_symbols: tuple[str, ...]
    ewma_lambda: float; min_days_for_ewma: int
    volume_window, min_volume_days, pipeline_test_below_days, top_n: int
    limits_valid_until: date
    tiers: tuple[Tier, ...]; ticks: tuple[Tick, ...]
def load_settings(path: Path) -> Settings    # relative folders start at the config file's folder

# pricing.py
def tick_size(price: float, s: Settings) -> int
def round_to_tick(price: Decimal, up: bool, s: Settings) -> int
def lot_cost(price: int, s: Settings) -> float               # one lot plus buy fee
def break_even(entry: int, s: Settings) -> int
def net_return(gross: float, s: Settings) -> float
def price_limits(close: int, forecast_date: date, s: Settings) -> tuple[int, int] | None
                                             # (ARA, ARB), None after limits_valid_until
```

**Watch for:** calculate prices with `Decimal`, not floats. With floats, an exact limit such as 186 can become 186.00000000000003 and round up to 187. The tick is chosen from the **resulting** price, not the starting price.

- [x] Write the config tests:
  - The project's `config.toml` loads, with `capital_idr` 1,000,000 and `limits_valid_until` 2026-12-31.
  - A missing `[fees]` section, `buy_pct = -1`, `lot_size = 0` and `ewma_lambda = 1.5` each raise `ConfigError` naming the key.
  - Tiers or ticks out of ascending order raise `ConfigError`.
  - A tier with both `arb_pct` and `arb_idr`, or neither, raises `ConfigError`. The same holds for ARA.
  - `exclude_symbols = [" goto "]` loads as `("GOTO",)`, so a hand-typed code still excludes the stock.
- [x] See them fail, then write `config.py`.
- [x] Write the pricing tests from these tables:

| Function | Input | Expected | Working |
|---|---|---|---|
| `tick_size` | 199, 200, 499, 500, 1,995, 2,000, 4,990, 5,000 | 1, 2, 2, 5, 5, 10, 10, 25 | |
| `lot_cost` | 1,045 | 104,689.67 | 104,500 × 1.001815 |
| `break_even` | 1,000 | 1,005 | 1,001.815 / 0.997185 = 1,004.64 |
| `break_even` | 1,045 | 1,050 | 1,046.897 / 0.997185 = 1,049.85 |
| `break_even` | 199 | 200 | 199.92, tick 1 |
| `break_even` | 200 | 202 | 200.93, tick 2 |
| `break_even` | 4,990 | 5,025 | 5,013.17, tick 25 after crossing 5,000 |
| `net_return` | 0.006 | 0.001351 | 1.006 × 0.995378 - 1 |
| `net_return` | 0 | -0.004622 | 0.997185 / 1.001815 - 1 |

| `price_limits` for close | ARA | ARB | Working |
|---|---|---|---|
| 10 | 11 | 9 | Rp1 either way |
| 14 | 18 | 13 | 18.9 down, 14 - 1 |
| 15 | 20 | 14 | 20.25 down, 13.95 up |
| 190 | 256 | 177 | 256.5 down with tick 2, 176.7 up |
| 200 | 270 | 186 | Both exact |
| 202 | 252 | 188 | 252.5 down with tick 2, 187.86 up with tick 1 |
| 1,045 | 1,305 | 975 | 1,306.25 down, 971.85 up |
| 5,000 | 6,250 | 4,650 | Both exact |
| 5,025 | 6,025 | 4,680 | 6,030 down with tick 25, 4,673.25 up with tick 10 |

  - Forecast date 2026-12-31 returns limits. 2027-01-01 returns `None`.
- [x] See them fail, then write `pricing.py`.

**Exit:** `uv run pytest tests/test_config.py tests/test_pricing.py` passes, and `uv run ruff check .` is clean.

---

## Phase 2: `load` and `check`

**Goal:** one checked table from all files, and a report of every data problem.
**Files:** `idx_watchlist/load.py`, `idx_watchlist/cli.py`, `idx_watchlist/__main__.py`, `tests/fixtures/builders.py` (new), `tests/test_load.py`, `tests/test_cli.py` (new).

```python
# load.py
class DataError(Exception)                   # problems that stop the run
REQUIRED_COLUMNS: tuple[str, ...]            # the 17 columns the tool uses, listed below
@dataclass(frozen=True) LoadResult:
    rows: pd.DataFrame                       # kept rows, sorted by date then Kode Saham
    dates: tuple[date, ...]                  # every file date, ascending
    dropped: pd.DataFrame                    # date, Kode Saham, reason
    gaps: frozenset[date]                    # file dates that follow a suspected missing day
    warnings: tuple[str, ...]
    remarks: pd.DataFrame                    # position (1-30), characters, new_on_latest
def parse_idx_date(text: str) -> date
def read_day(path: Path) -> tuple[date, pd.DataFrame]
def load_folder(raw_dir: Path) -> LoadResult

# cli.py
def main(argv: Sequence[str] | None = None, config_path: Path = Path("config.toml")) -> int

# tests/fixtures/builders.py
def make_row(code: str, **changes) -> dict   # a valid made-up row based on workflow section 4
def write_day(folder: Path, day: str, rows: list[dict]) -> Path
```

Required columns: `Kode Saham`, `Remarks`, `Sebelumnya`, `Open Price`, `Tanggal Perdagangan Terakhir`, `First Trade`, `Tertinggi`, `Terendah`, `Penutupan`, `Selisih`, `Volume`, `Nilai`, `Frekuensi`, `Offer`, `Bid`, `Foreign Sell`, `Foreign Buy`.

**Watch for**
- Run the gap check and the `Remarks` list on all rows, before `Volume` 0 rows are dropped.
- Skip `~$*.xlsx`, which Excel creates while a file is open.
- Read `Kode Saham` and `Remarks` as text.
- `__main__.py` must pass the return value of `main()` on as the exit code.
- Fixture `.xlsx` files are written to a temporary folder by the builders, so no binary files are committed.

- [x] Write the date tests: `14 Des 2026` gives 2026-12-14, `4 Jan 2027` gives 2027-01-04, `3 Mei 2027` gives 2027-05-03. `14 Xyz 2026` raises `DataError` containing that text.
- [x] Write the tests for problems that stop the run (`DataError`):
  - No `Frekuensi` column: the message names the column and file.
  - The same code twice in one file: the message names the code.
  - Two files with the same date: the message names both files.
  - A blank `Volume`: the message names the file and column.
  - An empty folder: the message names the folder.
- [x] Write the tests for warnings and drops:

| Made-up case | Expected |
|---|---|
| `Sebelumnya` 1,000, `Penutupan` 1,045, `Selisih` 40 | Kept, with a warning naming code and date (should be 45) |
| `Nilai` 31,050,000,000, `Volume` 30,000,000, range 995 to 1,060 | No warning (1,035) |
| Same row with `Nilai` 31,050,000 | Warning (1.035 is outside the range) |
| `Volume` 0 | Dropped, reason `volume 0`, no division error |
| Date older than the file's latest date | Dropped, reason `not traded on file date` |
| `Open Price` 0, `First Trade` 1,010 | `entry_open` is 1,010 |
| Both 0 | `entry_open` blank, row kept |
| 40 codes on two days, 1 `Sebelumnya` mismatch (2.5%) | `gaps` empty, code listed as a note |
| 40 codes on two days, 3 mismatches (7.5%) | `gaps` holds the later date, with a warning |
| Position 3 is `M` on day 1 and `X` on day 2 | Position 3 lists `M` and `X`, with `X` new on the latest date |

- [x] See them fail, then write `load.py`.
- [x] Write the CLI tests: `check` returns 0 on good files and on files with warnings only, 1 on a `DataError` with the message and no traceback, and 1 on a `ConfigError`.
- [x] See them fail, then add `check` to `cli.py`. It prints rows per date, drops by reason, rows without an open price, warnings and the `Remarks` table. It states that `Remarks` is not decoded.
- [x] Run `check` on the 7 real files and compare:

| Item | Expected |
|---|---|
| Files and dates | 7, from 14 to 22 Dec 2026 |
| Rows read, dropped, kept | 6,621, 777, 5,844 |
| Drop reasons | All `volume 0` |
| Kept rows with no open price | 1,737 |
| `Selisih` and unit warnings | 0 and 0 |
| Suspected gaps | None. PRDA listed as a note on 18 Dec |

**Exit:** `uv run pytest` passes, and `uv run python -m idx_watchlist check` exits 0 with the values above. If a number differs, find out why before continuing. Do not adjust the code just to match.

---

## Phase 3: `features` and `screen`

**Goal:** five ratios, a target, and a pass or a reason for every row.
**Files:** `idx_watchlist/features.py`, `idx_watchlist/screen.py`, `tests/test_features.py`, `tests/test_screen.py`.

```python
# features.py
FEATURE_COLUMNS = ("ret", "day_range", "close_position", "volume_surge", "foreign_flow")
def add_features(rows: pd.DataFrame, s: Settings) -> pd.DataFrame
def add_target(rows: pd.DataFrame, dates: Sequence[date], gaps: Collection[date]) -> pd.DataFrame

# screen.py
def screen(rows: pd.DataFrame, s: Settings) -> pd.DataFrame
def rejection_counts(rows: pd.DataFrame, day: date) -> pd.Series    # reason -> count
```

- [x] Write the feature tests:

| Case | Expected | Working |
|---|---|---|
| Workflow section 4 row | `ret` 0.045, `day_range` 0.065, `foreign_flow` 0.10 | |
| Same row | `close_position` 0.76923 | 50 / 65 |
| Previous volumes 10, 15 and 20 million, today 30 million | `volume_surge` 2.0 | Average is 15 million |
| Only 2 previous days | `volume_surge` blank | |
| Previous volumes 1,000 then twenty of 100, today 300 | 3.0 | Only the last 20 count. Using all 21 would give 2.1 |
| High equals low | `close_position` 0.5 | |
| `Sebelumnya` 0 | `ret` and `day_range` blank, no error | |

- [x] Write the target tests:
  - Next day opens at 1,050 and closes at 1,065: 0.0142857 (15 / 1,050).
  - No open price the next day: blank.
  - Stock present on days 1 and 3 but not on day 2: day 1 is blank and does not use day 3.
  - Day 2 is in `gaps`: every day 1 target is blank.
  - The latest day: always blank.
- [x] Write the look-ahead test: multiply every price and volume on day *t+1* by 10. The five ratios for day *t* and earlier are unchanged.
- [x] See them fail, then write `features.py`.
- [x] Write the screener tests. Start from the workflow section 4 row, which passes, and change one value at a time:

| Changed value | Passes | Fails |
|---|---|---|
| `Nilai` | 10,000,000,000 | 9,999,999,999 |
| `Frekuensi` | 1,000 | 999 |
| `Penutupan`, minimum price | 100 | 99 |
| `Penutupan`, one lot plus fee | 9,975 (Rp999,310) | 10,000 (Rp1,001,815) |
| `exclude_symbols` | Code not listed | Code listed |

  - A row failing two filters shows both reasons.
  - Every row with `passed_screen` false has a reason. Every passing row has an empty one.
- [x] See them fail, then write `screen.py`.
- [x] Compare the real data with a one-off, read-only `uv run python -c` command. Do not save a script.

**Exit:** `uv run pytest` passes. Real rows passing stage 1 are 84, 78, 64, 68, 81, 70 and 63.

---

## Phase 4: `volatility` and the screener score

**Goal:** stage 2, then the ranking that orders the watchlist.
**Files:** `idx_watchlist/volatility.py`, `idx_watchlist/screen.py`, `tests/test_volatility.py`, `tests/test_screen.py`.

```python
# volatility.py
def add_volatility(rows: pd.DataFrame, s: Settings) -> pd.DataFrame
def filter_volatility(rows: pd.DataFrame, s: Settings) -> pd.DataFrame  # adds the flag and reason

# screen.py
def rank_candidates(rows: pd.DataFrame, day: date) -> pd.DataFrame
    # stocks of that day passing both stages, with score and rank, best first
```

**Watch for:** calculate volatility on **all** kept rows of a stock, not only on days it passed the screener. "Days" means that stock's own rows up to day *t*.

- [x] Write the volatility tests:

| Returns of one stock | Expected on the last day | Working |
|---|---|---|
| +1.0%, -2.0%, +1.5%, +4.5% | 0.02622 | Root of 0.00275 / 4 |
| One day, +2.0% | 0.02 | |
| 19 days of 1%, then 3% (20 days) | 0.012166 | EWMA: 0.94 × 0.0001 + 0.06 × 0.0009 = 0.000148. A simple average would give 0.011832 |
| 3%, then 19 days of 0% | 0.016666 | 0.0009 × 0.94¹⁹ (0.30862) = 0.00027776 |
| One day of 1.49%, and one of 1.51% | Fails, and passes | Threshold 1.5% |

  - Look-ahead: changing the return on day *t+1* leaves the value for day *t* unchanged.
  - Two stocks in one table do not affect each other.
- [x] See them fail, then write `volatility.py`.
- [x] Write the ranking test:

| Stock | Close position | Surge | Flow | Volatility | Percentile ranks | Score | Rank |
|---|---|---|---|---|---|---|---|
| AAAA | 0.9 | 2.0 | 0.10 | 0.030 | 1.00, 0.75, 1.00, 0.75 | 0.875 | 1 |
| CCCC | 0.7 | 1.0 | 0.00 | 0.040 | 0.75, 0.25, 0.50, 1.00 | 0.625 | 2 |
| BBBB | 0.5 | 3.0 | -0.05 | 0.020 | 0.50, 1.00, 0.25, 0.25 | 0.500 | 3 |
| DDDD | 0.2 | 1.5 | 0.05 | 0.025 | 0.25, 0.50, 0.75, 0.50 | 0.500 | 4 |

  - BBBB and DDDD are equal, so the code decides.
  - A fifth stock with a blank `volume_surge` is not ranked and does not change these scores.
  - Rows from another date do not change these scores.
- [x] See them fail, then write `rank_candidates`.

**Exit:** `uv run pytest` passes. Real rows passing both stages are 51, 61, 53, 58, 73, 63 and 56, and 56 stocks are ranked on 22 Dec.

---

## Phase 5: `model`

**Goal:** a pooled regression that trains only on the past and says when it cannot run.
**Files:** `idx_watchlist/model.py`, `tests/test_model.py`.

```python
MIN_TRAINING_ROWS = 7
@dataclass(frozen=True) ModelResult:
    predictions: pd.DataFrame     # Kode Saham, predicted_gross, predicted_net, regression_rank
    training_rows: int
    training_days: int
    skipped_reason: str | None
def predict(rows: pd.DataFrame, day: date, s: Settings) -> ModelResult
```

Training rows are dated before `day`, passed both stages, and have all five ratios and a target.

- [x] Write the exact-fit test. With inputs in the order of `FEATURE_COLUMNS`, the made-up rule is `target = 0.01 + 0.02a - 0.01b + 0.03c + 0d + 0.04e`:

| Training inputs | Target |
|---|---|
| All 0 | 0.01 |
| Only a = 1 | 0.03 |
| Only b = 1 | 0.00 |
| Only c = 1 | 0.04 |
| Only d = 1 | 0.01 |
| Only e = 1 | 0.05 |
| All 1 | 0.09 |

  - Today's stock with a = 1 and e = 1: gross 0.07, rank 1.
  - Today's stock with all inputs 0.5: gross 0.05, net 0.045147 (1.05 × 0.995378 - 1), rank 2.
- [x] Write the other tests:
  - 6 training rows: `skipped_reason` is set, predictions are empty, no error.
  - No training rows at all: same behaviour.
  - A past row that failed a stage, given an extreme target, does not change the predictions.
  - A row dated on or after `day`, given an extreme target, does not change the predictions.
  - No candidates today: predictions are empty, no error.
- [x] See them fail, then write `model.py`.

**Exit:** `uv run pytest` passes. On the real files for 22 Dec, training uses 3 days and at most 193 rows, and gives 56 predictions. Record the exact row count here: 190.

---

## Phase 6: `report`, `scorecard` and the CLI

**Goal:** `run` writes a watchlist, and `score` records results once each.
**Files:** `idx_watchlist/report.py`, `idx_watchlist/scorecard.py`, `idx_watchlist/cli.py`, `tests/test_report.py` (new), `tests/test_scorecard.py` (new), `tests/test_cli.py`.

```python
# report.py
WATCHLIST_COLUMNS: tuple[str, ...]
def next_weekday(day: date) -> date
def build_watchlist(ranked: pd.DataFrame, model: ModelResult, data_date: date,
                    file_count: int, s: Settings) -> pd.DataFrame
def build_ranked(ranked: pd.DataFrame, model: ModelResult, data_date: date,
                 file_count: int, s: Settings) -> pd.DataFrame    # every ranked stock
def header_lines(loaded: LoadResult, rows: pd.DataFrame, ranked: pd.DataFrame,
                 model: ModelResult, s: Settings) -> list[str]    # every line before the table
def table_lines(table: pd.DataFrame) -> list[str]
def write_watchlist(table: pd.DataFrame, data_date: date, s: Settings) -> Path
def write_ranked(table: pd.DataFrame, data_date: date, s: Settings) -> Path

# scorecard.py
SCORECARD_COLUMNS: tuple[str, ...]
def read_watchlists(output_dir: Path) -> pd.DataFrame
def read_scorecard(output_dir: Path) -> pd.DataFrame
def score_picks(picks: pd.DataFrame, loaded: LoadResult, recorded: pd.DataFrame,
                s: Settings) -> tuple[pd.DataFrame, list[str]]     # new rows, warnings
def append_scorecard(new_rows: pd.DataFrame, output_dir: Path) -> Path
```

**Watchlist columns:** `data_date`, `forecast_date`, `label`, `Kode Saham`, `screener_rank`, `screener_score`, `regression_rank`, `predicted_gross`, `predicted_net`, `Penutupan`, `volatility`, `volume_surge`, `foreign_flow`, `break_even`, `est_ara`, `est_arb`, `warnings`.

**Scorecard columns:** `data_date`, `result_date`, `Kode Saham`, `label`, `screener_rank`, `regression_rank`, `predicted_net`, `entry_open`, `Penutupan`, `gross_return`, `net_return`, `status`.

`label` is stored in every row because a CSV has no place for a heading. Pipeline-test picks must stay recognisable later.

**Decided on 23 December 2026**

- `run` also writes `output/ranked_YYYY-MM-DD.csv`: every ranked stock, with the watchlist columns. It is written before the watchlist, and `score` does not read it.
- CSV files are comma separated with a decimal point, in UTF-8.
- `run` also prints the load warnings and the rows dropped at load, by reason.
- The ARB (Q1) and holiday (Q2) notes are printed on the console only. A CSV with no stocks has only its header.
- Short history is shown by `label`, not repeated in `warnings`.
- `score` uses the next file date even after a holiday, unless that date is in `gaps`.
- A pick whose next-day row was dropped for `negative volume` is not recorded. `score` warns about it.
- A damaged CSV, or one saved again in another format, stops `score` with the file named.
- `score` uses the fees in `config.toml` at the time it runs.
- A repeated `run` replaces the files for that data date.

- [x] Write the report tests:
  - `next_weekday`: Tue 22 Dec gives 23 Dec, Fri 18 Dec gives 21 Dec, Thu 31 Dec gives 1 Jan 2027.
  - A close of 1,045 gives break-even 1,050, ARA 1,305 and ARB 975.
  - Data date 31 Dec 2026: both limits are blank, with a warning about the expiry.
  - 12 ranked stocks and `top_n` 10: 10 rows in screener order, even when the regression order differs.
  - 119 files: label contains `PIPELINE TEST`. 120 files: it does not. Both say `Special-status filter not applied`.
  - Predicted gross 0.004 gives net -0.00064 and a "below fees" warning. Gross 0.006 gives no such warning.
  - `Bid` 0 or `Offer` 0 gives a "no bid" or "no offer" warning.
  - Regression skipped: its columns are blank and the header gives the reason.
  - A ranked stock missing from `model.predictions` (a blank `ret` or `day_range`): it stays in screener order, its regression columns are blank, it gets a warning, and the header counts such stocks.
  - No stocks: the CSV has only the header.
- [x] See them fail, then write `report.py`.
- [x] Write the scorecard tests:

| Pick on day 1, then on day 2 | Expected |
|---|---|
| Opens 1,050, closes 1,065 | `scored`, gross 0.014286, net 0.009598 (1,062.002 / 1,051.906 - 1) |
| `Volume` 0, or code missing | `not traded`, returns blank |
| Traded with no open price | `no open price`, returns blank |
| Day 2 is in `gaps`, or day 1 is not loaded | No row, one warning |
| No day 2 file yet | No row, reported as waiting |
| `score` run twice | The second run adds no rows |

  - An empty watchlist file and an empty output folder cause no error.
- [x] See them fail, then write `scorecard.py`.
- [x] Write the CLI tests with 7 made-up daily files:
  - `run` returns 0, writes one watchlist named after the last file's date, and prints `PIPELINE TEST`.
  - `run` when every stock is rejected returns 0 and prints counts per reason.
  - `score` with no earlier picks returns 0 and says there is nothing to score.
  - `run` with 6 files, adding a seventh, then `score`: one scorecard row per pick.
  - A missing column makes `run` return 1 without writing a watchlist.
  - An output file that cannot be written, for example because it is open in Excel, returns 1 with a clear message.
- [x] See them fail, then add `run` and `score`. `run` does not call `score`, and creates `output/` if needed.
- [x] `run` prints, in order: data date, forecast date, label, notes (Q1, Q2 and Q15), rows left after each stage, rejection counts, training rows and days, then the table.

**Exit:** `uv run pytest` and `uv run ruff check .` pass. `uv run python -m idx_watchlist run` exits 0 and writes `output/watchlist_2026-12-22.csv` with 10 rows.

---

## Phase 7: Final verification

**Goal:** show that the PRD section 8 criteria for 7 days are met. No new features.

- [x] Run `check`, `score`, then `run`, in the order of workflow section 2. All exit 0. `score` has nothing to do unless an earlier watchlist exists.

| PRD section 8 criterion | Evidence |
|---|---|
| All files load | `check` shows 7 dates and 6,621 rows read |
| Checks pass or explain why not | 0 `Selisih` and unit warnings, 777 drops with a reason, PRDA listed |
| Both rankings are produced | `screener_rank` and `regression_rank` filled for all 10 picks |
| Hand-checked calculations match | Next step |
| Not shown as reliable | `PIPELINE TEST` and `Special-status filter not applied` on the console and in the CSV |

- [x] For the first, fifth and tenth picks, `coder` lists the raw values read from the files. You or `reviewer` recalculate these with a calculator and compare:
  - return, range, close position and foreign flow
  - volume surge and volatility, from the stock's daily rows
  - break-even, ARA and ARB
- [x] Add up one pick's screener score by hand from its four percentile ranks.
- [x] Look-ahead on real data: load a temporary copy of the first 6 files, then all 7. The ratios, volatility and pass flags up to 21 Dec are identical. Targets for 21 Dec differ, as they should.
- [x] Confirm that `data/raw` is unchanged by comparing file hashes from before and after.
- [x] `reviewer` reviews the whole project against section 5 and the rules in section 1.
- [ ] When the 23 Dec file arrives, run `check`, `score` and `run`. Each of the 10 picks gets one scorecard row.

**Results, 23 December 2026**

- `check`, `score` and `run` exit 0 on the 7 files. `score` reports 10 picks waiting.
- ASPR, CUAN and DSSA (picks 1, 5 and 10) were recalculated from the raw files without the tool's code. Every value the CSVs hold matches. ASPR's screener score is (50 + 54 + 33 + 53) / (4 × 56) = 0.848214.
- `data/raw` hashes are the same before and after.
- Fixed after the review: `run` now counts past rows left out of training (166 missing a ratio, 3 with no next-day target).

**Remaining differences**

- The last box waits for the 23 December file.
- Volume surge is not adjusted for share splits. PRDA on 18 Dec looks like a 1:5 split (inferred from the price): its surge is 9.69, and about 1.94 if adjusted. No ranked stock is affected today.
- `test_project_config_loads` asserts `valid_until` 2026-12-31, so the update in section 6 makes one test fail.

**Exit:** every box is ticked, and remaining differences are listed for you.

---

## 6. After v1

| When | What |
|---|---|
| Before the 30 Dec evening run | Answer Q2. Update the limits and `valid_until` in `config.toml`, and check them against BEST |
| First January file | Run `check` first: new month text, new year, possibly new limits |
| Before counting unseen days | Answer Q1, Q3, Q14 and Q15 |
| 20 days per stock | Volatility switches to EWMA. Compare one stock by hand |
| 40 unseen days | Compare picks after fees with the average of all passing stocks, and the regression with the screener. Until then the screener orders the list |
| 120 files | The `PIPELINE TEST` label goes away by itself. That means enough history for a first evaluation, not proof that picks work |

## 7. Changes to the approved docs, if you agree

- Tech-doc section 4: add `test_config.py`, `test_report.py`, `test_scorecard.py`, `test_cli.py` and `tests/fixtures/builders.py`.
- Workflow section 5: add the 5% gap threshold (Q8).
- Workflow section 7: add the extra problems that stop a run (Q7).
- PRD section 7 and tech-doc section 4: add `ranked_YYYY-MM-DD.csv`.
- PRD section 3 and tech-doc section 7: correct the ARB rule once Q1 is answered.
