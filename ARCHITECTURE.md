# Architecture

Workplace Intelligence GT is a **local-first batch pipeline**. Private data (raw inputs, full texts,
the SQLite database) stays on the local machine; only validated, sanitized JSON and a static Astro
build are intended to leave it. The MVP vertical slice is implemented in Python 3.12 + SQLite, with
deterministic rule-based Spanish NLP and a static site in `site/`.

## Module map

### Top level

| Path | Purpose |
|---|---|
| `src/wpi/` | Python package (`wpi`, CLI entry point `wpi.cli:main`) |
| `migrations/0001_init.sql` | Initial SQLite schema + seeded source/policy rows |
| `config/example.toml` | Documented config template (copy to `config/config.toml` to override) |
| `config/topics.es-gt.yaml` | Spanish-Guatemala topic lexicon (21 topics; `acoso_laboral` marked `sensitive: true`) |
| `config/companies.seed.toml` | 36 real Guatemalan employers + aliases + industry + status |
| `site/` | Astro 7.5.3 + Tailwind CSS 4 + Pagefind 1.6 static site |
| `tests/` | 110 offline pytest tests + fixtures (`tests/fixtures/`) |
| `systemd/` | Dormant `wpi-pipeline.service` / `wpi-pipeline.timer` user units |
| `scripts/install_systemd_user.sh` | Dormant installer for the user timer (not run here) |
| `docs/mvp-spec.md` | Exact MVP source-of-truth spec |
| `PLAN.md` | Architecture, feasibility, and source research plan |

### Python package `src/wpi/`

| Module | Responsibility |
|---|---|
| `config.py` | `Settings`, `Thresholds`, `LlmConfig` from `config/config.toml` + env vars (`WPI_ROOT`, `WPI_DB_PATH`, `WPI_REDDIT_CLIENT_ID/SECRET`) |
| `logging.py` | stdlib logging setup with human UTC formatter or `--json` JSON-lines formatter |
| `db.py` | SQLite connection (`WAL`, `foreign_keys=ON`, `Row`), migration runner, `PRAGMA user_version`, online backup + backup pruning |
| `models.py` | Pydantic v2 models: `NormalizedRecord`, `TopicHit`, `ValidationResult`, `PublicCompanyPayload`, topics/ratings/excerpts payload pieces |
| `compliance.py` | Source policy gate (`decide`, `assert_allowed`, `SourceNotAllowed`), policy status updates, robots parser (`record_robots`), temporary blocking (`mark_blocked`) |
| `adapters/base.py` | `SourceAdapter` protocol + `ImportResult` dataclass |
| `adapters/curated_import.py` | CSV/JSON inbox adapter (`key="curated"`), consent gate requiring `consent_basis` + `provenance`, Pydantic validation, idempotent insert |
| `adapters/reddit_api.py` | Offline-testable Reddit OAuth client (`RedditClient`), `RedditNotConfigured`, `parse_listing()` fixture parser, `RedditApiAdapter` metadata; no pipeline integration and no live calls |
| `extract/dates_es.py` | `normalize_text()` (NFKC, zero-width removal, whitespace) and `parse_spanish_date()` (ISO, Spanish dates, relative Spanish dates) |
| `nlp/topics.py` | `TopicConfig`, `load_topic_config()`, `classify_topics()` — accent/case-insensitive word-boundary matching, multi-word first |
| `nlp/sentiment.py` | Deterministic Spanish polarity lexicon (`POSITIVE_TERMS`, `NEGATIVE_TERMS`), negation/intensifier handling, `score_sentiment()`, `sentence_sentiment()` |
| `nlp/record_type.py` | Rule-based `classify_record_type()` (hint, social source, work experience/former, customer complaint, job ad, news, unclear) |
| `nlp/pii.py` | `scrub_pii()` + `PiiFinding`: emails, GT/local phones, handles, URLs, NIT/DPI/CUI numbers in context, name introductions → placeholders `[EMAIL]`, `[TELÉFONO]`, `[USUARIO]`, `[URL]`, `[ID]`, `[NOMBRE]` |
| `nlp/llm.py` | Optional `LlmProvider` protocol, `NullLlm` default, `OpenCodeLlm` (shells to local `opencode` CLI). **Not used by the pipeline**; default provider is `null` |
| `resolve.py` | Company name normalization (accents, punctuation, legal suffixes), exact alias/name matching, RapidFuzz `token_sort_ratio` ≥ 90 with ambiguity check, Guatemala evidence check |
| `discover/base.py` | `SearchProvider` protocol + `SearchResult` dataclass (discovery scaffold) |
| `discover/registry.py` | `QUERY_TEMPLATES`, `build_queries()`, `extract_company_candidates()` (discovery scaffold; not wired to a live search provider) |
| `dedupe.py` | 64-bit SimHash over 3-gram shingles, Hamming distance, near-duplicate pairs within same company/type (plus RapidFuzz `token_set_ratio` ≥ 92 for short bodies), marks duplicate `rejected` |
| `validate.py` | `evaluate_record()`, `apply_validation()`: scrubs PII in place, sensitive-allegation detection, eligibility rules, approval/quarantine/validated statuses, moderation queue rows |
| `metrics.py` | `compute_company_metrics()`: per-company counts, topic frequencies, topic sentiment, rating mean, source counts; enforces `Thresholds`; writes `company_metrics` |
| `export.py` | `export_public()`: clears target dir, writes validated `PublicCompanyPayload` files, index, industries, sources, manifest; excerpts only from published records |
| `pipeline.py` | `STAGES`, `run_pipeline()`, per-stage `processing_runs` tracking, `promote_approved_records()`; stages `import`, `normalize`, `resolve`, `classify`, `dedupe`, `validate`, `metrics`, `export` |
| `build.py` | `run_site_build()` invokes `pnpm --dir site install` (if needed) and `pnpm --dir site build`; `validate_dist()` checks built output |
| `deploy.py` | `publish()` validates dist, records `deployments` rows; dry run by default; real `wrangler pages deploy` only with `dry_run=False` and `WPI_DEPLOY_ENABLED=1` |
| `cli.py` | Click CLI: `db`, `sources`, `companies`, `import`, `run`, `records`, `review`, `export`, `build`, `publish`, `health`, `seed-demo` |

