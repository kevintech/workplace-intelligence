# Troubleshooting

All commands assume you are in the repository root unless noted. Remember: tests and the Python
pipeline are offline; no live crawling is implemented. Never work around the compliance gate to
scrape Computrabajo.

## pnpm is missing or the site build fails to start

Symptom / detail: `uv run wpi build` returns `status: "error"` with a problem such as
`could not execute pnpm: ...`, or `pnpm --dir site build` cannot run.

Fixes:

- Install Node 26 and pnpm 12 (verified environment uses Node 26.8.1, pnpm 12.15.0) and ensure they
  are on `PATH`.
- Install site dependencies explicitly and retry:

  ```bash
  cd site && pnpm install
  cd ..
  uv run wpi build
  ```

- If `wpi build` reports `pnpm failed: ...`, run the site build directly to see the full error:

  ```bash
  cd site && pnpm build
  ```

- `deploy.py` uses `npx wrangler` and requires Node/npm and network access for a real deploy (not
  needed for local build/tests). `wrangler` is not installed globally by this repo.

## Wrong Python version / `uv sync` issues

The project requires **Python 3.12** (`requires-python = ">=3.12,<3.13"`). The system default on the
original machine was Python 3.14.9, so do not use system `python` directly.

Fixes:

```bash
python3 --version
uv venv --python 3.12 .venv
uv sync
uv run python --version   # should be 3.12.x
```

- Always invoke project commands with `uv run wpi ...` or after activating `.venv`.
- Do not `pip install` globally; do not add dependencies outside `pyproject.toml`/`uv.lock`.
- If `wpi` is not found, use `uv run wpi ...` from the repo root.

## Empty `site/src/content/generated/` or missing company pages

`site/src/content/generated/` is gitignored and is cleared/recreated by `wpi export`. The Astro data
loader tolerates an absent/empty directory and renders empty states ("Aún no hay perfiles
publicados"), so a build with no exported data is expected but will show no companies.

Fixes:

- Run the pipeline from a clean state:

  ```bash
  uv run wpi db migrate
  uv run wpi companies seed
  uv run wpi import          # ensure data/imports has valid curated files
  uv run wpi run
  uv run wpi export
  uv run wpi build
  ```

- Check where exports are going: default `site/src/content/generated/`; `config/config.toml` or
  `--root`/`WPI_ROOT` can change it. `exports_dir` must match what the site loader reads.
- A company appears only if its `companies.status='approved'` and it has at least one published
  record. Check `uv run wpi companies list` and `uv run wpi records list` / `wpi health`.
- If records are quarantined or unresolved (`company_id` null), they are intentionally not
  exported. Use `uv run wpi records list --status quarantined` and `wpi review --list`.
- If `wpi export` succeeded but `wpi build` reports `missing page for companies/<slug>.json: ...`,
  the Astro build likely used stale/mismatched generated data; re-run `uv run wpi export` and
  `uv run wpi build` together.

## Pagefind errors

`site/scripts/postbuild.mjs` requires `site/node_modules/.bin/pagefind` and runs Pagefind over
`site/dist`; it exits non-zero if the CLI is missing or Pagefind fails. `validate_dist` also reports
`missing pagefind/pagefind.js` if the index was not produced.

Fixes:

```bash
cd site
pnpm install
pnpm build
```

- Ensure `pnpm install` completed (the repo uses Pagefind 1.6.0).
- If Astro build failed before postbuild, fix the Astro error first; postbuild will not run.
- Do not delete `site/dist/pagefind/`; re-run the full `pnpm build` (or `wpi build`).

## Database locked / concurrent runs

SQLite uses WAL mode and foreign keys. Lock errors usually mean two writers are active at once,
for example a running `wpi run`, a backup, or the systemd timer.

Fixes:

- Run one pipeline command at a time; wait for any active `wpi run` to finish and retry.
- Check for overlapping processes (`ps aux | grep wpi`) and, if the dormant timer was manually
  installed, check `systemctl --user status wpi-pipeline.timer` / stop it temporarily.
- The provided systemd service uses `flock -n /tmp/wpi-pipeline.lock` to prevent overlap; the
  systemd unit has not been installed in this repository's current state.
- Do not delete `data/wpi.sqlite3-wal` or `-shm` files while a process is running, and do not delete
  the database to clear a lock. Back up with `uv run wpi db backup` when needed.
- Increase spacing between retries; avoid running `wpi` from two terminals against the same DB.

## Compliance refusal (exit code 2)

Symptom: `wpi import` or `wpi run` prints `Fuente rechazada por política: ...` to stderr and exits
with code **2**. This is the policy gate working as designed.

Common causes and checks:

- **Curated source was revoked/disabled:** `wpi sources revoke curated ...` sets status `pending`
  and enabled `0`, blocking imports. Check `uv run wpi sources health`. If the import is legitimate
  and you are the reviewer, restore with `uv run wpi sources approve curated --reviewer "<name>"
  --note "<reason>"`.
- **Computrabajo:** its policy is `prohibited` and enabled `0`; the gate must refuse it. **Do not
  approve or scrape it** without written permission from DGNET/Computrabajo.
- **Reddit:** `reddit_guatemala` is `pending` and disabled; it will be refused until properly
  reviewed/approved (and there is no live ingestion stage yet).
- **Policy expired or source blocked:** inspect `expires_at` / `blocked_until` / status in
  `uv run wpi sources health` (or `--json`). A source blocked via `mark_blocked` stays refused until
  re-approved/reviewed.
- **Wrong database/root:** you may be checking a different DB than expected due to `WPI_DB_PATH`,
  `WPI_ROOT`, or `--root`/`--config`. Check `uv run wpi db status` and `wpi sources health`.

Exit codes overall: `0` ok, `1` user/runtime error (including failed/invalid build, disabled real
deploy), `2` refused by policy.

## `wpi publish --no-dry-run` fails or is disabled

- `status: "disabled"`, exit code 1: set `WPI_DEPLOY_ENABLED=1` in the environment for that command
  (it is intentionally off by default), and make sure Cloudflare credentials are set. Deployment has
  not been executed yet; see `DEPLOYMENT.md`.
- `status: "failed"`, exit code 1: validation problems in `site/dist` or wrangler failed. Run
  `uv run wpi publish` (dry run) to see validation problems, or `uv run wpi build` to rebuild. For
  wrangler errors check `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID`, project name/account access,
  and `npx wrangler` availability.

## Imported zero rows or rows rejected

- Check `data/imports/*.csv` / `*.json` exists and CSV has a `body` header column.
- Every row requires non-empty `consent_basis` **and** `provenance`; otherwise the error
  `missing consent_basis/provenance` is reported and the row rejected.
- Run with `uv run wpi --json import` to see `seen/imported/rejected/errors`.
- Re-importing identical `source_record_id`s is idempotent and will not increment `imported`.
- A record can be imported but later remain unexported because resolution failed, it was
  quarantined, deduped, or validation marked it ineligible; inspect `wpi records list` and
  `wpi health`.

## Tests or type/lint checks fail

- Run the documented verification commands:

  ```bash
  uv sync
  uv run pytest -q
  uv run ruff check src tests
  uv run mypy src
  ```

- Tests are offline and must pass with the network down; no live site or Reddit credentials are
  needed. If a test tries to reach the network, you are likely running a modified or external test
  file, not this repository's fixtures.
- Use Python 3.12 via `uv`; stale system caches or a wrong interpreter are the usual cause.
