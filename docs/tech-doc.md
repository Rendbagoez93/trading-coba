# Technical Document: IDX Watchlist Tool (v1)

Status: **APPROVED**, 22 December 2026. Companion to `prd-overview.md`, which defines what the tool does. This file defines how it is built. Ready to build, following section 12.

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows |
| Python | 3.14.3 |
| Package and environment manager | uv |
| Interface | Command line (PowerShell) |
| Input | `.xlsx`, one file per trading day |
| Output | Console table and `.csv` |
| Storage | Local files, no database |
| Network | Needed only to install packages |

On 22 December 2026, the packages in section 3 were downloaded successfully as builds for Windows 64-bit and Python 3.14. `uv lock` (uv 0.11.32, on Linux) also resolved them together. They have not been installed or run on a Windows machine.

## 2. Tech stack

| Layer | Choice | Why | Not chosen |
|---|---|---|---|
| Data handling | pandas | Reads Excel, groups by stock and date | Polars: fast, but speed is not a problem at this size |
| Excel reader | openpyxl | Engine pandas uses for `.xlsx` | xlwings: needs Excel installed |
| Math | numpy | Vector calculations | |
| Model | scikit-learn `LinearRegression` | Small, clear fit and predict interface | statsmodels: better for p-values, add later if needed |
| Volatility | pandas `ewm` | Built in | `arch`: only needed for GARCH |
| Config | `tomllib` (standard library) | No extra package, allows comments | YAML: needs a package |
| CLI | `argparse` (standard library) | Three commands do not need more | Typer, Click |
| Tests | pytest | Simple test files | |
| Lint and format | ruff | One tool for both | |

## 3. Dependencies

### Direct

| Package | Version | Type | Used in |
|---|---|---|---|
| pandas | 3.1.2 | Runtime | All data modules |
| numpy | 2.5.5 | Runtime | `features.py`, `volatility.py` |
| scikit-learn | 1.10.0 | Runtime | `model.py` |
| openpyxl | 3.1.5 | Runtime | `load.py` |
| pytest | 9.2.0 | Development | `tests/` |
| ruff | 0.17.8 | Development | Whole project |

### Installed automatically

scipy 1.18.1, joblib 1.6.0, threadpoolctl 3.8.0, narwhals 2.31.0, cloudpickle 3.1.3, python-dateutil 4.0.0, tzdata 2026.6, et-xmlfile 2.0.0, packaging 26.4, pluggy 1.7.0, iniconfig 2.3.1, pygments 2.21.0. On Windows, `colorama` 0.4.6 is added for pytest.

### Standard library

`argparse`, `tomllib`, `pathlib`, `logging`, `math`, `datetime`, `dataclasses`.

### Project files

Dependencies are declared in `pyproject.toml` (section 10). uv writes the exact versions of every package, including indirect ones, to `uv.lock`. Commit both files, plus `.python-version`. No `requirements.txt` is needed.

### Setup

From the project folder:

```powershell
uv sync
```

This creates `.venv`, installs the runtime and development packages, and follows `uv.lock` once it exists. You do not need to activate the environment: `uv run` uses it.

For a new project, `uv sync` also creates `uv.lock` on its first run.

### Changing dependencies

| Task | Command |
|---|---|
| Add a runtime package | `uv add <package>` |
| Add a development package | `uv add --dev <package>` |
| Remove a package | `uv remove <package>` |
| Upgrade one package | edit its version in `pyproject.toml`, then `uv sync` |
| Check that the lock file is current | `uv lock --check` |
| Make a `requirements.txt` for someone without uv | `uv export --format requirements-txt -o requirements.txt` |

## 4. Folder structure

```text
idx-watchlist/
├── CLAUDE.md                      project instructions for Claude Code
├── .claude/
│   ├── settings.json              shared permissions
│   ├── settings.local.json        personal overrides, not committed
│   ├── rules/
│   │   ├── data-handling.md
│   │   └── testing.md
│   └── skills/
│       ├── check-data/
│       │   └── SKILL.md
│       └── daily-run/
│           └── SKILL.md
├── idx_watchlist/
│   ├── __init__.py
│   ├── __main__.py                allows `uv run python -m idx_watchlist`
│   ├── cli.py                     commands
│   ├── config.py                  reads and validates config.toml
│   ├── load.py                    reads and checks .xlsx files
│   ├── screen.py                  stage 1
│   ├── volatility.py              stage 2
│   ├── features.py                model inputs and target
│   ├── model.py                   stage 3
│   ├── pricing.py                 ticks, fees, price limits
│   ├── report.py                  watchlist output
│   └── scorecard.py               next-day results
├── tests/
│   ├── fixtures/                  small made-up .xlsx files
│   ├── test_load.py
│   ├── test_screen.py
│   ├── test_volatility.py
│   ├── test_features.py
│   ├── test_model.py
│   └── test_pricing.py
├── data/
│   └── raw/                       your IDX files, never edited
├── output/                        watchlists and scorecard.csv
├── docs/
│   ├── prd-overview.md
│   ├── tech-doc.md
│   └── workflow.md
├── config.toml
├── pyproject.toml                 dependencies, pytest and ruff settings
├── uv.lock                        exact versions, written by uv
├── .python-version                3.14.3
└── .gitignore
```