Not present in the current codebase (planned/out of MVP scope): a live crawler/fetcher module,
`extract/html.py`, a Computrabajo adapter, RSS/news or registry adapters, and a SearXNG provider.

## Pipeline stages

`wpi run` executes stages in this order (each independently selectable with `--stages`), and wraps
each execution in a `processing_runs` row (`running` → `succeeded`/`failed`, with JSON stats or error
text):

1. **`import`** — `CuratedImportAdapter` checks the compliance gate for `curated`, scans
   `data/imports/*.csv` and `*.json`, rejects rows without `consent_basis` + `provenance`, validates
   via `NormalizedRecord`, and inserts records as `processing_status='extracted'`,
   `publication_eligible=0`. IDs are deterministic (`source_record_id`, default
   `sha256(body)[:16]`); duplicate `(source_id, source_record_id)` rows are ignored.
2. **`normalize`** — for `extracted` records: normalize body/title/pros/cons with
   `normalize_text()`, parse `published_at` via `parse_spanish_date()`, normalize `rating` to 0–5
   using `rating_scale`, compute `simhash` + `body_sha256`, set status `normalized`.
3. **`resolve`** — for `normalized` records: match `company_hint`/body against approved companies and
   aliases using exact normalized match, then fuzzy matching; require Guatemala evidence (22
   departments, "guatemala", "gt", `+502`, quetzal `Q`/currency signals, `.gt` URLs). Ambiguous or
   unproven records get `company_id NULL`; no company means not eligible later.
4. **`classify`** — for `normalized` records: assign `record_type` (hints, source kind, Spanish
   regex rules), detect topics from `config/topics.es-gt.yaml`, compute per-topic sentiment with
   `sentence_sentiment()`, overall sentiment, `relevance_score` (0–1 weighted type/topics/GT
   evidence), store `record_topics` rows and `topics_json`, set status `classified`.
5. **`dedupe`** — find near duplicates within the same company and record type via SimHash Hamming
   ≤ 3 (and RapidFuzz `token_set_ratio` ≥ 92 on bodies under 500 chars); mark duplicates `rejected`.
6. **`validate`** — evaluate eligibility on the original text first (so PII and sensitive
   allegations are detected), then scrub PII from body/title/pros/cons in place for private
   storage. Sensitive allegations → `quarantined` + `moderation_queue` row (highest priority).
   Records with PII findings are withheld (`validated`, not eligible). Otherwise approve if eligible:
   company assigned, record type not in `{customer_complaint, job_ad, unclear, news_article}`,
   Guatemala evidence present, body ≥ 40 chars, curated rows have consent basis, source policy
   approved, `auto_approve_eligible=1`. Eligible → `approved` + `publication_eligible=1` +
   `publication_records` placeholder; otherwise `validated` with `publication_eligible=0`.
7. **`metrics`** — per company, aggregate over `approved`/`published` records into
   `company_metrics`: `record_count`, `published_count`, `topic.<name>` (only if n ≥ 3),
   `sentiment.<name>` (only if n ≥ 3), `rating.mean` (only if n ≥ 5 and ratings exist),
   `source.<key>.count`. Delete-then-insert per company + `algorithm_version`.
8. **`export`** — promotes eligible `approved` records to `published` (as does `wpi export`), then
   writes sanitized JSON into `site/src/content/generated/`.

`wpi export` also calls `promote_approved_records()` and `export_public()`. `wpi health` reports
source decisions, the latest `processing_runs` per stage, record counts by status, open moderation
items, and DB size.

## Data flow

