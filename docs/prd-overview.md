# PRD Overview: IDX Watchlist Tool (v1)

Status: **APPROVED**, 22 December 2026

## 1. Purpose

Each evening, read IDX daily Stock Summary files and produce a short list of stocks worth watching the next trading day. Orders are placed manually in BEST (BCA Sekuritas).

The tool is a decision aid. It does not promise profit.

## 2. Goals and non-goals

**Goals**
- Remove unsuitable stocks (illiquid, unaffordable, and special status once `Remarks` is decoded).
- Show which stocks move enough to cover fees.
- Rank the remaining stocks and explain each pick.
- Record every pick and its next-day result.

**Non-goals for v1:** automatic orders, intraday alerts, automatic downloading from IDX, a web or mobile interface, a database.

**Anti-goals (the tool has failed if it does these)**
- Shows model output as reliable when the history is too short.
- Silently assumes a column's unit or meaning.
- Encourages trades whose expected move is below the fees.

## 3. Constraints

| Item | Value | Note |
|---|---|---|
| Capital | Rp1,000,000, one stock at a time | |
| Lot size | 100 shares | |
| Fees | Buy 0.1815%, sell 0.2815% | From a BCA Sekuritas simulation. Confirm your account's rates |
| Round trip | About 0.46% | |
| ARA | Rp11-200: 35%. Above 200 to 5,000: 25%. Above 5,000: 20% | Keep editable |
| ARB | 7% above Rp10, except Rp11-14 which moves by Rp1 | Valid until 31 Dec 2026. Keep editable |
| Rp1-10 | Limit is Rp1 either way | |

## 4. Input data

One file per trading day (`.xlsx`) with the IDX Stock Summary columns.

**First run: 7 trading days**, 14, 15, 16, 17, 18, 21 and 22 December 2026 (assuming none was a market holiday).

**Checks on load**
- All required columns exist.
- No duplicate stock code within a date.
- `Selisih` equals `Penutupan - Sebelumnya`.
- `Nilai / Volume` falls between `Terendah` and `Tertinggi` (tests the units).
- If `Open Price` is 0, use `First Trade`. If both are 0, the row gets no target.

A failed check stops the run or prints a clear warning naming the rows.

## 5. The three stages

### Stage 1: Screener

| Filter | Starting value (placeholder, not tested) |
|---|---|
| Traded on the latest date | Required |
| `Nilai` | At least Rp10 billion |
| `Frekuensi` | At least 1,000 |
| Price | At least Rp100, and one lot plus buy fee fits the capital |
| `Remarks` | Exclude special statuses once the codes are confirmed (see section 11) |

### Stage 2: Volatility

Daily return: `r = Penutupan / Sebelumnya - 1`

- Under 20 days of data: average of `r²` over all available days, then take the square root.
- 20 days or more: EWMA, `v = 0.94 × v_previous + 0.06 × r²`.

The simple average is used for short history because EWMA would still give its starting value about 69% of the weight after 7 observations.

Starting threshold: daily volatility of at least 1.5% (placeholder). Volatility shows the size of moves, not their direction.

### Stage 3: Pooled linear regression

One model across all stocks that pass stages 1 and 2 on each day.

| Input | Formula |
|---|---|
| Today's return | `Penutupan / Sebelumnya - 1` |
| Range | `(Tertinggi - Terendah) / Sebelumnya` |
| Close position | `(Penutupan - Terendah) / (Tertinggi - Terendah)`, 0.5 if high equals low |
| Volume surge | `Volume` / average `Volume` of previous days (up to 20, at least 3) |
| Foreign flow | `(Foreign Buy - Foreign Sell) / Volume` |

**Target:** next day's `(Penutupan - Open Price) / Open Price`.

The data is split by date, never randomly.

## 6. What 7 days can and cannot do

| Days (December) | Use |
|---|---|
| 14, 15, 16 | Volume history only |
| 17, 18, 21 | Training (targets from 18, 21, 22) |
| 22 | Scored to forecast 23 |
| None | Left for testing |

The regression learns from only **3 market days**. Many stock rows do not fix this, because stocks move together on the same day. If the market fell on two of those days, the model may simply learn "expect a fall".

So in a 7-day run:
- The output is labelled **PIPELINE TEST**.
- The ranking to look at is the screener ranking.
- Regression output is shown only to prove it runs.

| History | Mode |
|---|---|
| Under 120 days | Pipeline test or experiment |
| 120 to 249 days | First evaluation |
| 250 days or more | Preferred |

## 7. Output

A console table and `watchlist_YYYY-MM-DD.csv` with up to 10 stocks:

- Screener rank: equal-weight percentile rank of close position, volume surge, foreign flow and volatility
- Regression rank and predicted return, before and after fees
- Close, volatility, volume surge, foreign flow
- Break-even price assuming entry at the close
- Estimated ARA and ARB prices for the next day
- Warnings (no bid or offer, predicted move below fees, short history)

The list is ordered by screener score until the regression beats it on at least 40 unseen days (see `workflow.md`).

`scorecard.csv` records each pick, its next open and close, and the result after fees.

## 8. Success criteria

**v1 with 7 days:** all files load, checks pass or explain why not, both rankings are produced, and a few hand-checked calculations match.

**Before relying on picks:** over at least 40 unseen trading days, the picks make money after fees **and** beat the average of all stocks that passed the filters. The regression is kept only if it also beats the screener ranking.

## 9. Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| One-day screener | Quick, no evidence it works | Part of stage 1 |
| Screener with scorecard | Measurable, needs daily files | Chosen |
| Linear regression | Compares many stocks, assumes straight-line effects | Chosen for stage 3 |
| ARIMA per stock | Needs long history per stock | Possible later baseline |
| GARCH | Needs much more data | Not in v1 |

## 10. Left to the builder

Function design, error message wording and table formatting.

## 11. Decisions and open items

| Question | Answer |
|---|---|
| File format | `.xlsx` |
| `Remarks` example | `--MO1SD2F70D00A121------------` |
| Platform | Windows, Python 3.14.3 |
| Fees | Actual rates to be confirmed. Use the defaults in section 3 |
| Good pick | Rises from the next day's open to its close by more than fees. Confirmed |

**Still open:** the meaning of each `Remarks` position (SE-00013/BEI/11-2026). Until it is known, the special-status filter is not applied, every watchlist says so, and you can exclude stock codes by hand.

Technical details are in `tech-doc.md`.