### About `.skills/`
Claude Code loads project skills from `.claude/skills/<name>/SKILL.md`. A `.skills/` folder at the root is not one of the locations it reads, so this layout puts skills inside `.claude/`. If another tool you use requires `.skills/`, tell me which one.

## 5. Modules and data flow

```text
data/raw/*.xlsx
  -> load        one table, all days, checked
  -> features    ratios per stock per day, plus next-day target
  -> screen      stage 1 filters
  -> volatility  stage 2 filter
  -> model       stage 3 prediction
  -> report      output/watchlist_YYYY-MM-DD.csv
  -> scorecard   output/scorecard.csv
```

| Module | Takes | Returns | Must handle |
|---|---|---|---|
| `config` | `config.toml` | Settings object | Missing or negative values |
| `load` | Folder path | One DataFrame | Missing columns, duplicates, zero `Open Price`, gaps between days |
| `features` | Loaded data | Data with five ratios and target | High equals low, zero volume, gaps in dates |
| `screen` | Data, settings | Data with pass flag and reason | Every rejection has a reason |
| `volatility` | Data | Data with volatility column | Fewer than 20 days |
| `model` | Passing rows | Predicted returns | Too few rows, no training days |
| `pricing` | Price, settings | Tick, break-even, ARA, ARB | Date after the limits expire |
| `report` | Results | CSV and console table | Zero candidates |
| `scorecard` | Old watchlists, new data | Results after fees | Stock missing on the next day |

**Trading dates** come from `Tanggal Perdagangan Terakhir` inside the file, not from the file name. A file's date is the latest value in that column. A stock with an older value did not trade that day and is dropped.

**No look-ahead:** inputs for day *t* use only data up to day *t*. Only the target uses day *t+1*.

## 6. Commands

| Command | Does |
|---|---|
| `uv run python -m idx_watchlist check` | Loads all files and reports data problems, including `Remarks` patterns |
| `uv run python -m idx_watchlist run` | Produces the watchlist for the next trading day |
| `uv run python -m idx_watchlist score` | Compares earlier picks with what happened |

## 7. Configuration

`config.toml`

```toml
[data]
raw_dir = "data/raw"
output_dir = "output"

[capital]
amount_idr = 1_000_000
lot_size = 100

[fees]            # defaults until your actual rates are known
buy_pct = 0.1815
sell_pct = 0.2815

[filters]         # untested starting values
min_value_idr = 10_000_000_000
min_frequency = 1000
min_price = 100
min_volatility_pct = 1.5
exclude_symbols = []     # stock codes to skip, filled in by you

[volatility]
ewma_lambda = 0.94
min_days_for_ewma = 20

[model]
volume_window = 20
min_volume_days = 3
pipeline_test_below_days = 120

[output]
top_n = 10

# Regular board limits. Recheck after valid_until.
[price_limits]
valid_until = 2026-12-31
tiers = [
  { max_price = 10,      ara_idr = 1,  arb_idr = 1 },
  { max_price = 14,      ara_pct = 35, arb_idr = 1 },
  { max_price = 200,     ara_pct = 35, arb_pct = 7 },
  { max_price = 5000,    ara_pct = 25, arb_pct = 7 },
  { max_price = 1000000, ara_pct = 20, arb_pct = 7 },
]

[ticks]           # a price below `below` uses `size`
table = [
  { below = 200,     size = 1 },
  { below = 500,     size = 2 },
  { below = 2000,    size = 5 },
  { below = 5000,    size = 10 },
  { below = 1000000, size = 25 },
]
```

## 8. The `Remarks` column

Your example, `--MO1SD2F70D00A121------------`, is 30 characters of position-based codes. The exchange issued a new specification for this column, SE-00013/BEI/11-2026, in effect from 1 December 2026. I could not retrieve its contents, so this design does **not** assume what any position means.

