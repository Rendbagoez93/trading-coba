---
name: daily-run
description: Produce tomorrow's watchlist after today's file is added.
disable-model-invocation: true
---

1. Run the check-data steps. Stop if a check fails.
2. Run `uv run python -m idx_watchlist score`.
3. Run `uv run python -m idx_watchlist run`.
4. Show the watchlist with all its warnings.