```text
data/imports/*.csv|*.json (curated, consent_basis + provenance)
        │
        ▼
[compliance gate: enabled + approved + not blocked + not expired]
        │
        ▼
records (private: full body/title/pros/cons, hashes, provenance, statuses)
        │
        ├── normalize (dates, ratings, text, sha256, simhash)
        ├── resolve (company_id, confidence, Guatemala evidence)
        ├── classify (record_type, record_topics, sentiment, relevance)
        ├── dedupe (reject near duplicates)
        ├── validate (PII scrub, quarantine, eligibility) ──► moderation_queue
        ├── metrics ───────────────────────────────────────► company_metrics
        └── export ─────────────────────────────────────────► site/src/content/generated/*.json
                                                                 │
                                                                 ▼
                                              Astro build + post-build JSON copy + Pagefind
                                                                 │
                                                                 ▼
                                                   site/dist + validate_dist()
                                                                 │
                                                                 ▼
                                    optional wrangler Direct Upload (NOT executed yet)
```

The `sources` and `source_policies` tables are seeded by `migrations/0001_init.sql`:
`curated` (approved, enabled), `reddit_guatemala` (pending, disabled), `computrabajo_gt`
(prohibited, disabled). Tables for future crawling/discovery exist in the schema (`discovered_urls`,
`crawl_jobs`, `raw_documents`) but no crawler populates them in this MVP.

## Private vs public split

- **Private, local only:** `data/wpi.sqlite3`, `records.body`/`title`/`pros`/`cons` (including PII
  placeholders after scrubbing), `raw_documents` (table exists; not used by the curated MVP),
  `moderation_queue`, `backups/`, `data/imports/` inputs, and generated JSON inputs before build.
  `data/`, `backups/`, `site/src/content/generated/`, `site/dist/`, and env files are gitignored.
- **Export whitelist:** Export does not read `raw_documents`. Export queries only approved companies and
  records with `processing_status='published'` (excerpts) or `approved`/`published` (counts,
  breakdown, ratings, topics), validates every company payload against `PublicCompanyPayload`, and
  writes only derived/whitelisted fields:
  - `companies/<slug>.json` — only for companies with `status='approved'` **and** ≥ 1 published
    record
  - `companies.index.json`, `industries.json`, `sources.json` (policy metadata, collection/reuse
    basis, latest record date), `manifest.json` (build id = SHA-256 of canonical manifest content,
    counts, versions)
- **Excerpt rule in code:** up to 5 excerpts per company, each at most `thresholds.max_excerpt_words`
  (default 25) words, PII-scrubbed again, normalized, case-insensitively deduplicated, attributed
  with source key/URL/date/record type. Full bodies are never exported.
- **Stale-output protection:** `export_public()` clears the whole target directory before writing;
  `validate_dist()` checks the built site for missing index/pages/sitemap/Pagefind, size/count
  limits, and leaked placeholders/handles/emails/phone numbers.
- **Corrections/removal support in schema:** `publication_records.withdrawn_at` /
  `withdrawal_reason` and the `corrections` table exist; the site's `/correcciones` page points to
  the GitHub issue tracker for requests. Automated takedown/correction CLI workflows are not yet
  implemented (see `ROADMAP.md`).

## Site structure (`site/`)

Astro 7.5.3, Tailwind CSS via `@tailwindcss/vite`, `@astrojs/sitemap`, Pagefind 1.6.0. Data is read
from `site/src/content/generated/` with a plain filesystem loader (`src/lib/data.ts`), tolerating an
absent/empty directory with honest empty states.

Routes/pages present: `/`, `/empresas`, `/empresas/[slug]` (generated for each exported company
JSON), `/industrias`, `/industrias/[sector]`, `/metodologia`, `/fuentes`, `/privacidad`,
`/limitaciones`, `/correcciones`, `/acerca`, `404`. The build script (`site/package.json`:
`astro build && node scripts/postbuild.mjs`) copies company JSON to `/companies/`, site data to
`/data/`, and runs Pagefind. `site/public/_headers` sets CSP and security headers; `robots.txt` and
sitemap are emitted. `site/public/CNAME` is intentionally not present.

## Configuration and runtime

- Paths default to: DB `data/wpi.sqlite3`, data `data/`, backups `backups/`, export
  `site/src/content/generated/`, config `config/`.
- Settings carry `algorithm_version = "topics-v1"`, `policy_version = "policy-v1"`, timezone
  `America/Guatemala`, user agent `workplace-intelligence-gt/0.1 (+https://github.com/kevintech/workplace-intelligence; polite crawler)`.
- `wpi --json` switches logs and command output to JSON; `--root` and `--config` override settings.
- SQLite always enables WAL and foreign keys on each connection; timestamps are UTC ISO-8601
  ending in `Z`. Backups use SQLite's online backup API and are written as
  `backups/wpi-YYYYMMDD-HHMMSS.sqlite3`.

## Current architectural boundaries

- No live fetch/crawl stage exists; `compliance.record_robots()` can parse and store robots verdicts
  but nothing in the pipeline calls it against the network.
- `RedditClient`/`parse_listing()` exist and are tested offline, but the Reddit source is `pending`
  and disabled; no pipeline stage calls Reddit.
- No Computrabajo adapter module exists; only its `sources`/`source_policies` row exists, marked
  `prohibited`.
- `OpenCodeLlm` is scaffolded but unused; `NullLlm` is the default and the pipeline never depends on
  an LLM.
- Deployment code exists and is gated; it has not been run against Cloudflare.
