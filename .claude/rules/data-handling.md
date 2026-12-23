---
paths:
  - "idx_watchlist/load.py"
  - "idx_watchlist/features.py"
---

- Keep the original IDX column names when reading.
- Inputs for day t never use data after day t.
- Guard every division against zero.
- A dropped row must be counted and reported with a reason.
