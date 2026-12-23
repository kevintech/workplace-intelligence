# Roadmap

Priorities follow `PLAN.md`: P0 is the defensible MVP vertical slice, P1 extends coverage and
automation, P2 is later polish/expansion. Status is stated honestly: the local offline vertical
slice is implemented and tested; **no live network collection, no live Reddit calls, no Computrabajo
adapter, no deployment, no systemd installation, and no LLM usage have been performed**.

## P0 — MVP vertical slice (local-first, compliant)

| Item | Status | Notes |
|---|---|---|
| SQLite schema + migrations + source policy seed | **Implemented / tested** | `migrations/0001_init.sql`, `db.py` (WAL, foreign keys, `PRAGMA user_version`, backup/prune) |
| Compliance gate + robots parser + block/approve/revoke | **Implemented / tested** | `compliance.py`; CLI exit code 2 on policy refusal |
| Curated CSV/JSON import with consent + provenance gate | **Implemented / tested** | `adapters/curated_import.py`; idempotent re-import; rejects missing consent/provenance |
| Company registry seed (36 Guatemalan employers + aliases) | **Implemented / tested** | `config/companies.seed.toml`, `wpi companies seed` |
| Spanish date/text normalization | **Implemented / tested** | `extract/dates_es.py` |
| Topic lexicon (21 Spanish-Guatemala topics) + classifier | **Implemented / tested** | `config/topics.es-gt.yaml`, `nlp/topics.py` |
| Deterministic Spanish sentiment (negation/intensifiers) | **Implemented / tested** | `nlp/sentiment.py` |
| Record-type rules | **Implemented / tested** | `nlp/record_type.py` |
| PII scrubber | **Implemented / tested** | `nlp/pii.py`; placeholders, findings |
| Company resolution + Guatemala evidence | **Implemented / tested** | `resolve.py` (exact, fuzzy ≥ 90, ambiguity handling, GT evidence) |
| Near-duplicate detection | **Implemented / tested** | `dedupe.py` (SimHash + fuzzy short-body rule) |
| Validation, quarantine, moderation queue | **Implemented / tested** | `validate.py`, `wpi review` |
| Thresholded company metrics | **Implemented / tested** | `metrics.py`; `min_n_topic`/`min_n_rating` enforced |
| Sanitized export + whitelist payload validation | **Implemented / tested** | `export.py`; ≤ 25-word excerpts, max 5/company, stale-dir clearing |
| Pipeline stages + run tracking | **Implemented / tested** | `pipeline.py`; import→normalize→resolve→classify→dedupe→validate→metrics→export |
| CLI (`db`, `sources`, `companies`, `import`, `run`, `records`, `review`, `export`, `build`, `publish`, `health`, `seed-demo`) | **Implemented / tested** | Click CLI; tests use `CliRunner`; build/publish gates tested with fake dist |
| Synthetic demo seed | **Implemented / tested** | `wpi seed-demo`; all bodies prefixed `[SINTÉTICO]`; never real data |
| Astro + Tailwind + Pagefind site (Spanish) | **Implemented** | Pages, CSP headers, empty states, JSON-LD; build orchestration + dist validation exist; full pnpm build/preview is not part of the offline pytest suite |
| Documentation set | **Implemented** | README, ARCHITECTURE, SOURCES, DATA_POLICY, ROADMAP, DEPLOYMENT, TROUBLESHOOTING, IMPLEMENTATION_CHECKLIST |
| Reddit r/guatemala official API path | **Partially implemented / pending approval** | Offline-tested OAuth client skeleton + `parse_listing()` fixture parser; source policy remains `pending`, disabled; **no live API calls**, no pipeline ingestion stage |
| Computrabajo GT | **Blocked by policy** | Seeded `prohibited`, disabled; no adapter module; must not be scraped without written permission from DGNET/Computrabajo |

## P0 remaining operational gates (not code-complete work)

These are required before this can be considered a launched product:

