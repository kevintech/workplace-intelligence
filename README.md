# Workplace Intelligence GT

A local-first Python pipeline that ingests **consented, curated workplace information** about
companies operating in Guatemala, runs deterministic normalization and Spanish-language analysis,
and exports sanitized JSON for a static, Spanish-first Astro site.

The repository is a working offline MVP vertical slice: SQLite storage, compliance gate, curated
CSV/JSON import, Spanish date parsing, topic/sentiment/record-type classification, entity
resolution, dedupe, PII scrubbing, quarantine/moderation, thresholded metrics, sanitized export,
the Astro site source, CLI commands, and offline tests all exist.

## Current status (important)

- **Nothing has been deployed yet.** No Cloudflare Pages project or live site has been created or
  published from this repository. `wpi publish` defaults to a dry run and refuses a real deploy
  unless `WPI_DEPLOY_ENABLED=1`.
- **No live network collection has been run.** There is no crawler stage in the pipeline, no live
  scraping has been performed, and no Reddit API requests have been made. Tests are fully offline
  and use local fixtures.
- **Computrabajo is prohibited pending written permission.** Its source policy is seeded as
  `prohibited` and disabled. Do not scrape, enable, or approve it without written permission from
  DGNET/Computrabajo. The compliance gate refuses it (CLI exit code 2).
- The only source enabled by default is `curated`, for locally supplied CSV/JSON rows that carry a
  non-empty `consent_basis` and `provenance` per row.
- `wpi seed-demo` writes **synthetic** demonstration rows. Do not mistake them for real reviews.

## Requirements

- **Python 3.12** (`>=3.12,<3.13`, pinned in `pyproject.toml`). The project is managed with
  [`uv`](https://docs.astral.sh/uv/). Do not install dependencies globally with `pip`.
- **Node 26 + pnpm 12** are needed for the Astro site build (`wpi build`, site development). The
  Python pipeline and test suite do not need Node or network access.
- SQLite is handled through Python's stdlib `sqlite3` (no server required).

## Install

```bash
uv sync
```

This creates/uses `.venv` with the runtime and dev dependencies and registers the `wpi` entry
point (`wpi = "wpi.cli:main"`). If you need to create the virtualenv explicitly first:

```bash
uv venv --python 3.12 .venv
uv sync
```

For the static site only:

```bash
cd site && pnpm install
```

Optional local configuration: copy `config/example.toml` to `config/config.toml` to override paths,
thresholds, or LLM settings. Copy `.env.example` to `.env` or `wpi.env` only if you need environment
overrides; never commit real secrets (`.env` and `wpi.env` are gitignored).

Environment variables used by the code:

- `WPI_ROOT` — repository root (default: current working directory)
- `WPI_DB_PATH` — SQLite path override (default: `data/wpi.sqlite3`)
- `WPI_REDDIT_CLIENT_ID` / `WPI_REDDIT_CLIENT_SECRET` — Reddit OAuth app credentials (optional;
  unused by the current pipeline)
- `WPI_DEPLOY_ENABLED` — `1` is required in addition to `wpi publish --no-dry-run` for a real deploy
- `CLOUDFLARE_API_TOKEN` / `CLOUDFLARE_ACCOUNT_ID` — required by wrangler for an actual deploy
  (see `DEPLOYMENT.md`; deployment has not been executed)

## Quickstart

All commands below are run from the repository root. You can also activate `.venv` and call `wpi`
directly; `uv run wpi ...` works without activation. Add global options before the subcommand, for
example `uv run wpi --json health` or `uv run wpi --root /path/to/repo ...`.

```bash
# 1. Create the SQLite schema and seed the three source policy rows
uv run wpi db migrate

# 2. Seed the company registry (36 Guatemala employers + aliases from config/companies.seed.toml)
uv run wpi companies seed

# 3. Write SYNTHETIC demo rows to data/imports/demo.csv (see warning below)
uv run wpi seed-demo

# 4. Import curated CSV/JSON from data/imports (or --inbox PATH)
uv run wpi import

# 5. Run the processing pipeline (default stages: import,normalize,resolve,classify,dedupe,validate,metrics,export)
uv run wpi run

# 6. Export sanitized public JSON to site/src/content/generated (also promotes approved records)
uv run wpi export

# 7. Build the Astro site + Pagefind index and validate site/dist
uv run wpi build

# 8. Inspect source policies, last pipeline runs, record counts, moderation queue, DB size
uv run wpi health
```

Useful companion commands:

```bash
uv run wpi db status
uv run wpi db backup
uv run wpi sources list
uv run wpi sources health
uv run wpi companies list
uv run wpi records list --company banco-industrial --limit 20
uv run wpi review --list
uv run wpi review --approve <QUEUE_OR_RECORD_ID> --note "reviewed"
uv run wpi review --reject <QUEUE_OR_RECORD_ID> --note "reason"
uv run wpi publish                 # dry-run only: validates dist and records a deployment row
```

Exit codes: `0` success, `1` user/runtime error, `2` refused by the compliance policy gate (for
example `wpi import` or `wpi run` when the source is not allowed).

### Synthetic demo data warning

`wpi seed-demo` writes `data/imports/demo.csv` with **synthetic rows** (by default 102:
12 approved companies × 8 rows + 6 special rows; adjust with `--companies N` and
`--per-company M`), overwriting any existing file at that path. Every demo body is prefixed with
**`[SINTÉTICO]`**, and the row metadata explicitly says the data is synthetic (`consent_basis`:
"DATOS SINTÉTICOS DE DEMOSTRACIÓN: no corresponden a personas reales"; `provenance`: "seed-demo
local sintético"). The six appended rows demonstrate PII handling (email + phone, `@usuario` +
name — scrubbed in storage and withheld from publication), quarantine of sensitive allegations,
and exact-body dedupe.

These rows are for local pipeline testing only. They are **not real reviews, not real people, and
not real companies' data**. Because `wpi run` includes the `import` stage, demo rows written to
`data/imports/demo.csv` will be imported by the next run. Do not publish a site generated from demo
data as real content; remove `data/imports/demo.csv` and use a clean database for real data.

## Local POC (no cloud, no credentials)

> **Advertencia de datos sintéticos:** todo lo generado por este flujo es ficticio (`[SINTÉTICO]`,
> `DATOS SINTÉTICOS DE DEMOSTRACIÓN...`). No son reseñas reales, ni personas reales, ni datos
> reales de empresas. Sirve solo para probar el pipeline localmente; no publiques un sitio
> generado con estos datos como contenido real.

Prueba completa offline, sin Cloudflare, sin credenciales de Reddit y sin datos de Computrabajo:

```bash
./scripts/poc_local.sh
```

El script borra `data/` y `site/src/content/generated/` dentro del repositorio y luego ejecuta
`wpi db migrate`, `wpi companies seed`, `wpi seed-demo`, `wpi import`, `wpi run`, `wpi health` y
`wpi build`. `seed-demo` escribe las filas sintéticas en `data/imports/demo.csv`.

Pasos manuales equivalentes:

```bash
rm -rf data site/src/content/generated
uv run wpi db migrate
uv run wpi companies seed
uv run wpi seed-demo
uv run wpi import
uv run wpi run
uv run wpi health
uv run wpi build
pnpm --dir site preview --host 0.0.0.0 --port 8085
```

Previsualización en la red local: <http://kevintech-omarchy.local:8085> (o
`http://<ip-de-la-máquina>:8085`). Este flujo demuestra que todo el pipeline —importación,
normalización, resolución de empresas, clasificación de temas y sentimiento, dedupe, validación
con scrubbing de PII y cuarentena, métricas, exportación y build del sitio— funciona sin conexión
a la nube ni credenciales.

