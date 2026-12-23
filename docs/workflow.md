# Workflow: from dataset to result

Status: **APPROVED**, 22 December 2026. Companion to `prd-overview.md` (what) and `tech-doc.md` (how it is built). This file describes what happens, in order, on each run.

## 1. Overview

```mermaid
flowchart TD
    A["Download today's IDX Stock Summary (.xlsx)"] --> B["1. Load all files"]
    B --> C{"2. Data checks pass?"}
    C -- No --> X["Stop and report the rows"]
    C -- Yes --> D["3. Score earlier picks"]
    D --> E["4. Calculate ratios"]
    E --> F["5. Stage 1: screener"]
    F --> G["6. Stage 2: volatility"]
    G --> H["7. Stage 3: regression"]
    H --> I["8. Watchlist and warnings"]
    I --> J["You review, then decide in BEST"]
```

## 2. Daily routine

| When | Who | Action |
|---|---|---|
| Evening, once today's summary is available | You | Download it into `data/raw/` |
| Then | You | `uv run python -m idx_watchlist check` |
| If the check passes | You | `uv run python -m idx_watchlist score` |
| Then | You | `uv run python -m idx_watchlist run` |
| Before the market opens | You | Check overnight news and each pick's status in BEST |
| During the day | You | Decide and place orders by hand |

With Claude Code, `/daily-run` performs the check, score and run steps.

On the first day there are no earlier picks, so `score` has nothing to do.

## 3. Steps

### Step 1: Load
**In:** every `.xlsx` file in `data/raw/`. **Out:** one table with all dates.

- Read each file and keep the IDX column names.
- Take the file's date from the latest `Tanggal Perdagangan Terakhir`.
- Drop stocks that did not trade on that date.
- Stop if two files have the same date.

### Step 2: Check

| Check | If it fails |
|---|---|
| Required columns exist | Stop |
| No duplicate stock code in a date | Stop |
| `Selisih` = `Penutupan - Sebelumnya` | Warn, list rows |
| `Nilai / Volume` is between `Terendah` and `Tertinggi` | Warn, list rows. Many failures mean the units are not what we assumed |
| `Open Price` above 0 | Use `First Trade`. If both are 0, no target for that row |
| `Volume` above 0 | Drop the row |
| `Remarks` patterns | List them. Meaning not yet decoded |

Every dropped row is counted with a reason.

### Step 3: Score earlier picks
**In:** earlier watchlists and today's data. **Out:** new rows in `output/scorecard.csv`.

Result after fees, assuming you buy at the open and sell at the close:

`net = close × (1 - sell fee) / (open × (1 + buy fee)) - 1`

A pick that did not trade is recorded as "not traded", not as zero.

### Step 4: Calculate ratios
For each stock and date, using only data up to that date:

| Ratio | Formula |
|---|---|
| Return | `Penutupan / Sebelumnya - 1` |
| Range | `(Tertinggi - Terendah) / Sebelumnya` |
| Close position | `(Penutupan - Terendah) / (Tertinggi - Terendah)` |
| Volume surge | `Volume` / average of previous days (3 to 20) |
| Foreign flow | `(Foreign Buy - Foreign Sell) / Volume` |
| Target (training only) | next day's `(Penutupan - Open Price) / Open Price` |

### Step 5: Screener
Keep a stock only if all are true: value at least Rp10 billion, frequency at least 1,000, price at least Rp100, one lot plus fee fits Rp1,000,000, and it is not in `exclude_symbols`.

Each rejected stock keeps the reason.

### Step 6: Volatility
- Under 20 days: square root of the average squared return.
- 20 days or more: EWMA with 0.94.
- Keep stocks at 1.5% or higher.

Then give each remaining stock a **screener score**: the average of its percentile ranks for close position, volume surge, foreign flow and volatility.

### Step 7: Regression
1. Take past rows that passed steps 5 and 6 **and** have a target.
2. Fit one linear regression on the five ratios.
3. Apply it to today's passing stocks.
4. Subtract fees from each prediction.

If there are no usable training rows, skip this step and say so.

### Step 8: Result
**Out:** a console table and `output/watchlist_YYYY-MM-DD.csv`, up to 10 stocks.

The list is **ordered by screener score**. The regression result is shown beside it and takes over the ordering only after it beats the screener on at least 40 unseen days.

## 4. Worked example (made-up stock)

**Input for one day**

| Column | Value |
|---|---|
| `Sebelumnya` | 1,000 |
| `Tertinggi` / `Terendah` | 1,060 / 995 |
| `Penutupan` | 1,045 |
| `Volume` | 30,000,000 shares |
| `Nilai` | Rp31,050,000,000 |
| `Frekuensi` | 4,200 |
| `Foreign Buy` / `Foreign Sell` | 6,000,000 / 3,000,000 |
| Average volume of the previous 3 days | 15,000,000 |
| Returns of the previous 3 days | +1.0%, -2.0%, +1.5% |

**Analysis**

| Step | Calculation | Result |
|---|---|---|
| Unit check | 31.05 billion / 30 million = 1,035, inside 995 to 1,060 | Pass |
| Return | 1,045 / 1,000 - 1 | 4.5% |
| Range | (1,060 - 995) / 1,000 | 6.5% |
| Close position | (1,045 - 995) / 65 | 0.77 |
| Volume surge | 30 million / 15 million | 2.0 |
| Foreign flow | 3 million / 30 million | 0.10 |
| Screener | Value, frequency and price all meet the minimums | Pass |
| Affordability | 1 lot with fee = Rp104,690, so up to 9 lots | Pass |
| Volatility (4 days) | Root of the mean of the four squared returns | 2.62%, pass |

**Result line**

| Item | Value |
|---|---|
| Break-even, entry at 1,045 | 1,050 |
| Estimated upper limit (25%) | 1,305 |
| Estimated lower limit (7%) | 975 |
| Label | PIPELINE TEST, special-status filter not applied |

Limit prices are rounded inward to a valid tick. That rounding is an assumption to check against BEST.

If a regression predicted +0.6% for the next day, the figure after fees would be only about **+0.14%**.

**Scoring the next evening:** the stock opens at 1,050 and closes at 1,065. The price rose 1.43%, and the result after fees is about **+0.96%**.

## 5. When something goes wrong

| Situation | Behaviour |
|---|---|
| No stock passes the filters | Empty watchlist with counts per rejection reason. Filters are not loosened automatically |
| A day is missing | Warn: volume averages and next-day targets would span a gap. No target is built across it |
| Under 120 days of files | PIPELINE TEST label |
| Forecast date is after the price limits expire | Warn and leave limit prices blank |
| Latest file is old | Show its date at the top of the output |

To know that a day is missing, the tool compares each file's `Sebelumnya` with the earlier file's `Penutupan`. Many mismatches suggest a gap. A few can be normal after corporate actions.

## 6. Counter-argument

A clean pipeline can make weak results look trustworthy. Two examples:

- **Overnight gap:** the stock above closes at 1,045. Bad news arrives and it opens at 975. Every step ran correctly and the pick was still wrong.
- **Different way of trading:** the scorecard buys at the open and sells at the close, once. If you trade 2 or 3 times a day at other prices, your real result can differ a lot. Keep your own record of actual fills and compare.

## 7. Confirmed choices

1. The watchlist is ordered by screener score until the regression proves itself.
2. Warnings are listed and the run continues. Only missing columns, duplicate codes and duplicate file dates stop it.
