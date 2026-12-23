# User guide

How to run the tool, read what it prints, and keep it working. For setup, see the [README](../README.md).

- [Daily routine](#daily-routine)
- [Reading the watchlist](#reading-the-watchlist)
- [Reading the scorecard](#reading-the-scorecard)
- [Which stocks make the list](#which-stocks-make-the-list)
- [Settings](#settings)
- [Upkeep](#upkeep)
- [When something goes wrong](#when-something-goes-wrong)
- [What the tool does not do](#what-the-tool-does-not-do)

## Daily routine

| When | Action |
|---|---|
| Evening, once today's summary is out | Download it into `data\raw\` |
| Then | `uv run python -m idx_watchlist check` |
| If `check` succeeds | `uv run python -m idx_watchlist score` |
| Then | `uv run python -m idx_watchlist run` |
| Before the market opens | Check overnight news and each pick's status in BEST |

Read the warnings that `check` prints even when it succeeds.

Keep every daily file in `data\raw\`. The volume average, volatility, regression and scoring all read the history. The file name does not matter: the tool takes the date from inside the file.

If you skip `score` for a few days, nothing is lost. The next `score` records every saved pick that has a following day.

## Reading the watchlist

### The lines above the table

| Line | Meaning |
|---|---|
| `Data date` | The latest date in your files. If it is not the day you expect, today's file is missing |
| `Forecast date` | The next weekday. Holidays are not known |
| `Label` | `PIPELINE TEST` appears under 120 files |
| `Load warnings` | Problems in the data that did not stop the run |
| `Dropped at load` | Rows not used, over all files, by reason |
| `Rows ... left after each stage` | How many stocks survived each filter |
| `Rejected on ...` | Why the others were rejected |
| `Regression training` | Rows and market days the regression learned from |
| `Left out of training` | Past passing rows that could not be used |

Look at the number of **days** of training, not only rows. Stocks move together on the same day, so many rows from 3 days still describe only 3 market days.

### Columns

The console shows a short form. The CSV holds every column.

| Console | CSV | Meaning |
|---|---|---|
| `Rank` | `screener_rank` | Place by screener score. This orders the list |
| `Code` | `Kode Saham` | Stock code |
| `Score` | `screener_score` | 0 to 1. Average percentile rank of close position, volume surge, foreign flow and volatility |
| `Reg` | `regression_rank` | Place by predicted return, among all ranked stocks, so it can be above 10 |
| `Gross` | `predicted_gross` | Predicted open-to-close return for the next day |
| `Net` | `predicted_net` | The same after buy and sell fees |
| `Close` | `Penutupan` | Closing price on the data date |
| `Volat` | `volatility` | Typical size of a daily move. It says nothing about direction |
| `Surge` | `volume_surge` | Today's volume divided by the average of up to 20 earlier days |
| `Flow` | `foreign_flow` | Foreign buying minus foreign selling, divided by volume. `+0.10` is net buying of 10% of the volume |
| `B/E` | `break_even` | Lowest valid sell price that does not lose money, if bought at the close |
| `ARA` | `est_ara` | Estimated upper price limit on the forecast date |
| `ARB` | `est_arb` | Estimated lower price limit on the forecast date |
| | `data_date`, `forecast_date`, `label` | As in the lines above the table |
| Below the table | `warnings` | See the next section |

The CSV stores returns, volatility and flow as fractions: `0.045` means 4.5%. A `-` in the console, or a blank in the CSV, means there is no value.

`run` also writes `output\ranked_YYYY-MM-DD.csv`, with the same columns for **every** ranked stock, not only the first 10.

### Warnings on a pick

| Warning | Meaning |
|---|---|
| `no bid` | Nobody was bidding at the end of the day |
| `no offer` | Nobody was offering at the end of the day |
| `below fees` | The predicted move would lose money after fees |
| `price limits expired` | The forecast date is after `valid_until`, so `ARA` and `ARB` are blank |
| `no prediction, blank input: ...` | One of the regression inputs could not be calculated |

## Reading the scorecard

`score` adds one row to `output\scorecard.csv` for each saved pick, using the file for the **next** date. It assumes you buy at the open and sell at the close. Your own fills can differ a lot, so keep a separate record of them.

| Column | Meaning |
|---|---|
| `data_date` | Date of the watchlist that made the pick |
| `result_date` | Date the result is taken from |
| `Kode Saham` | Stock code |
| `label` | Label at the time of the pick |
| `screener_rank`, `regression_rank` | Ranks at the time of the pick |
| `predicted_net` | Predicted return after fees |
| `entry_open` | Open price on the result date (`First Trade` if `Open Price` is 0) |
| `Penutupan` | Close on the result date |
| `gross_return` | Close divided by open, minus 1 |
| `net_return` | The same after fees |
| `status` | `scored`, `not traded` or `no open price` |

A pick with `not traded` or `no open price` has blank returns. Do not count it as zero.

A pick is recorded once. Running `score` again adds nothing for it.

Some picks cannot be scored yet, and `score` says why:

| Message contains | What to do |
|---|---|
| `Waiting: no file after ...` | Nothing. Add the next day's file when it is out |
| `a day seems to be missing before ...` | Add the missing file and score again |
| `that date is not in the loaded files` | Put that day's file back in `data\raw\` |
| `dropped for negative volume` | Check that row in the file |

## Which stocks make the list

A stock must pass every filter on the data date. The values are untested starting points, set in `config.toml`.

| Filter | Value | Rejection reason |
|---|---|---|
| Traded that day | Volume above 0 | dropped at load |
| Value traded (`Nilai`) | At least Rp10 billion | `value below minimum` |
| Trades (`Frekuensi`) | At least 1,000 | `frequency below minimum` |
| Price | At least Rp100 | `price below minimum` |
| Affordable | One lot plus buy fee fits Rp1,000,000 | `one lot not affordable` |
| Not excluded | Not in `exclude_symbols` | `excluded symbol` |
| Volatility | At least 1.5% a day | `volatility below minimum` |
| History | At least 3 earlier days | `fewer than 3 previous days` |

Volatility is the root of the average squared daily return. From 20 days of returns on, recent days weigh more.

A stock with no usable return is rejected as `no usable return for volatility`.

The filters are never loosened automatically. If nothing passes, the watchlist is empty and the rejection counts show why.

The regression is one straight-line model over all stocks. It learns only from days before the data date, and needs at least 7 rows, or it is skipped.

## Settings

Edit `config.toml`. Run the tool from the project folder, so that it finds the file.

| Setting | Meaning |
|---|---|
| `[data] raw_dir`, `output_dir` | Folders for input and output |
| `[capital] amount_idr`, `lot_size` | Money available for one stock, and shares per lot |
| `[fees] buy_pct`, `sell_pct` | Fees in percent. `0.1815` means 0.1815% |
| `[filters] min_value_idr`, `min_frequency`, `min_price` | Screener minimums |
| `[filters] min_volatility_pct` | Volatility minimum, in percent |
| `[filters] exclude_symbols` | Codes to skip, for example `["AAAA", "BBBB"]` |
| `[volatility] ewma_lambda`, `min_days_for_ewma` | Weighting of recent days, and when it starts |
| `[model] volume_window`, `min_volume_days` | Days in the volume average: most and fewest |
| `[model] pipeline_test_below_days` | Fewer files than this gives the `PIPELINE TEST` label |
| `[output] top_n` | Stocks on the watchlist |
| `[price_limits] valid_until`, `tiers` | Price limit rules and when they expire |
| `[ticks] table` | Price steps: a price under `below` moves by `size` |

A missing or invalid setting stops the command and names the setting.

Running `run` again for the same data date **replaces** that date's files. If you changed a setting in between, the picks can change.

Note: one test expects `amount_idr` to be 1,000,000 and `valid_until` to be 31 December 2026. If you change either, that test fails. The tool itself still works.

## Upkeep

**Price limits.** The limits in `config.toml` are valid until 31 December 2026. The forecast date of the 31 December run is in 2027, so `ARA` and `ARB` are blank from then. Before the 30 December evening run:

1. Check the new limits and holidays on the IDX website, and compare with BEST.
2. Update `tiers` and `valid_until` in `config.toml`.

If 31 December is not a trading day, the 30 December run can show limits that have already changed.

**First file of 2027.** Run `check` first. A new month name or year in the file is new to the tool in practice.

**Backups.** `data\raw\` and `output\` are not stored in git. Keep a copy of both, especially `scorecard.csv`, which is your only record of results.

**Excel.** Look at the CSV files, but do not save them from Excel. It can change separators or date formats, and `score` then stops. Close a file in Excel before running the tool, or it cannot be written.

## When something goes wrong

Every command ends with a plain message and exit code 1 when it cannot continue.

| Message starts with or contains | Cause | Fix |
|---|---|---|
| `Config error:` | `config.toml` is missing, or a setting is wrong | Run from the project folder, then fix the named setting |
| `no .xlsx files in` | The data folder is empty or wrong | Add files to `data\raw\` |
| `cannot read` | A damaged or locked file | Close it, or download it again |
| `missing column(s)` | The file is not a full Stock Summary | Download it again |
| `listed more than once` | A stock code appears twice in one file | Download it again |
| `both have the date` | Two files hold the same day | Keep one |
| `unreadable date` | An unknown date format | Months must be `Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des` |
| `blank or non-numeric value` | A required cell is empty or holds text | Download it again |
| `File error:` | A file could not be written | Close it in Excel and run again |
| A CSV file name with `column` | A damaged or re-saved output file | Restore your backup copy |

These warnings do **not** stop a run, but read them:

| Warning | Meaning |
|---|---|
| `Selisih is ...` | A price change in the file does not match its own prices |
| `Nilai / Volume is ...` | The average price is outside the day's range. Many of these suggest wrong units |
| `Suspected missing day before ...` | Over 5% of stocks do not follow on from the earlier file. No training target or score uses that gap |
| `Note: ... Sebelumnya ... differs from Penutupan` | One stock does not follow on. This can be a split or other corporate action |
| `Remarks values that are not 30 characters long` | The file's format may have changed |

## What the tool does not do

- **No orders, downloads or live alerts.** You download the files and trade by hand.
- **No special-status filter.** The meaning of `Remarks` (SE-00013/BEI/11-2026) is not known. `check` lists the characters it sees, without reading anything into them.
- **No share split adjustment.** After a split, volume surge can be far too high for up to 20 trading days. Look for a `Note:` about the stock in the load warnings.
- **No holiday calendar.**
- **No exact price limits.** Some stocks have traded below the estimated `ARB`.
- **No proof of profit.** Before relying on picks, at least 40 unseen trading days should show that they make money after fees and beat the average of all stocks that passed the filters.
