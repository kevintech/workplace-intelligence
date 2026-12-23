# AGENTS.md — working rules for coding agents in this repo

This repo is `workplace-intelligence`: a local-first Python pipeline (SQLite + Scrapling) that
collects publicly available Guatemala workplace information and exports sanitized JSON for a static
Astro site. Read `PLAN.md` (architecture) and `docs/mvp-spec.md` (exact MVP spec) before editing.

## Hard rules

- **Work only inside this repository.** Never write to paths outside the repo (no `/tmp`, no
  `$HOME/.cache`, no scratch dirs). Everything goes under the repo tree.
- **Do not commit or push.** Leave changes uncommitted; the orchestrator reviews and commits.
- **No live network calls in tests.** Tests must pass with the network down. Adapter tests use the
  local fixtures under `tests/fixtures/`. Never scrape a live site during development.
- **Never scrape Computrabajo.** Its source policy is `prohibited`; the compliance gate must refuse it.
  Do not add stealth/browser bypasses or CAPTCHA solving. Browser fetchers are out of MVP.
- **Python 3.12 + uv only.** Use the existing `.venv` (`uv sync`) and run tools with `uv run`.
  Do not `pip install` system-wide, do not use `sudo`, do not touch systemd globally.
- **No secrets in code, logs, or tests.** Read config from env vars; never hardcode tokens.
- **Keep dependencies minimal.** MVP deps: `scrapling[fetchers]`, `pydantic`, `rapidfuzz`, `click`,
  `pyyaml`, `python-dateutil` (only if truly needed). Dev deps: `pytest`, `ruff`, `mypy`. Do not
  add transformers/torch, pandas, SQLAlchemy, FastAPI, httpx (use stdlib `urllib` for the Reddit API
  skeleton), or any LLM SDK.
- **Type hints everywhere**, `ruff` clean, `mypy src` clean.
- **Do not fabricate data or metrics.** No placeholder reviews, no hardcoded statistics.

## Conventions

- Package layout: `src/wpi/…` with modules named exactly as in `docs/mvp-spec.md`.
- SQLite: `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;` on every connection.
- All timestamps UTC ISO-8601 strings (`2026-12-23T18:00:00Z`).
- Spanish-first user-facing copy; code and identifiers in English.
- Logging: stdlib `logging` with a `--json` flag on the CLI to emit JSON lines.
- CLI entry point: `wpi = "wpi.cli:main"` (click group).
- Tests live in `tests/`, one file per module, named `test_<module>.py`.

## Verification commands

```bash
uv sync
uv run pytest -q
uv run ruff check src tests
uv run mypy src
```

For site work: `cd site && pnpm install && pnpm build` (Node 26, pnpm 12 available on this machine).