1. **Real data with consent:** obtain a legitimate curated dataset (or written permission for
   another source) and document per-row `consent_basis`/`provenance`; never publish synthetic demo
   rows as real data.
2. **Reddit approval (if pursued):** register an OAuth app, accept Reddit Data API terms, configure
   `WPI_REDDIT_CLIENT_ID`/`WPI_REDDIT_CLIENT_SECRET`, approve the source through the gate, and then
   implement/integrate live ingestion.
3. **Computrabajo permission (if pursued):** send written permission request to DGNET/Computrabajo;
   if granted, review/record the policy change and implement a real adapter. If denied, leave
   prohibited.
4. **Legal review:** Guatemalan attorney review before public launch (engineering analysis in
   `DATA_POLICY.md` is not legal advice).
5. **Dry-run build check:** run `uv run wpi export`, `uv run wpi build`, inspect `site/dist`; deploy
   only after explicit approval.
6. **Deployment approval:** create Cloudflare Pages project and run real deployment (see
   `DEPLOYMENT.md`; NOT executed yet).

## P1 — Discovery, additional permitted sources, optional enrichment

Planned and **not implemented** unless noted:

- **Live crawler/fetch layer:** Scrapling-based polite fetcher/crawl stage with robots checking,
  rate limits, retries, `discovered_urls`/`crawl_jobs`/`raw_documents` population, source health and
  auto-blocking on repeated 403/429. Schema tables exist; no crawler code or live network run exists.
- **Reddit live ingestion:** approved OAuth search + ingestion into the pipeline, with attribution
  and periodic deletion reconciliation per Reddit terms.
- **Search/discovery provider:** wire `discover/base.SearchProvider` and `discover/registry.py`
  query templates to an optional self-hosted SearXNG instance; extract candidate companies for
  `pending_review`.
- **Additional sources:** Guatemalan news RSS feeds (headline + short excerpt + link only) and
  public registries/open data (MINTRAB, INE, COPRADEH, Registro Mercantil) for company/salary
  context; each requires a policy row, compliance review, and adapter.
- **Optional LLM enrichment:** `nlp/llm.py` already scaffolds `NullLlm` and `OpenCodeLlm` (local
  `opencode` CLI with `<untrusted_text>` delimiting and strict JSON), but the pipeline never calls
  it and no tests exercise the CLI. If enabled later: schema-constrained, evidence-bound, labelled
  AI-assisted, disabled by default.
- **Scheduling:** `systemd/wpi-pipeline.service` + `.timer` and `scripts/install_systemd_user.sh`
  are included dormant; the installer has **not** been executed and the timer is not installed
  here. It will need review of paths, `flock`/resource limits, and environment file before use.
- **Corrections/removal workflow:** schema (`corrections`, withdrawal fields) exists and
  `/correcciones` documents the manual path; automated request intake/CLI and response tracking are
  pending.
- **Retention cleanup:** `prune_backups()` exists/tested, but backup retention scheduling and raw
  document retention (180 days in `PLAN.md`) are not wired into CLI/automation.
- **Site enhancements:** submission/moderation intake, richer industry pages, analytics-free
  operational metrics if desired.

## P2 — Later expansion

- Additional permitted sources/partnerships (domain-specific, licensed, or public-data
  integrations) behind the same policy-row + adapter model.
- Company enrichment (locations, sector codes, registry identifiers) and salary benchmark context
  from public statistics, clearly separated from user reports.
- Broader language/terminology support (English job posts and mixed-language text) with careful
  evaluation.
- Optional privacy-friendly usage analytics (no trackers by default) and custom domain/CNAME setup
  if desired.
- Community maintenance workflows, periodic methodology review/versioning, and external audits of
  source compliance and data-policy adherence.

## What is explicitly NOT done

- No live network crawling or scraping of any site.
- No live Reddit API calls or credential use.
- No Computrabajo adapter, no Computrabajo data, no bypass mechanisms.
- No Cloudflare Pages project or deployment.
- No systemd unit installation.
- No LLM calls or LLM-generated content.
- No automated legal-compliance monitoring, no automated corrections intake.