Until it is confirmed:
- `check` lists the distinct characters found at each position.
- `run` prints **"Special-status filter not applied"** on every watchlist.
- You exclude known risky stocks with `exclude_symbols`.

To finish this, download SE-00013/BEI/11-2026 from the IDX website (Peraturan, then Surat Edaran) and share it.

## 9. Claude Code files

### `CLAUDE.md`

```markdown
# IDX Watchlist

Command-line tool that ranks IDX stocks for the next trading day.
Read docs/prd-overview.md, docs/tech-doc.md and docs/workflow.md before changing behaviour.

## Commands
- Setup: uv sync
- Tests: uv run pytest
- Lint: uv run ruff check .
- Format: uv run ruff format .
- Run: uv run python -m idx_watchlist run

## Hard rules
- Use uv for packages. Do not use pip directly or edit uv.lock by hand.
- Never edit files in data/raw.
- Never guess the meaning of a column or a Remarks code. Ask.
- No automatic orders, scraping or live alerts in v1.
- Fees, filters, ticks and price limits live in config.toml.
- Keep the PIPELINE TEST label when history is short.
```

### `.claude/settings.json`

```json
{
  "permissions": {
    "allow": [
      "Bash(uv run pytest *)",
      "Bash(uv run ruff *)",
      "PowerShell(uv run pytest *)",
      "PowerShell(uv run ruff *)"
    ],
    "deny": [
      "Edit(/data/raw/**)"
    ]
  }
}
```

The deny rule covers Claude's file tools. It does not stop every script from writing there, so keep a backup of your downloads.

### `.claude/rules/data-handling.md`

```markdown
---
paths:
  - "idx_watchlist/load.py"
  - "idx_watchlist/features.py"
---

- Keep the original IDX column names when reading.
- Inputs for day t never use data after day t.
- Guard every division against zero.
- A dropped row must be counted and reported with a reason.
```

### `.claude/rules/testing.md`

```markdown
---
paths:
  - "tests/**"
---

- Use made-up data in tests/fixtures, not real downloads.
- Check calculations against values worked out by hand.
```

### `.claude/skills/check-data/SKILL.md`

```markdown
---
name: check-data
description: Check new IDX Stock Summary files in data/raw before using them.
---

1. Run `uv run python -m idx_watchlist check`.
2. Report missing columns, unit mismatches and zero open prices.
3. Report any Remarks pattern not seen before.
4. Do not change the data files.
```

### `.claude/skills/daily-run/SKILL.md`

```markdown
---
name: daily-run
description: Produce tomorrow's watchlist after today's file is added.
disable-model-invocation: true
---

1. Run the check-data steps. Stop if a check fails.
2. Run `uv run python -m idx_watchlist score`.
3. Run `uv run python -m idx_watchlist run`.
4. Show the watchlist with all its warnings.
```

`disable-model-invocation: true` means only you can start it, with `/daily-run`.

## 10. Other project files

`pyproject.toml`

```toml
[project]
name = "idx-watchlist"
version = "0.1.0"
requires-python = ">=3.14"
dependencies = [
  "pandas==3.1.2",
  "numpy==2.5.5",
  "scikit-learn==1.10.0",
  "openpyxl==3.1.5",
]

[dependency-groups]
dev = [
  "pytest==9.2.0",
  "ruff==0.17.8",
]

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py314"
```

`.python-version`

```text
3.14.3
```

`.gitignore`

```text
.venv/
__pycache__/
data/raw/
output/
.claude/settings.local.json
```

## 11. Testing

| Area | Example case |
|---|---|
| Fees | Entry at 1,000 needs an exit of at least 1,005 to profit |
| Ticks | 199 uses Rp1, 200 uses Rp2 |
| Close position | High equals low gives 0.5 |
| Look-ahead | Changing day t+1 does not change day t inputs |
| Load | A missing column stops with its name |
| Short history | 7 files produce the PIPELINE TEST label |

## 12. Build order

1. `config`, `pricing` and their tests
2. `load` and the `check` command, then run it on your 7 files
3. `features` and `screen`
4. `volatility`
5. `model`
6. `report`, `scorecard` and the CLI

Step 2 comes early because your real files may change later steps.

## 13. Counter-argument: is this too much setup?

For a one-person tool of a few hundred lines, twelve modules plus rules and skills may cost more than it saves. A single script would reach a first watchlist sooner.

The split pays off when you change one thing without breaking another, such as new price limits in January. A sensible middle path is to start with `CLAUDE.md` and `settings.json`, then add a rule or skill only after the same mistake or request appears twice.
