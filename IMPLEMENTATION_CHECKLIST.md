# Implementation Checklist

Only items actually implemented and, where applicable, tested are checked. Untested, pending, or
planned items are listed separately and honestly.

Verified on 2026-12-23:

- `uv run pytest -q`: **110 passed** (offline suite)
- `uv run ruff check src tests`: clean
- `uv run mypy src`: clean

## Repository and configuration

- [x] `pyproject.toml` with project metadata, Python `>=3.12,<3.13`, runtime deps
      (`scrapling[fetchers]`, `pydantic`, `rapidfuzz`, `click`, `pyyaml`), dev deps (`pytest`, `ruff`,
      `mypy`, `types-PyYAML`), `wpi = "wpi.cli:main"` entry point, ruff/mypy/pytest config
- [x] `uv.lock` and `.venv`-based workflow (`uv sync`)
- [x] `.gitignore` covering data, backups, venv, dist, generated site content, caches, env files,
      release snapshots, SQLite/log files
- [x] `.env.example` with variable names only (no real secrets)
- [x] `config/example.toml` documenting defaults (paths, thresholds, LLM, user agent, versions)
- [x] `config/topics.es-gt.yaml` with 21 Spanish-Guatemala topics; `acoso_laboral` sensitive flag
- [x] `config/companies.seed.toml` with 36 Guatemalan employers, aliases, industries, approved status

## Database and compliance

- [x] `migrations/0001_init.sql` creates all MVP tables and indexes
- [x] Seeded source/policy rows: `curated` (approved, enabled), `reddit_guatemala` (pending,
      disabled), `computrabajo_gt` (prohibited, disabled)
- [x] `db.py`: SQLite connection with `WAL`, `foreign_keys=ON`, `Row` factory; migration runner
      tracked via `schema_migrations`/`PRAGMA user_version`; online backup; backup pruning helper
      (tested)
- [x] `compliance.py`: `decide`, `assert_allowed`/`SourceNotAllowed`, `set_policy_status`,
      `record_robots` parsing, `mark_blocked`, expiry/blocked checks
- [x] Policy refusal reaches CLI as exit code 2 (`import`/`run`)
- [x] `sources list/approve/revoke/health` CLI commands tested

## Ingestion and processing

- [x] Curated CSV/JSON adapter with required `body` header, optional fields, Pydantic validation,
      deterministic default `source_record_id`, idempotent re-import
- [x] Consent gate rejects rows missing `consent_basis` or `provenance`
- [x] Spanish text normalization and date parsing (ISO, Spanish months/dates, relative Spanish
      dates; 33 date tests)
- [x] Topic classifier (accent/case-insensitive, word boundaries, multi-word priority, confidence,
      sensitive flag)
- [x] Sentiment lexicon (positive/negative terms, negation, intensifiers, bounds)
- [x] Record-type classifier rules (employee/former/customer complaint/job ad/news/unclear, hints,
      social source)
- [x] PII scrubber + findings (email, phones, handles, URLs, ID in context, name introductions)
- [x] Company name normalization + resolution (exact alias/name, fuzzy threshold, ambiguity, GT
      evidence requirement)
- [x] Discovery scaffolding: query templates + company candidate extraction functions
      (`discover/`); **not wired to live search**
- [x] SimHash/fuzzy near-duplicate detection + marking duplicates rejected
- [x] Validation with PII scrub, sensitive-pattern quarantine, eligibility rules, approval,
      `validated` fallback, moderation queue insertion
- [x] Metrics with threshold enforcement (`min_n_topic=3`, `min_n_rating=5`; rating normalization,
      source counts, topic frequencies/sentiment)
- [x] Export: clears target dir, validates `PublicCompanyPayload`, writes company JSON/index/
      industries/sources/manifest, published-only excerpts deduped and capped at 25 words / 5 per
      company, never reads `raw_documents`; tested for no PII/body leaks and stale-file clearing
- [x] Pipeline stages + `processing_runs` tracking; unknown stage rejection; smoke test from empty DB
      to export
- [x] `seed-demo` writes synthetic CSV with `[SINTÉTICO]` bodies and synthetic consent/provenance
      (tested)

## CLI and pipeline commands

- [x] Global options `--root`, `--config`, `--json`
- [x] `db migrate`, `db backup`, `db status`
- [x] `companies seed`, `companies list`, `companies approve`
- [x] `import` (`--inbox`), `run` (`--stages`), `records list`, `review` (`--list`, `--approve`,
      `--reject`, `--note`), `export`, `health`
