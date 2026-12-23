# IDX Watchlist

Command-line tool that ranks IDX stocks for the next trading day.
Read docs/prd-overview.md, docs/tech-doc.md and docs/workflow.md before changing behaviour.

## Commands
- Setup: uv sync
- Tests: uv run pytest
- Lint: uv run ruff check .
- Format: uv run ruff format .
- Run: uv run python -m idx_watchlist run

## Status
Scaffold only: the modules in idx_watchlist/ and tests/ hold no logic yet.
Build order is in docs/tech-doc.md section 12.

## Hard rules
- Use uv for packages. Do not use pip directly or edit uv.lock by hand.
- Never edit files in data/raw.
- Never guess the meaning of a column or a Remarks code. Ask.
- No automatic orders, scraping or live alerts in v1.
- Fees, filters, ticks and price limits live in config.toml.
- Keep the PIPELINE TEST label when history is short.

## Agents
Delegate by role:

| Task | Agent | Model |
|---|---|---|
| Plan a change before writing it | `planner` | Opus |
| Write or edit code and tests | `coder` | Sonnet |
| Review a finished change | `reviewer` | Opus |
| Find, read and summarise files | `reader` | Haiku |

Order for a change: `planner`, then `coder`, then `reviewer`.

Claude Code loads agents from `.claude/agents/`. `.agents/` holds identical copies
for other tools. When you change one, change both.