### Curated CSV / JSON format

Curated files are read from `data/imports/*.csv` and `data/imports/*.json` (or `--inbox PATH`).
CSV requires a header row with `body` plus the optional columns below. JSON must be a root array
of objects using the same keys.

Required:

- `body` — review/discussion text (non-empty)
- `consent_basis` — why the data may be collected/used (must be non-empty on every row)
- `provenance` — where the row came from (must be non-empty on every row)

Rows missing `consent_basis` **or** `provenance` are rejected with the error
`missing consent_basis/provenance`; they are not imported.

Optional columns: `source_record_id`, `url`, `title`, `pros`, `cons`, `rating`, `rating_scale`
(e.g. `1-5`), `published_at` (ISO or Spanish date), `department`, `job_title`, `employment_status`
(`current`/`former`/…), `recommends` (`true`/`false`/`si`/`no`/`1`/`0`), `company_hint`,
`record_type_hint`.

Notes:

- If `source_record_id` is omitted, it defaults to the first 16 hex characters of
  `sha256(body)`.
- Re-importing the same `(source_id, source_record_id)` is idempotent and ignores the duplicate.
- `wpi import` is gated by the compliance policy: if the `curated` source were revoked/disabled,
  the command exits with code `2`.
- Imported records start as `extracted` with `publication_eligible=0`; they only become public
  after the pipeline stages and sanitized export.

## Site development

`wpi build` runs `pnpm --dir site build` (installing dependencies first if `site/node_modules` is
absent), runs Astro and the post-build script (copying JSON and building the Pagefind index), then
validates `site/dist`. For local authoring:

```bash
cd site
pnpm dev       # local development server
pnpm build     # Astro build + post-build (copies JSON + Pagefind)
pnpm preview
```

The site UI is in Spanish (`lang="es-GT"`), expects generated JSON under
`site/src/content/generated/` (gitignored; absent/empty is handled with honest empty states), and
has pages for the home, companies, company profiles, industries, methodology, sources, privacy,
limitations, corrections, about, and 404.

## Documentation

- `ARCHITECTURE.md` — module map, pipeline stages, data flow, privacy split
- `SOURCES.md` — source compliance matrix and gate model
- `DATA_POLICY.md` — thresholds, excerpts, labels, quarantine, corrections, legal notes
- `ROADMAP.md` — P0/P1/P2 and implemented vs pending
- `DEPLOYMENT.md` — Cloudflare Pages Direct Upload plan (not executed)
- `TROUBLESHOOTING.md` — common failures and fixes
- `IMPLEMENTATION_CHECKLIST.md` — what is implemented/tested versus pending
- `PLAN.md` and `docs/mvp-spec.md` — design and exact MVP specification

## Verification

```bash
uv sync
uv run pytest -q            # 110 offline tests as of 2026-12-23
uv run ruff check src tests
uv run mypy src
```

For the site: `cd site && pnpm install && pnpm build`.