- [x] `build` (runs site build + `validate_dist`, exits 1 if not ok)
- [x] `publish` dry-run default + real deploy gated by `--no-dry-run` and `WPI_DEPLOY_ENABLED=1`;
      deployment logging to `deployments` table
- [x] CLI test coverage via `CliRunner` including policy refusal exit 2, review flow, health,
      seed-demo, and build/publish gates with fake dist

## Site (`site/`)

- [x] Astro 7.5.3 + Tailwind 4 + `@astrojs/sitemap` + Pagefind 1.6 project configuration
- [x] Filesystem data loader (`src/lib/data.ts`) tolerating absent/empty generated data
- [x] Spanish pages: `/`, `/empresas`, `/empresas/[slug]`, `/industrias`, `/industrias/[sector]`,
      `/metodologia`, `/fuentes`, `/privacidad`, `/limitaciones`, `/correcciones`, `/acerca`, `404`
- [x] Components for search box, company cards, stats, topic table, excerpts, empty state; dark mode
      and responsive layout; JSON-LD on company profile
- [x] `site/scripts/postbuild.mjs` copies generated JSON to `dist/companies/` and `dist/data/` and
      runs Pagefind; `public/_headers` with CSP/security headers; `public/robots.txt`; no `CNAME`
- [x] `wpi build` orchestration and `validate_dist()` validation logic (tested with fake dist);
      site build script wired to `pnpm --dir site build`
- [ ] **Note:** the full Astro/Pagefind build is not exercised by the offline pytest suite; it is
      run manually via `wpi build` / `pnpm build` when Node and pnpm are available.

## Documentation

- [x] Root documentation set written: `README.md`, `ARCHITECTURE.md`, `SOURCES.md`,
      `DATA_POLICY.md`, `ROADMAP.md`, `DEPLOYMENT.md`, `TROUBLESHOOTING.md`,
      `IMPLEMENTATION_CHECKLIST.md`
- [x] Existing design docs: `PLAN.md`, `docs/mvp-spec.md`

## Untested / pending / not done (explicit)

- [ ] **Live network collection:** no crawler/fetcher stage exists; no scraping, robots fetching, or
      live crawling has been performed. `discovered_urls`/`crawl_jobs`/`raw_documents` tables exist
      but are not populated by any implemented pipeline stage.
- [ ] **Reddit API calls:** `RedditClient` OAuth methods and `search()` are not exercised against
      the network and are not wired into the pipeline. Only offline `parse_listing()` fixture tests
      and missing-credential/construction tests exist. `reddit_guatemala` remains `pending`,
      disabled; requires app registration, terms acceptance, approval, and live ingestion work.
- [ ] **Computrabajo adapter:** no adapter module exists. Source is `prohibited`, disabled, and must
      not be scraped/enabled without written permission from DGNET/Computrabajo.
- [ ] **Deployment:** no Cloudflare Pages project created, no wrangler upload performed, no live
      deployment URL exists. `DEPLOYMENT.md` is a plan/checklist; `deploy.py` real upload path is
      untested against Cloudflare (dry-run/disabled gates are tested with fakes).
- [ ] **systemd installation:** `systemd/wpi-pipeline.service`, `systemd/wpi-pipeline.timer`, and
      `scripts/install_systemd_user.sh` are provided dormant; the installer has not been run, no
      units are installed/enabled, and the timer schedule is not active. Review paths/limits/env
      before any manual installation.
- [ ] **LLM usage:** `NullLlm` is the default and the pipeline never calls an LLM. `OpenCodeLlm`
      exists as scaffold but is not used or tested (no `opencode` binary dependency in tests). No
      AI-generated summaries/content are produced.
- [ ] **Corrections/removal automation:** `corrections` table and withdrawal columns exist; site
      `/correcciones` documents manual GitHub-issue handling. No CLI/API intake workflow or
      automated takedown/export rebuild command exists yet.
- [ ] **Scheduling/retention automation:** no scheduled backup/timer execution; `prune_backups()`
      exists/tested as a function but is not scheduled by CLI. Raw-document retention (180 days
      noted in PLAN) is not automated (no raw documents are created in MVP).
- [ ] **Live source verification:** robots.txt/ToS findings in `SOURCES.md` are from the
      2026-12-23 planning research; periodic re-verification and automatic `robots_status`/policy
      expiry workflows are not implemented.
- [ ] **Legal review and public launch:** no attorney review has been performed; nothing has been
      published or deployed.
