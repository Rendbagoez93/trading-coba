---
name: check-data
description: Check new IDX Stock Summary files in data/raw before using them.
---

1. Run `uv run python -m idx_watchlist check`.
2. Report missing columns, unit mismatches and zero open prices.
3. Report any Remarks pattern not seen before.
4. Do not change the data files.
