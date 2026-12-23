# IDX Watchlist

A command-line tool that reads IDX daily Stock Summary files and lists up to 10 stocks worth watching on the next trading day.

It is a decision aid. It does not place orders, and it does not promise profit.

> **Current state: PIPELINE TEST.** With under 120 days of files, the output only shows that the calculations run. It is not evidence that the picks work.

## How it works

Each run reads every file in `data/raw/` and puts each stock through three stages:

1. **Screener** drops stocks that are too thin, too cheap or too expensive for the capital.
2. **Volatility** drops stocks that move too little to cover the fees.
3. **Regression** predicts the next day's open-to-close return of what is left.

The list is ordered by the **screener score**, not by the regression. The regression result is shown beside it.

## Requirements

- Windows with PowerShell
- [uv](https://docs.astral.sh/uv/), which installs Python 3.14 and the packages
- IDX Stock Summary files (`.xlsx`), one per trading day, which you download yourself

## Setup

From the project folder:

```powershell
uv sync
New-Item -ItemType Directory -Force data\raw
```

Copy your Stock Summary files into `data\raw\`. A stock can be ranked once it has 3 earlier trading days, so you need at least 4 files.

## Daily use

Run these from the project folder, in this order:

```powershell
uv run python -m idx_watchlist check   # report problems in the data
uv run python -m idx_watchlist score   # record how earlier picks did
uv run python -m idx_watchlist run     # write the next watchlist
```

In Claude Code, `/daily-run` does the same three steps.

## Output

`run` prints a table and writes it to `output\watchlist_YYYY-MM-DD.csv`, named after the **data date**, not the day you trade. A made-up example row:

```text
Rank  Code  Score  Reg   Gross     Net  Close  Volat  Surge   Flow    B/E    ARA  ARB
   1  AAAA  0.875    1  +0.60%  +0.14%  1,045  2.62%   2.00  +0.10  1,050  1,305  975
```

`Net` is the predicted return after buy and sell fees. `B/E` is the lowest sell price that does not lose money if you buy at `Close`. `ARA` and `ARB` are estimated price limits.

## Before you act on a pick

- The special-status filter is **not applied**, because the meaning of the `Remarks` column is not known. Check each stock in BEST, and list the ones to skip in `exclude_symbols` in `config.toml`.
- The fees in `config.toml` are defaults, not confirmed for your account.
- Price limits are estimates, and the ones in `config.toml` expire on **31 December 2026**.
- Market holidays are not checked. The forecast date is the next weekday.
- Volume surge is not adjusted for share splits.

## Documentation

| Document | For |
|---|---|
| [User guide](docs/user-guide.md) | Reading the output, settings, errors, upkeep |
| [Developer guide](docs/developer-guide.md) | Code layout, tests, making changes |
| [Product overview](docs/prd-overview.md) | What the tool does and why |
| [Technical document](docs/tech-doc.md) | The approved design |
| [Workflow](docs/workflow.md) | What happens on each run, with a worked example |
| [Build plan](docs/planning.md) | Build phases, open questions, verification results |
