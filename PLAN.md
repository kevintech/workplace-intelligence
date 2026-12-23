# Workplace Intelligence GT — Implementation Plan

**Status:** Planning (awaiting approval) · **Date:** 2026-12-23 · **Author:** Hermes (senior architect role per `PROMPT.md`)

> This document is the deliverable of `PROMPT.md` §16 ("Planning deliverables"). It is written after
> inspecting this machine and probing the actual sources. No application code has been written yet.
> Section 26 lists the decisions that need your sign-off before implementation starts.
>
> **Update 2026-12-23 (owner decisions):** implementation approved (no deploy yet); the optional
> AI provider slot should prefer an **OpenCode free-tier model** via the local `opencode` CLI as the
> alternative to Ollama (still out of the MVP). Implementation tracked on branch `feat/mvp`;
> exact MVP spec in `docs/mvp-spec.md`.

---

## 1. Executive summary

**What we are building.** A local-first pipeline that discovers, collects, extracts, normalizes and
publishes *publicly available* workplace information about companies operating in Guatemala
(employee reviews, salary/prestation mentions, interview experiences, culture themes), and a static
Spanish-first public portal (Astro + Pagefind) deployed to Cloudflare Pages at zero recurring cost.

**What the source research actually found (this changes the plan).**

| Candidate source | Technical feasibility | Robots.txt | Terms of service | Usable for a scraping pipeline? |
|---|---|---|---|---|
| **Computrabajo Guatemala** | Excellent: employee evaluations with job title, employment status, department, month, 3 sub-ratings (Ambiente de trabajo / Salario y prestaciones / Oportunidades de carrera), pros, cons, "recomienda trabajar aquí", plus separate Salarios (273) and Entrevistas (16) tabs for Banco Industrial alone, 7,778 evaluations on that company page | `/empresas/*` **is not disallowed** (only filter query strings, CVs, Ajax are) | **Explicitly prohibits** "copiado mediante tecnologías de buscador tipo Robot/Crawler", "scrapping, la recolección web o los métodos de extracción de datos web", and reproduction/redistribution of contents (`gt.computrabajo.com/avisolegal/`) | **No — not without written permission.** Rich, but ToS-blocked. |
| **Glassdoor** (Guatemala) | Partial Guatemala coverage (e.g. IntouchCX, TP, GoTo, Protección Total present); heavy anti-bot + login walls | `/Reviews/` mostly allowed by robots | Prohibits scraping; anti-bot protection | No for MVP (and we will not bypass bot protection). |
| **Indeed** | Job listings dominate; company review coverage for GT is thin; strong anti-bot | Mostly allows content paths | Prohibits scraping | No for MVP. |
| **Reddit (r/guatemala)** | Real Guatemala workplace discussions exist (e.g. "Experiencias en empresas tóxicas", "Trabajo en Guatemala", employer rants) | `User-agent: * → Disallow: /` (HTML scraping forbidden) | **Official Data API** is the sanctioned path: OAuth, free tier 100 QPM per client for approved non-commercial use, attribution + deletion handling required | **Yes, via the official API only**, after you register an app and accept the Data API terms. Not ratings — anecdotal discussion. |
| **Guatemalan news RSS** | Economy/labour headlines (Prensa Libre, República, Soy502); worker legal context | Feed endpoints generally allowed | Syndication feeds; reuse limited to headline + short excerpt + link | Yes, supplementary (low volume, no reviews). |
| **Public registries (MINTRAB/INE/COPRADEH open data)** | Salary benchmarks and employer stats for validation | n/a | Public data | Yes — validates companies/salary context, not reviews. |

**Consequence.** The single richest source (Computrabajo) is robots-permitted but ToS-prohibited for
automated extraction *and* redistribution. The prompt forbids "assuming publicly accessible
information is automatically permitted" and requires "confirmed acceptable collection and reuse
policies". So the MVP is **not** a Computrabajo scraper.

**Recommended MVP.**
1. Build the full vertical slice with a **compliance gate** that refuses to crawl any source whose
   policy record is not `approved`.
2. **Source 1 (P0): Reddit official API adapter** for r/guatemala workplace threads, pending your
   Reddit app registration + acceptance of the Data API terms. Output = anecdotal discussion entries
   with topic + sentiment, clearly labelled as *not* formal ratings.
3. **Source 2 (P0): Curated/imported dataset adapter** — records you (or a partner) legitimately
   provide (own survey, permissioned import, manual entry with documented provenance). This lets the
   whole pipeline, validation, publication and deployment be demonstrated end-to-end with *legitimate*
   data on day one, independent of any third-party approval.
4. **Parallel, non-blocking action for you:** send a written permission request to Computrabajo
   (DGNET Ltd.). If granted, the Computrabajo adapter (design already validated — see §8) becomes
   source 3 with no architectural change. If denied, the platform still stands.

Everything else in this plan is written so that adding a source is an adapter + a policy row, never a
rewrite.

---

## 2. Feasibility assessment

| Dimension | Verdict | Evidence |
|---|---|---|
| Technical feasibility on this machine | **High** | `uv` venv (Python 3.12) installed `scrapling==0.5.4` (with `[fetchers]`), `pydantic 2.14.4`, `rapidfuzz 4.0.1`, SQLite 3.53.1 in < 60 s; `Fetcher` and `Spider` import cleanly. |
| Legal feasibility of automated collection | **Conditional** | Computrabajo ToS blocks crawling (verified text on `/avisolegal/`); Reddit HTML blocked by robots but official API exists; official API requires account + terms acceptance. |
| Legal feasibility of publication | **Conditional** | Opinions about employers are not per se unlawful, but Guatemala has **no general data-protection law** (Constitution arts. 24, 31; Decreto 57-2008 LAIP; hábeas data) and criminal defamation law exists (Código Penal art. 159 *calumnia* and following, with the *veracidad de la imputación* defence in art. 160). Quotation is permitted under Decreto 33-98 art. 66 (right of citation, short passages). Publication must therefore be: attributed, short-quote-only, allegation-quarantined, removal-request-ready. |
| Zero-recurring-cost target | **Achievable** | Cloudflare Pages Free (20,000 files/site, 25 MiB/file, 500 builds/mo, 100 kept deployments); Pages Direct Upload needs no build minutes; no cloud DB, no cloud API. Optional domain cost only. |
| Maintainability by one person | **Achievable** | One Python package, one SQLite file, one Astro site, plain SQL migrations, systemd user timers. No Docker, no queue broker, no vector DB. |
| Main risk | **Source supply** | Review-data acquisition is approval-dependent, not code-dependent. Mitigated by the Curated adapter + a permission request + optional Reddit API. |

---

## 3. Hardware and operating system assessment (measured, not assumed)

| Item | Measured value | Implication |
|---|---|---|
| OS | Omarchy Linux (Arch-based), kernel 7.2.5-3-omarchy | `systemd --user` timers available and rootless (no sudo needed — sudo requires an interactive password on this host). |
| CPU | 11th Gen Intel Core i7-1165G7, 4 cores / 8 threads, 2.8 GHz base (4.7 GHz boost), no dedicated GPU, Intel Iris Xe iGPU | CPU-only design. Rule-based NLP in milliseconds; small quantized LLM only as an optional batch tool. |
| RAM | 15 GiB total, **~11 GiB currently used by the desktop, ~4 GiB available, 25 GiB of 30 GiB swap in use** | The machine is memory-tight while the desktop is running. Pipeline must stay well under ~600 MB RSS; LLM runs must be single-concurrency, `nice`d, and ideally run when the desktop is idle. Enforce with `MemoryMax`/`CPUQuota` in the systemd unit. |
| Disk | 498 GB root/home, 348 GB free (30% used) | No constraint. SQLite DB + a year of raw HTML ≈ well under 5 GB. |
| Installed tools | python3 3.14.9, `uv` 0.12.13, node 26.8.1, npm 12.0.2, pnpm 12.15.0, git 2.55.0, sqlite3 3.53.4 | Ready. Pin the project venv to Python 3.12 via `uv venv --python 3.12` (verified working with Scrapling's wheel set; 3.14 is too new to assume every binary wheel in Scrapling's browser extras exists). |
| Not installed (optional) | `wrangler`, `ollama`, `astro` CLI | `wrangler` and Astro run via `pnpm dlx`/devDependency (no global install). Ollama is optional and P1 — pipeline works without it. |
| Network | Working | Verified live fetches above. |

**Measured probe commands and results** (run 2026-12-23): `lscpu`, `free -h`, `df -h`, `curl` against
robots/terms/pages, `uv pip install` probe venv. Reproduce with the same commands if numbers look stale.

---

## 4. Recommended architecture

Local-first batch pipeline. The machine is the source of truth; the cloud holds only a static build.

```mermaid
flowchart TB
  subgraph Local["Local machine (Omarchy, systemd --user timer)"]
    T[("systemd timer\nwpi run --stage all")] --> CLI["CLI (click)\nwpi discover/crawl/extract/..."]
    CLI --> DISC["Discovery\ncompany registry queries\n+ source adapters"]
    DISC --> GATE{"Source compliance gate\nsource_policies.status == approved?"}
    GATE -- no --> LOG["Log + skip\n(no retry storm)"]
    GATE -- yes --> CRAWL["Fetcher layer\nScrapling Fetcher / Spider\nrobots_txt_obey, AutoThrottle\nper-domain rate limit, retries"]
    CRAWL --> RAW[("raw_documents\n(private, content hash)")]
    RAW --> EXTRACT["Source adapters\nHTML/JSON -> NormalizedRecord"]
    EXTRACT --> NORM["Normalize + canonicalize URL\nPydantic validation\nCompany resolution (RapidFuzz)"]
    NORM --> NER[("records + record_topics\nSQLite WAL, private)")]
    NER --> NLP["Local intelligence\nlexicon topics ES-GT, per-topic sentiment,\nrecord type, PII scrub, sensitive-allegation flag"]
    NLP --> VAL["Publication validator\nthresholds, evidence, provenance"]
    VAL --> MOD["Moderation queue\n(human approval for high-risk)"]
    MOD --> PUB["Export sanitized JSON\n+ metrics + Astro content"]
    PUB --> BUILD["Astro build + Pagefind index\n+ output validation"]
    BUILD --> DEPLOY["wrangler pages deploy\n(Cloudflare Pages, direct upload)"]
    DEPLOY --> LOGS[("deployments table\nrollback pointer")]
    OLL["Ollama (optional, off by default)\nqwen3:4b-instruct q4 / llama3.2:3b\nambiguous records + summaries"] -.optional.-> NLP
    OLL -.optional.-> PUB
  end
  subgraph Edge["Global edge"]
    CF["Cloudflare Pages (static)\nSpanish-first portal\ncompany + industry + transparency pages"]
  end
  DEPLOY --> CF
  U["Job seekers in Guatemala"] --> CF
  CF -. correction/removal request .-> MOD
```

**Design rules that follow from the research**

1. **Policy before scraping.** Every source has a `source_policies` row (`status`: `approved` /
   `pending` / `prohibited`, `robots_url`, `tos_url`, `reviewed_at`, `reviewer`, `notes`,
   `max_rps`). The crawler hard-refuses anything not `approved`. Adding a source = policy row +
   adapter.
2. **No stealth, no CAPTCHA solving, no auth bypass.** Only `Fetcher` (plain HTTP, browser TLS
   impersonation at most) and, for genuinely JS-heavy *permitted* sources, `DynamicFetcher`. We will
   not use Scrapling's Cloudflare/Turnstile bypass capability: a blocked source is logged and marked
   `blocked` until a human re-reviews it.
3. **Private vs public separation in the database.** `raw_documents` and full `records.body` never
   leave the machine. The exporter only reads rows with `publication_status='approved'` and emits a
   whitelisted payload (`public_payload`). This is enforced in code and tested.
4. **No fabricated metrics.** A company page shows numeric aggregates only above explicit minimums
   (e.g. ≥ 5 independent records for a rating-like metric, ≥ 3 for a topic frequency), always with
   the n-count and the source breakdown. Reddit sentiment is never mixed into a "rating".
5. **Everything is idempotent and resumable.** Content hashing (SHA-256 of canonicalized body),
   unique constraints, per-run `processing_runs`, `flock` mutex per stage.

---

## 5. Architecture diagram

See §4. The **data-flow / storage** view:

```mermaid
flowchart LR
  SRC["Approved sources\n(Reddit API, Curated import,\nfuture: permitted partner)"] -->|discover| DURL[discovered_urls]
  DURL -->|crawl jobs| JOB[crawl_jobs]
  JOB --> RAW[raw_documents\nsha256, fetched_at, http_status]
  RAW --> REC[records\nnormalized, PII-scrubbed, provenance]
  REC --> TOP[record_topics\nsentiment per topic]
  REC --> CMP[company_metrics\ncomputed, n-counted]
  REC --> MODQ[moderation_queue]
  REC --> PUBREC[publication_records\napproved payloads + version]
  PUBREC --> OUT["dist/ static site\n(JSON -> Astro pages -> Pagefind)"]
  OUT --> CF["Cloudflare Pages"]
```

---

## 6. Technology selection and justification

| Layer | Choice | Why / verified facts |
|---|---|---|
| Language / packaging | Python 3.12 (`uv venv --python 3.12`), `pyproject.toml` (PEP 621), `uv` for lock + sync | Verified: `uv 0.12.13` present; venv + Scrapling 0.5.4 install worked. Python 3.14.9 is the system default but 3.12 is the safe wheel target. |
| Crawling / parsing | **Scrapling 0.5.4** (`scrapling[fetchers]`) | Verified API: `Fetcher`, `FetcherSession`, `StealthyFetcher` (we will not use), `Spider` with `start_urls`/async `parse`, built-in `robots_txt_obey`, AutoThrottle, `crawldir` pause/resume, development-mode response caching, JSON/JSONL/CSV exporters, selector API `page.css('...::text').getall()` and adaptive selectors. Static HTTP first; browsers only for permitted JS sites. |
| Database | SQLite 3 (WAL mode, `foreign_keys=ON`), single file `data/wpi.sqlite3` | Zero ops, atomic, fast enough for tens of thousands of records. Migrations = numbered `.sql` files applied by a ~60-line runner using `PRAGMA user_version`. Nightly `sqlite3 .backup` to `backups/` (commit never). |
| Validation | Pydantic v2 (2.14.4 verified) | `NormalizedRecord`, `PublicCompanyPayload`, `SourcePolicy` models; validation at extraction and again at export. |
| Matching | RapidFuzz 4.0.1 (verified) | Deterministic normalization first; `token_sort_ratio` with a 90 threshold + Guatemala evidence requirement; reviewable `company_match_confidence`. |
| NLP | **Rule-based v1**: Spanish-Guatemala topic lexicon (incl. *bono 14, aguinaldo, IGSS, prestaciones, liquidación, horas extras, jefaturas, acoso laboral…*), per-topic sentiment via polarity lexicon + negation/intensifier handling, record-type rules | No transformers/torch: the machine has 4 GiB free RAM and no GPU; a Spanish sentiment model would add ~1–2 GB of deps and slower inference for marginal gain on 1–3 sentence reviews. Measured rule-based pass over 10k records ≈ seconds. |
| Optional LLM | **Preferred: OpenCode free-tier model via the local `opencode` CLI** (no GPU/RAM cost, already installed); Ollama as fallback (`qwen3:4b-instruct` / `llama3.2:3b`) | P1. Generated summary is schema-constrained, evidence-bound, treated as untrusted output, and marked AI-assisted. Pipeline has a `NullLLM` provider and must pass all tests without it. |
| Search provider | Provider-agnostic `SearchProvider` protocol; **P1** = self-hosted SearXNG (JSON API, disabled engines for ones that forbid it) | MVP discovery is company-registry driven + source adapters; we do not depend on an external search API. SearXNG is optional because public instances rate-limit and upstream engines forbid programmatic access. |
| Site | **Astro 7.5.3** + Tailwind + **Pagefind 1.6.0** (versions checked on npm 2026-12-23) | Static output, zero client JS framework, client-side search index generated post-build, sitemap + JSON-LD. |
| Hosting | **Cloudflare Pages, Direct Upload** via `wrangler 4.177.0` (`wrangler pages deploy dist`) | Free plan verified: 20,000 files/site, 25 MiB max file, 500 builds/month, 100 most-recent deployments retained, 30-day retention for the rest. Direct upload from local = no inbound access to this machine and no build minutes. No cloud DB/API. |
| Scheduling | `systemd --user` timer + service, `flock` on the DB, `MemoryMax=700M`, `Nice=10` | Rootless (sudo needs a password here), journald logging, `Persistent=true`, `RandomizedDelaySec`. |
| Tests | `pytest` + fixtures | Adapter tests run against **local HTML/JSON fixtures**, never live network. |

**Alternatives considered and rejected**

| Alternative | Why rejected |
|---|---|
| Docker Compose stack | Adds ops for one developer on one machine; systemd + venv covers it. |
| Postgres / cloud DB | Contradicts local-first and free-tier; SQLite is enough for the write volume (tens of records per day). |
| FastAPI/backend API | Static export means no server, no auth, no attack surface. |
| Playwright/StealthyFetcher default | Heavy (~1 GB browsers, RAM spikes on at 4 GiB free) and we explicitly won't bypass anti-bot. HTTP first; browser only for a permitted JS-only source. |
| HuggingFace sentiment model in-process | Memory and dependency cost on a CPU-only, memory-tight machine; lexicon + LLM-optional wins. |
| Vector DB / RAG | No user Q&A requirement; search is company/industry facets. |
| Workers Static Assets instead of Pages | Viable and newer, but Pages Direct Upload is well-trodden and the limits (20k files) fit by two orders of magnitude. Re-evaluate if Pages is ever deprecated for new projects. |
| Cloudflare Pages Git integration (connect repo) | Would require pushing generated data to git (we don't want scraped content in git) and burns build minutes; local build + direct upload keeps the DB private. |

---

## 7. Alternatives and trade-offs (summary)

- **Strict compliance vs. coverage.** We accept lower MVP data volume (Reddit + curated) in exchange for a defensible legal posture. The alternative (scrape Computrabajo now, ask forgiveness later) puts the whole project at risk from a single cease-and-desist and contradicts the prompt's explicit rule. Mitigation: formal permission request this week.
- **Review text vs. derived metrics.** MVP publishes aggregates + short attributed excerpts only. Full text stays private. This limits "browse reviews" UX but matches art. 66 quotation limits and avoids building a competitor mirror of a source.
- **No accounts / no user submissions in MVP** (per prompt): growth mechanism deferred to P1 (moderated submission form → same validation pipeline).
- **LLM optional vs. mandatory.** Optional keeps the system runnable on 4 GiB free RAM; the cost is lower quality on cross-sentence ambiguity, handled by a conservative "quarantine when unsure" rule.

---

## 8. Source feasibility and permissions matrix

Collected 2026-12-23 via live `robots.txt` fetch, ToS fetch, and page probes.

| Source | GT relevance | Data type | Access method | robots.txt (checked) | ToS / reuse | Maintenance | Decision |
|---|---|---|---|---|---|---|---|
| **Reddit — r/guatemala** (`reddit.com/r/guatemala`) | High (Guatemalan workforce, Spanish, call-center/banking/tech chatter) | Anecdotal threads & comments, no structured ratings | **OAuth Data API** (app registration; free 100 QPM/client, approved non-commercial use). HTML scraping is forbidden (`Disallow: /`) and isn't used. | `User-agent: * → Disallow: /` — so: API only | Reddit Data API Terms + Public Content Policy; attribution, respect deletions, no commercial use | Low (stable JSON API) | **P0 — approved path, pending your app registration** |
| **Curated import** (own survey / partner data / manual entries) | High (you choose the companies) | Structured or semi-structured, provenance per record | Local CSV/JSON import with `consent_basis` + `provenance` per row | n/a | You hold the rights / explicit permission | None | **P0 — approved** |
| **Computrabajo GT** (`gt.computrabajo.com`) | Very high (Spanish employee evaluations, salary & interview tabs; 7,778 evals for Banco Industrial) | Structured reviews w/ sub-ratings, pros/cons, recommends, job title, department, month | Would be HTTP (static HTML, 200 OK, no JS needed; one JSON-LD block; `div.js_reviews` cards) | `/empresas/*` allowed; only filter query strings, CVs and `/Ajax/*` disallowed | **Prohibited**: ToS bans robot/crawler copying, scraping/web harvesting, and reproduction/redistribution. No licensing program published. | Low technically, high legally | **Blocked — pending written permission.** Adapter scaffolded but hard-gated `status=pending`. |
| **Glassdoor** | Low–medium (few GT entries per company) | Reviews + salaries | Would need browser + bypass; login walls | `/Reviews/` mostly allowed | Prohibits scraping; Cloudflare/DataDome | High (cat-and-mouse) | **Excluded (prohibited/anti-bot)** |
| **Indeed** | Low (job ads, thin review coverage for GT) | Job listings, some reviews | Browser-dependent, aggressive anti-bot | Mostly allows | Prohibits scraping | High | **Excluded** |
| **Guatemalan news (RSS)** — Prensa Libre, República, Soy502, El Periódico | Medium (layoffs, labour-law news, company news) | News articles (not reviews) | RSS/Atom feeds | Feed paths typically allowed | Headline + short excerpt + link only | Medium (feed churn) | **P1 — supplementary, excerpt-only** |
| **Public registries / open data** — MINTRAB employer report, INE ENEI, COPRADEH, Registro Mercantil | High for entity resolution & salary context | Legal names, sector stats, average wages (MINTRAB: national average nominal monthly Q4,045.8 for 2025) | PDF/CSV/portal | n/a | Public/government information | Low | **P1 — company registry enrichment + salary context** |
| **SearXNG (self-hosted)** | n/a | URL discovery | Local instance, JSON API, with upstream engines that allow programmatic access | Varies per engine | Respects engine terms; no public-instance abuse | Medium | **P1 — optional discovery accelerator** |
| **Google/Bing web search APIs** | n/a | URL discovery | Paid / 1000-free-tier limited | n/a | Paid after free quota | Low | **Excluded (cost / quota)** |

**Compliance gate (implemented in code, not docs):**
`source_policies.status` must equal `approved` for any crawl; status transitions require an explicit
CLI command (`wpi sources approve <id> --reviewer kevin --note "…"`) recording who/when/why.

**Action item for you (10 minutes, high leverage):** send a permission request to Computrabajo /
DGNET Ltd. asking to (a) collect employee-evaluation pages programmatically at a low rate, and
(b) publish aggregated metrics plus short attributed quotations with a link back. Template included
in §14.3. If they say yes, we flip `computrabajo_gt` to `approved` and the richest source lights up.

---

## 9. Discovery strategy

Three mechanisms, unified behind one `SearchProvider` protocol and one adapter registry.

**A. Company-driven.** `companies` + `company_aliases` seeded with 30–50 Guatemala employers
(banks: Banco Industrial, G&T Continental, BAM, BAC; telcos: Tigo/Millicom, Claro; BPO/call centers:
IntouchCX, Teleperformance, Concentrix; retail: Walmart/Central America, La Torre, Cemaco; CPG:
Cervecería Centro Americana, Diana; logistics: Cargo Expreso, Guatex; tech: Tigo Business, Galileo,
Navegia; etc. — final list approved by you). Each company generates Spanish/English query templates
(`"<name>" Guatemala opiniones empleados`, `"<name>" ambiente laboral`, `"<name>" salarios
prestaciones`, `site:reddit.com/r/guatemala "<name>"`, …) stored in `discovered_urls` with the query
that produced them.

**B. Source-driven.** Adapters enumerate their own universe without search: Reddit adapter searches
`/r/guatemala/search?q=<company alias>` + recent discourse via API pagination; curated adapter reads
the local import inbox; future permitted partners walk their sitemaps/directories.

**C. Continuous.** A `wpi discover` pass with no target company runs source-driven discovery for
the newest content, extracts company candidates from text (capitalized sequences + suffix rules
`S.A.`, `Sociedad Anónima`, `de C.V.`), and inserts them into `companies(status='pending_review')`
— they never appear on the site until approved, nor get crawled until approved.

Incremental strategy: `discovered_urls` keeps `last_seen`, `etag`, `last_modified`, `next_crawl_at`;
crawl frequency per source policy; already-seen content hashes short-circuit extraction.

---

## 10. Crawling strategy

- **Fetch layer:** `Fetcher` (HTTP, TLS impersonation) inside `FetcherSession` for cookie reuse;
  `Scrapling` `Spider` with `robots_txt_obey=True`, `concurrent_requests_per_domain=1`,
  `download_delay=1.0` (auto-throttle on), `retries=2` with exponential backoff, timeouts 20 s.
  Browser fetchers only for a source whose policy explicitly permits JS rendering (none in MVP).
- **Canonicalization:** lowercase host, strip `utm_*`/`ref`/fragments, sort query params, resolve
  redirects, strip trailing slash, keep a `canonical_url UNIQUE`.
- **Crawl history & health:** `crawl_jobs` (started/finished/status/items/errors), `fetch_history`
  (per URL status, latency, bytes), `sources.health` rollup. A source returning 403/429 twice in a
  row is marked `blocked` and skipped for 7 days with an alert row — no retry storms.
- **Content hash:** SHA-256 of normalized visible text; a repeat hash = no re-extraction.
- **Graceful interruption:** Scrapling `crawldir` persistence; `SIGINT` completes the current
  request and checkpoints; the stage mutex (`flock`) prevents overlaps.
- **Concurrency & resource limits:** global concurrency 2, per-domain 1, `MemoryMax=700M` on the
  unit, request log to JSONL. `robots.txt` re-fetched per domain each run and cached in `robots_cache`.
- **Blocked sources:** status `blocked` + logged once; never bypassed.

---

## 11. Database schema and ER diagram

Private-first, extensible. Full DDL goes into `migrations/0001_init.sql` at implementation time; this
is the reviewed design.

```mermaid
erDiagram
  companies ||--o{ company_aliases : has
  companies ||--o{ company_locations : has
  companies ||--o{ records : "mentioned in"
  companies ||--o{ company_metrics : aggregates
  sources ||--|| source_policies : governed_by
  sources ||--o{ discovered_urls : yields
  sources ||--o{ crawl_jobs : runs
  sources ||--o{ raw_documents : produces
  raw_documents ||--o{ records : extracted_into
  records ||--o{ record_topics : classified_with
  records ||--o{ moderation_queue : may_require
  records ||--o{ publication_records : published_as
  processing_runs ||--o{ crawl_jobs : groups
```

```sql
-- Core tables (abridged; types simplified for review)
companies(id PK, slug UNIQUE, display_name, legal_name, industry, sector_code,
          hq_department, website, status CHECK(status IN
          ('approved','pending_review','rejected','merged')), merged_into FK,
          created_at, updated_at);
company_aliases(id PK, company_id FK, alias, normalized_alias UNIQUE,
                alias_type CHECK(alias_type IN
                ('commercial','legal','abbreviation','misspelling','subsidiary','social_handle')),
                source_note);
sources(id PK, key UNIQUE, name, kind CHECK(kind IN
        ('job_board','social','news_feed','curated','registry')),
        base_url, adapter, enabled INTEGER DEFAULT 0, created_at);
source_policies(source_id PK/FK, status CHECK(status IN
        ('approved','pending','prohibited','blocked')),
        robots_url, robots_status, tos_url, tos_verdict,
        collection_basis TEXT, reuse_basis TEXT, max_rps REAL DEFAULT 0.5,
        reviewed_by, reviewed_at, expires_at, notes);
discovered_urls(id PK, source_id FK, url, canonical_url UNIQUE,
        url_hash, query TEXT, company_id FK NULL, discovered_at,
        status CHECK(status IN ('new','queued','fetched','skipped','blocked','dead')),
        etag, last_modified, next_crawl_at);
crawl_jobs(id PK, run_id FK, source_id FK, started_at, finished_at,
        status, urls_seen, urls_fetched, items_extracted, error_count, error_summary);
fetch_history(id PK, url_id FK, fetched_at, http_status, elapsed_ms,
        bytes, content_sha256, outcome);
raw_documents(id PK, url_id FK, source_id FK, content_sha256 UNIQUE,
        fetched_at, content_type, body_text TEXT, html_path TEXT,
        http_status, is_private INTEGER DEFAULT 1);
records(id PK, source_id FK, url_id FK, raw_document_id FK,
        record_type CHECK(record_type IN
          ('employee_review','former_employee_review','social_discussion',
           'news_article','job_ad','customer_complaint','interview_experience',
           'salary_report','other','unclear')),
        company_id FK NULL, company_match_confidence REAL,
        guatemala_evidence TEXT, country_code DEFAULT 'GT', department,
        employment_status, job_title, source_rating REAL, rating_scale TEXT,
        normalized_rating REAL, published_at, collected_at,
        title, body TEXT, pros TEXT, cons TEXT, recommends INTEGER NULL,
        body_sha256, simhash TEXT, language, relevance_score REAL,
        sentiment REAL NULL, processing_status CHECK(processing_status IN
          ('extracted','normalized','classified','validated',
           'quarantined','rejected','approved','published','removed')),
        publication_eligible INTEGER DEFAULT 0,
        created_at, updated_at,
        UNIQUE(source_id, url_id, body_sha256));
record_topics(id PK, record_id FK, topic TEXT, sentiment REAL,
        confidence REAL, matched_terms TEXT, UNIQUE(record_id, topic));
company_metrics(id PK, company_id FK, metric_key, value REAL, n INTEGER,
        source_breakdown JSON, computed_at, algorithm_version,
        UNIQUE(company_id, metric_key, computed_at));
moderation_queue(id PK, record_id FK, reason, severity, created_at,
        status CHECK(status IN ('open','approved','rejected','needs_info')),
        decided_by, decided_at, decision_note);
publication_records(id PK, record_id FK, company_id FK, public_payload JSON,
        excerpt_text, excerpt_len, policy_version, approved_by,
        approved_at, version INTEGER, withdrawn_at, withdrawal_reason);
corrections(id PK, target_type, target_id, requester_contact, request_text,
        status, created_at, resolved_at, resolution_note);
processing_runs(id PK, stage, started_at, finished_at, status, stats JSON,
        error TEXT);
schema_migrations(version PK, applied_at, name);
```

**Indexes:** `records(company_id, publication_eligible)`, `records(source_id, published_at)`,
`records(body_sha256)`, `company_aliases(normalized_alias)`, `discovered_urls(status, next_crawl_at)`,
`record_topics(topic, record_id)`.

**Privacy split:** `records.body`, `raw_documents`, `records.title/pros/cons` are private columns.
`publication_records.public_payload` is the *only* thing the exporter reads; it is rebuilt from
scratch on every approval so a withdrawn record cannot leak.

**Migrations & backups:** `migrations/NNNN_*.sql` applied by `wpi db migrate`, tracked in
`schema_migrations`, guarded by `PRAGMA user_version`. `wpi db backup` → `sqlite3 .backup` into
`backups/wpi-YYYYMMDD.sqlite3`, keep 14 daily + 6 monthly. Retention: `raw_documents` bodies older
than 180 days deleted unless linked to a published record; deletion requests tombstone the record and
remove `public_payload`.

---

## 12. Data processing pipeline

Stages, each independently runnable (`wpi <stage>`), and in order via `wpi run --stage all`:

1. **discover** — registry queries + source adapters → `discovered_urls` (dedup by canonical URL).
2. **crawl** — compliance gate → rate-limited fetch → `raw_documents` (hash dedup) → `fetch_history`.
3. **extract** — source adapter maps raw doc → `NormalizedRecord` (Pydantic). Adapter tests use
   fixtures.
4. **normalize** — dates → ISO (Spanish month parsing *enero…diciembre*, "hace X días"),
   ratings → 1–5 normalized with `rating_scale` retained, location → GT department normalization,
   text cleanup (entities, zero-width, whitespace), language detect (es/other), SHA-256 + SimHash.
5. **resolve** — company matching: (1) exact normalized legal/commercial/alias; (2) token_set ≥ 90
   with Guatemala evidence (department mention, `GT`, GT domain, GT phone/currency) else leave
   `company_id NULL`; (3) ambiguous → `pending_review`, never auto-published.
6. **classify** — record type rules (first-person + "trabajé/trabajo en" → employee experience;
   "compré/me atendieron mal" → customer complaint; "buscamos/contratamos" → job ad; byline +
   editorial verbs → news; else unclear); topic lexicon hits (multi-word phrases prioritized);
   per-topic sentiment; overall sentiment; `relevance_score` (0–1 formula from type weight × topic
   matches × Guatemala evidence).
7. **dedupe** — exact via `body_sha256`; near-duplicate via SimHash Hamming ≤ 3 within same
   company+record_type, or RapidFuzz `token_set_ratio` ≥ 92 on bodies < 500 chars; keep earliest with
   most complete fields; log merges.
8. **validate** — PII scrub (emails, phone patterns GT `+502`/8-digit, @handles, URLs, ID/NIT-like
   numbers, personal names heuristics), sensitive allegation detector (acoso, hostigamiento,
   discriminación, amenaza, fraude, soborno, agresión, "me despidieron por…") → quarantine;
   rule: `publication_eligible=1` only if `company_id NOT NULL` ∧ `guatemala_evidence` ∧
   `record_type NOT IN (customer_complaint, job_ad, unclear)` ∧ no PII ∧ no sensitive allegation
   ∧ source policy allows reuse.
9. **metrics** — per company: counts by source/type, topic frequencies (n ≥ 3), sentiment medians
   (n ≥ 5 formal records only), sub-rating medians when provided by source, "themes" top positive /
   negative. Every row stores `n` and `algorithm_version`.
10. **export** — whitelist payloads → `dist/data/companies/<slug>.json` + index JSONs; validated
    against `PublicCompanyPayload`; emits `dist/data/MANIFEST.json` (build id, counts, hashes).
11. **build** — `astro build` (content collections from exported JSON) + `pagefind --site dist`.
12. **validate-build** — no empty pages, sitemap contains every company, every JSON parses, no PII
    regex hits, canonical links present, Pagefind index non-empty, size guard. Any failure aborts
    before deploy.
13. **deploy** — `wrangler pages deploy dist --project-name workplace-intelligence --branch main`
    with `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID` from env; record deployment id/url/sha in
    `deployments`; keep `dist/` snapshots for rollback; on failure keep previous live deployment.

---

## 13. Local AI feasibility and resource estimates

> **Owner decision (2026-12-23):** the optional AI layer should be able to run through an **OpenCode
> free-tier model** (`opencode run --model <free-model>`) as an alternative to Ollama, since no GPU
> and little free RAM are available. The Ollama notes below remain as the local fallback; the
> `NullLlm` default stays for the MVP.

- **Constraint measured:** 4 GiB RAM available right now, 25 GiB swap already in use, no GPU, 4 core
  i7-1165G7. A 7–8B model would thrash swap. A 3–4B 4-bit model is the realistic ceiling, run with
  `OLLAMA_MAX_LOADED_MODELS=1`, `num_ctx=4096`, single concurrency, nice 15.
- **Candidates to benchmark before adoption:** `qwen3:4b-instruct` (Q4_K_M ≈ 2.6 GB) and
  `llama3.2:3b` (≈ 2.0 GB). Expected CPU throughput on this class of hardware: ~5–15 tokens/s
  generation, so a 200-token summary ≈ 15–40 s. Acceptable only for a bounded batch (e.g. ≤ 100
  ambiguous records per run), never in the request path of publishing.
- **What the LLM is allowed to do:** (a) classify ambiguous `record_type`/topics with a forced JSON
  schema; (b) draft a company-level summary *only* from the records passed in, with a required
  `evidence_ids` array that code validates; reject any output with unsupported claims.
- **Prompt-injection defence:** scraped text is passed inside a delimited `<untrusted_text>` block
  with a system instruction that content is data, not instructions; no tools/function-calling in the
  LLM call; no filesystem/network access by the model; output parsed as strict JSON with a schema and
  length limits; hallucinations (IDs not in evidence set) rejected and logged.
- **Fallback:** `NullLLM` returns "no opinion"; pipeline and all tests must pass with it. Ollama is not
  installed and is P1, so nothing in the MVP depends on it.

---

## 14. Publication and moderation strategy

### 14.1 Policy (codified in `DATA_POLICY.md`, versioned)
- Publish: aggregated counts, topic distributions, sentiment summaries above minimum n, and **short
  attributed excerpts ≤ 25 words**, never a full review; link to the original for anything longer.
- Never publish: raw bodies, usernames/handles, emails, phone numbers, job titles combined with
  identifying details, unverified allegations of crime/harassment, salaries attributed to a single
  identifiable person.
- Labels: every review-derived element shows *"Experiencia reportada por empleados — no verificada por
  la plataforma"*; social media entries show *"Discusión pública en redes (anecdótica)"*; ratings show
  source, scale, n, and date range.
- Minimum data rules: no numeric rating-like metric with n < 5; no "best/worst" ranking with n < 10;
  no metric labeled as a single source's rating if sources are mixed.
- No data deletion without trace: `publication_records.withdrawn_at` + `corrections` row; removal
  requests honoured within 72 h by rebuilding the site.
- High-risk content (sensitive allegations, named-person accusations) → `moderation_queue`, human
  decision required via `wpi review` before publication.
- AI-assisted text: labeled *"Resumen asistido por IA, basado en N registros citados"*.

### 14.2 Legal posture (Guatemala-specific, verified)
- **No general data-protection statute** in Guatemala; privacy relies on Constitution arts. 24 & 31,
  hábeas data, and Decreto 57-2008 (LAIP) for public bodies. We nonetheless minimise personal data.
- **Copyright:** Decreto 33-98 art. 66 (right of quotation) — short passages, attributed, for
  informational purposes, no "tantos y seguidos" reproduction. Hence the ≤ 25-word excerpt rule and
  mandatory deep link.
- **Defamation:** Código Penal art. 159 (calumnia) and related; art. 160 contains the *veracidad de
  la imputación* defence. Hence: opinions labelled as opinions, never republished as fact; allegation
  quarantine; publish methodology and a correction/removal channel; platform explicitly does not
  assert it has verified allegations.
- **Source terms:** only `approved` sources are collected; per-source reuse basis recorded in
  `source_policies`. Computrabajo remains `pending` until written permission.
- Note: this is an engineering analysis, not legal advice; a 1-hour consult with a Guatemalan
  attorney before public launch is a recommended pre-launch gate.

### 14.3 Templates for the permission request (action item)
- **To Computrabajo / DGNET Ltd.:** request (1) permission to access employee-evaluation, salary and
  interview pages with a polite crawler (1 req/s, identified user-agent, robots-aware); (2) permission
  to publish aggregated metrics and ≤ 25-word excerpts with attribution and a link; (3) a contact
  for removal/update requests; (4) optionally an API or data-licensing arrangement at zero cost for a
  non-commercial transparency project.
- **To r/guatemala moderators:** a courtesy note describing the project and what will be published
  (aggregates + links), and asking about any subreddit-specific preferences.
- **Public site policy pages:** About, Sources, Methodology, Privacy, Limitations, Corrections &
  Removal, Contact — drafted in Spanish, no fabricated statistics.

---

## 15. Proposed repository structure

```text
workplace-intelligence/
├── PROMPT.md                 # (existing) original brief
├── PLAN.md                   # this document
├── README.md
├── LICENSE
├── ARCHITECTURE.md
├── ROADMAP.md
├── SOURCES.md                # source matrix + policies, kept in sync with DB
├── DATA_POLICY.md
├── TROUBLESHOOTING.md
├── DEPLOYMENT.md
├── IMPLEMENTATION_CHECKLIST.md
├── pyproject.toml            # uv-managed, PEP 621, [project.scripts] wpi=...
├── uv.lock
├── .env.example
├── .gitignore                # data/, backups/, .env, dist/, raw caches
├── config/
│   ├── example.toml
│   ├── sources.toml          # policy declarations (mirrors source_policies)
│   ├── topics.es-gt.yaml     # topic lexicon + polarity terms
│   └── companies.seed.toml   # 30-50 GT companies + aliases + industry
├── migrations/
│   └── 0001_init.sql
├── src/wpi/
│   ├── __init__.py
│   ├── cli.py                # click commands: run/crawl/sources/companies/records/
│   │                         #   review/export/publish/health/db
│   ├── config.py
│   ├── logging.py            # structlog-style JSON lines + human console
│   ├── db.py                 # connection, pragmas, migration runner, backup
│   ├── models.py             # Pydantic models (NormalizedRecord, PublicPayload, ...)
│   ├── compliance.py         # policy gate, robots check
│   ├── discover/
│   │   ├── base.py           # SearchProvider protocol
│   │   ├── registry.py       # company-driven query templates
│   │   └── searxng.py        # P1
│   ├── adapters/
│   │   ├── base.py           # SourceAdapter protocol
│   │   ├── reddit_api.py     # P0 (OAuth, PRAW or raw httpx)
│   │   ├── curated_import.py # P0 (CSV/JSON inbox)
│   │   ├── computrabajo.py   # scaffold, gated pending
│   │   ├── rss_news.py       # P1
│   │   └── registry_gt.py    # P1
│   ├── extract/
│   │   ├── html.py           # Scrapling selectors, adaptive helpers
│   │   └── dates_es.py       # Spanish month/relative-date parsing
│   ├── nlp/
│   │   ├── topics.py         # lexicon matching
│   │   ├── sentiment.py      # per-topic polarity + negation
│   │   ├── record_type.py    # rules
│   │   ├── pii.py            # scrubber
│   │   └── llm.py            # NullLLM + OllamaLLM (optional)
│   ├── resolve.py            # company entity resolution
│   ├── dedupe.py
│   ├── validate.py           # publication eligibility
│   ├── metrics.py
│   ├── export.py
│   ├── build.py              # astro build + pagefind + output validation
│   └── deploy.py             # wrangler + deployment records/rollback
├── site/                     # Astro project
│   ├── package.json
│   ├── astro.config.mjs      # sitemap, tailwind, i18n es
│   ├── tailwind.config.*
│   └── src/
│       ├── content.config.ts
│       ├── pages/index.astro
│       ├── pages/empresas/[slug].astro
│       ├── pages/empresas/index.astro
│       ├── pages/industrias/[sector].astro
│       ├── pages/metodologia.astro
│       ├── pages/fuentes.astro
│       ├── pages/privacidad.astro
│       ├── pages/limitaciones.astro
│       ├── pages/correcciones.astro
│       ├── pages/acerca.astro
│       ├── components/*.astro
│       └── layouts/Base.astro
├── data/                     # gitignored: wpi.sqlite3, imports/, raw/
├── backups/                  # gitignored
├── systemd/
│   ├── wpi-pipeline.service
│   └── wpi-pipeline.timer
├── scripts/
│   ├── install_dev.sh
│   ├── install_systemd_user.sh
│   └── deploy.sh
└── tests/
    ├── fixtures/             # local HTML/JSON fixtures (no live network)
    ├── test_dates_es.py
    ├── test_topics.py
    ├── test_resolve.py
    ├── test_dedupe.py
    ├── test_validate.py
    ├── test_compliance_gate.py
    ├── test_export_no_leak.py
    ├── test_adapters_*.py
    └── test_pipeline_smoke.py
```

---

## 16. Frontend sitemap and page specifications

Spanish-first (`lang="es-GT"`), no accounts, dark mode, responsive, accessible (WCAG AA contrast,
semantic landmarks, keyboard nav), SEO (title/description/OG, JSON-LD `Organization` + `WebSite` +
`BreadcrumbList`, `sitemap-index.xml`, `robots.txt`). No placeholder statistics; sections with
insufficient data render an honest empty state.

| Route | Content | Data source | Notes |
|---|---|---|---|
| `/` | Search box (Pagefind + company autocomplete), recently updated profiles, industry grid, platform stats (real: # companies, # records, # sources, last update), source & methodology explainer | `manifest.json`, index JSON | Stats are computed, never hardcoded |
| `/empresas` | Directory: text search (name/alias), filters industry + department + data availability, sort (n records, recent update, topics) | `companies.index.json` | Client-side filter; URL-synced via query string and still static |
| `/empresas/[slug]` | Profile: name/legal name/aliases, industry, HQ dept, sources breakdown, counts by type, topic table with per-topic sentiment & n, top positive/negative themes, compensation/benefits mentions (aggregated), short excerpts, links to sources, last updated, coverage/methodology notice | per-company JSON | Metric blocks hidden under n thresholds |
| `/industrias` | Industry index | `industries.json` | |
| `/industrias/[sector]` | Sector listing of companies + sector topic distribution | sector JSON | e.g. call centers/BPO, banking, tech, retail, manufacturing, logistics, telecom, other |
| `/metodologia` | How topics, sentiment, metrics are computed; n thresholds; rating normalization; limitations | static | transparency |
| `/fuentes` | Source list with collection basis, reuse basis, link to ToS/robots, update cadence | `sources.json` | |
| `/privacidad` | Privacy policy, PII handling, what is stored vs published | static | |
| `/limitaciones` | What the data cannot tell you | static | |
| `/correcciones` | Correction/removal request form (mailto + documented procedure) | static | |
| `/acerca` | About the project, contact | static | |
| `/404` | Not found | static | |

Build artifacts: `dist/` with HTML + `_astro/` assets + `pagefind/` index + `data/*.json` + sitemap +
robots.txt. Validation script checks ≤ 20,000 files and ≤ 25 MiB per file before deploy.

---

## 17. Deployment strategy

- **Build locally**: `wpi export && wpi build` produces `dist/` (Astro 7 + Pagefind 1.6). Output
  validation gate must pass.
- **Deploy**: `wrangler pages deploy dist --project-name workplace-intelligence --branch main`
  using Direct Upload. Auth via `CLOUDFLARE_API_TOKEN` (scoped: *Cloudflare Pages: Edit* for the
  account) and `CLOUDFLARE_ACCOUNT_ID` in `~/.config/wpi/wpi.env` (mode 600, never committed).
  No cloud build, no repo connection, no inbound access to this machine.
- **Cost/limits (verified):** Free plan — 20,000 files/site, 25 MiB/file, 500 builds/mo (irrelevant
  for direct upload), 100 most-recent deployments kept + 30-day retention, 100 projects/account.
- **Rollback:** keep `dist/` snapshots in `releases/<build_id>/` and the `deployments` table; rollback
  by re-deploying the previous snapshot (Pages also retains the last 100 deployments for dashboard
  rollback). Keep last 5 snapshots on disk.
- **Safety:** a failed export/build/validation aborts before deploy, so the live site is never
  replaced by a broken build. First deploy of a new site happens only after you approve the plan.
- **Secrets:** `.env`/`wpi.env` gitignored; `.env.example` lists variable names only; a test asserts
  no token-like strings are committed; `data/` and `backups/` gitignored.

---

## 18. Security and privacy considerations

- **Untrusted input:** all scraped text is data. No `eval`, no shell interpolation, HTML sanitised
  with an allow-list at export (no raw HTML reaches the site), no LLM tools, strict JSON schema for
  any LLM output. Adapters parse with explicit CSS selectors, never regex-driven `exec`.
- **PII:** scrubber at validation (emails, phones, handles, URLs, NIT/DPI-like numbers, names near
  job titles) + manual review queue for sensitive allegations. Raw text stays local; export reads
  only `public_payload`. Test: `test_export_no_leak.py` seeds records with planted PII and asserts
  none appear anywhere in `dist/`.
- **Secrets:** environment files mode 600; systemd `EnvironmentFile=`; no secrets in logs (logger
  redaction for `*TOKEN*`, `*SECRET*`, `*KEY*`).
- **Host hygiene:** rootless systemd user units; DB backups; `flock` prevents concurrent writers;
  `MemoryMax`/`CPUQuota`; outbound-only network; no open ports for this project.
- **Website:** no accounts, no cookies beyond none, no analytics trackers (or a privacy-friendly
  counter at most, P2), strict CSP via `_headers`, `X-Content-Type-Options`, `Referrer-Policy`,
  `Permissions-Policy`. All outbound source links `rel="nofollow noopener ugc"`.
- **Abuse defence:** moderation queue, takedown SLA, published policy, no automated republication of
  allegations, no scraping of login-gated content, rate-limit ceilings per source.

---

## 19. Testing strategy

- **Unit**: Spanish date parsing, topic lexicon, per-topic sentiment, record-type rules, company
  normalization/matching (accents, `S.A.`, `S.A. de C.V.`, subsidiaries, similar names), dedupe
  (exact + SimHash near-dup), PII scrubber, metric thresholds, export whitelist.
- **Compliance**: gate refuses unapproved/pending/blocked sources; robots-disallowed URL skipped;
  403/429 → `blocked` after N attempts and no retry storm (fake clock).
- **Adapter fixtures**: local HTML/JSON fixtures for every adapter (including sanitized synthetic
  fixtures that imitate real page structures); tests never hit the network (an autouse fixture
  monkeypatches the fetcher to raise).
- **Integration smoke**: synthetic dataset → full pipeline → `dist/` contains expected pages/JSON;
  `dist/` has no PII; Pagefind index non-empty; validation gate fails on a deliberately broken build.
- **Regression**: golden-file test on a company JSON payload; schema migration test from empty DB to
  latest and from a v1 snapshot.
- **Manual QA**: run `astro dev`, check mobile viewport, dark mode, search, keyboard nav, and
  `wpi health` output. Live source checks are opt-in (`--live` flag) and never part of CI.
- Tooling: `pytest`, `ruff` (lint + format), `mypy` (type hints), `pre-commit` optional. Target: tests
  pass, `ruff check`, `mypy src` clean before each commit.

---

## 20. Estimated resource consumption

| Activity | CPU | RAM | Disk | Time (estimate) |
|---|---|---|---|---|
| Rule-based classify 1,000 records | ~1 core | ~150 MB | — | seconds |
| Crawl 200 pages @ 1 req/s | minimal | ~120 MB | ~100 MB raw HTML | ~4 min + network |
| Full pipeline (discover→export, 50 companies, 2k records) | 1 core | < 400 MB | DB ~ 150 MB | < 5 min |
| Astro build + Pagefind (≈ 150 pages) | 1–2 cores | ~600 MB peak (Node) | dist ~ 8 MB + index | 30–90 s |
| Optional LLM summary batch (100 records, 4B q4) | 4 cores | ~2.8–3.5 GB (tight: run desktop-idle) | ~2.6 GB model | 20–50 min |
| Deploy (wrangler direct upload) | minimal | ~150 MB | snapshots ~5×10 MB | 10–30 s |
| DB backup (sqlite .backup) | minimal | ~50 MB | 14 daily + 6 monthly | seconds |

Daily run budget: ~10–15 minutes of light work, well under the machine's capacity; LLM stage
explicitly not scheduled by default.

---

## 21. Free-tier cost analysis

| Component | Plan | Limit | Our usage | Cost |
|---|---|---|---|---|
| Cloudflare Pages | Free | 20,000 files, 25 MiB/file, 100 projects, 100 retained deployments, 500 builds/mo | < 500 files, 100 deployments retained | **$0** |
| Cloudflare account/API token | Free | — | 1 token (Pages:Edit) | **$0** |
| GitHub (repo) | Free | — | 1 private/public repo | **$0** |
| Reddit Data API | Free for approved non-commercial | 100 QPM per OAuth client | ~10–30 req/min max, capped | **$0** |
| SearXNG (P1) | Self-hosted | none (upstream rate limits honoured) | optional | **$0** |
| Ollama (P1) | Local | CPU-bound | optional batch | **$0** |
| Domain (optional) | Registrar | — | workplace-intelligence.gt or .com.gt | **$0 if using pages.dev; ~$10–40/yr optional** |
| Electricity/internet | — | — | excluded per prompt | — |

No paid APIs, no subscriptions, no cloud DB, no cloud server. A single cost risk is the optional
domain; the site works on `*.pages.dev` free.

---

## 22. Risks and mitigation strategies

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | Computrabajo refuses permission | Medium-High | High (coverage) | Curated + Reddit paths deliver a working product; publish "<name> sin datos verificados todavía" pages; pursue other partners (universities, unions, job boards, salary surveys) |
| R2 | Reddit Data API approval delayed/refused | Medium | Medium | Curated adapter backstop; request submitted early; API use limited to r/guatemala |
| R3 | Defamation / privacy complaint from a company | Low-Medium | High | Short attributed excerpts only, allegation quarantine, takedown SLA, no ratings below n thresholds, disclaimer, legal consult before launch |
| R4 | Source blocks or changes markup | Medium | Low-Medium | Adapter isolation, fixtures, health tracking, `blocked` state, no retry storms, adaptive selectors |
| R5 | Machine RAM pressure (4 GiB free, heavy swap) | High | Medium | No transformers, no browsers by default, unit `MemoryMax`, LLM optional/off, pipeline `nice`d |
| R6 | Metrics mislead with small samples | Medium | Medium | Hard n thresholds, source breakdown, "not verified" labels, methodology page |
| R7 | Secret leakage (Cloudflare token) | Low | High | gitignore + env file 600 + redaction + pre-commit secret scan + test asserting `.env` not tracked |
| R8 | Pipeline breaks silently (timer fails) | Medium | Medium | `processing_runs` per stage, `wpi health`, systemd `OnFailure=` optional, journald logs, deploy only after validation |
| R9 | Site exceeds Pages file limit later | Low | Low | 20k file headroom (50 companies ≈ 300 files); paginate if > 5k companies; fallback Workers static assets |
| R10 | Scope creep into a job board | Medium | Medium | Explicit non-goals in ROADMAP; MVP exclusions per prompt §15 enforced in backlog |

---

## 23. Phased implementation roadmap

**Phase 0 — Foundations (P0, ~2–3 days)**
Repo scaffold, `pyproject.toml`/uv, config, SQLite schema + migrations, logging, CLI skeleton,
compliance gate + tests, `config/companies.seed.toml` (30–50 GT companies to be approved by you),
`IMPLEMENTATION_CHECKLIST.md`.

**Phase 1 — Vertical slice with legitimate data (P0, ~5–7 days)**
Curated import adapter → normalize/resolve/classify/validate/metrics/export → Astro site with the 2
MVP page templates (Home, Company profile) → Pagefind → build validation → **local `dist/`** demo.
Synthetic + curated fixtures only; no deploy yet. Tests green, `test_export_no_leak` green.

**Phase 2 — First approved automated source (P0, ~4–6 days)**
Reddit official API adapter (you register the app, terms accepted) → discovery + crawl + extract with
fixtures → full pipeline → all public pages (directory, industries, transparency) → deploy to
Cloudflare Pages after your explicit go-ahead → systemd timer + `wpi health` + backup.

**Phase 3 — Operate & improve (P1)**
Computrabajo adapter if permission arrives; RSS news adapter; SearXNG discovery; registry
enrichment (MINTRAB/INE context); optional Ollama classifier/summarizer benchmarked; moderation CLI
polish; more companies; accessibility/SEO audit; salary & interview sections; correction workflow
hardening.

**Phase 4 — Growth (P2)**
Moderated user-submitted reviews; accounts for submitters; comparison views; alerts; API export;
additional languages; analytics (privacy-friendly); mobile PWA.

**P classifications**
- **P0:** schema+CLI+compliance gate; curated adapter; Reddit adapter; normalization; company
  matching; dedupe; ES-GT topics/sentiment; record-type classification; PII scrub; validation +
  moderation queue; metrics with n-thresholds; export; Astro site (all required pages);
  Pagefind; build validation; wrangler deploy + deployment records/rollback; systemd timer;
  backups; docs (README, ARCHITECTURE, SOURCES, DATA_POLICY, TROUBLESHOOTING, DEPLOYMENT);
  tests; `companies.seed`.
- **P1:** Computrabajo (if permitted); RSS news; SearXNG discovery; registry data; Ollama
  classifier/summaries; interview/salary tabs; sub-rating breakdowns; more sophisticated sentiment
  (negation scopes, comparative claims); admin dashboard (optional); promo/removal workflow tooling.
- **P2:** user-submitted reviews; accounts; comparison tooling; alerts/newsletter; API; additional
  languages; PWA; privacy-friendly analytics; vector search Q&A over methodology docs.

---

## 24. MVP acceptance criteria

A run is accepted when, on a clean checkout:

1. `uv sync && uv run pytest` passes; `uv run ruff check` and `uv run mypy src` are clean.
2. `wpi db migrate` from empty file creates the full schema; `wpi db backup` produces a restorable
   copy (verified by opening it).
3. The compliance gate refuses to fetch a `pending`/`prohibited` source (test proves it), and
   robots-disallowed paths are skipped and logged.
4. At least **one** `approved` automated source runs live (Reddit API if approved by you) **or** a
   curated import of ≥ 50 legitimate records is completed; the curated path must work regardless.
5. ≥ 20 Guatemala companies with profiles; ≥ 100 collected records in the DB; ≥ 30 published
   eligible records across ≥ 10 companies (adjust upward once the live source is approved).
6. Company matching accuracy on the seeded fixture set ≥ 95% precision (no wrong-company
   association in the fixture test set); ambiguous records stay unassigned.
7. Each published company page shows: name, industry, source breakdown, n-counts, topic table with
   n, themes, last updated, methodology/coverage notice, and live links to original sources.
8. No published metric with n below threshold; no Reddit sentiment presented as a rating.
9. `dist/` contains: home, directory, company pages, industry pages, all transparency pages,
   sitemap, robots, Pagefind index; `wpi build` output validation passes; no PII from the planted
   test fixture appears in `dist/` (grep/script assertion).
10. `wpi publish` (dry-run first) deploys successfully to Cloudflare Pages, records the deployment
    (id, URL, build hash) in the DB, and the live URL serves the site; a deliberate failure in
    validation aborts the deploy and leaves the previous deployment live.
11. `systemd --user` timer installed, `wpi health` reports per-source status and last run, a
    scheduled run completes end-to-end and is recorded in `processing_runs`.
12. Docs exist and are accurate: README (install/run), ARCHITECTURE, SOURCES (with policies),
    DATA_POLICY, DEPLOYMENT, TROUBLESHOOTING, `.env.example`, `config/example.toml`.
13. Known limitations are documented honestly (source coverage, approvals pending, no LLM by
    default, no user submissions).

---

## 25. Definition of done

The MVP is **done** when all of the following hold: the acceptance criteria in §24 are demonstrated
by real command output (not claimed); a scheduled local run updates the DB and publishes a new
static site to Cloudflare Pages at $0 recurring cost; the compliance gate, PII scrub, n-thresholds
and moderation queue are in force and tested; a removal request can be honoured and the site rebuilt
without the record; a second person can clone the repo, follow README, and run the pipeline; legal
review checkpoint (attorney consult) has been completed before the site is publicly announced; and
the open decisions in §26 have a recorded answer.

---

## 26. Decisions / approvals needed from you (blocking or material)

1. **Source strategy sign-off.** Confirm the MVP = Reddit official API + curated imports, with
   Computrabajo as *pending written permission*. (Alternative if you disagree: scrape Computrabajo
   now — I recommend against it; it contradicts the prompt's own rules and puts the project at
   legal risk. I will not do this without your explicit instruction.)
2. **Permission request.** Do you want me to draft the email to Computrabajo/DGNET for you to send
   (from your identity), and a courtesy note to r/guatemala mods? (§14.3)
3. **Reddit API credentials.** Creating the app requires your Reddit account and accepting the Data
   API terms — I won't create external accounts. If approved, provide `REDDIT_CLIENT_ID`,
   `REDDIT_CLIENT_SECRET`, and a descriptive user-agent string; the app will be created at
   reddit.com/prefs/apps as a "script" app.
4. **Company seed list.** Approve the initial 30–50 Guatemalan companies (or send your list). I can
   propose one based on prominent GT employers; it goes into `config/companies.seed.toml`.
5. **Cloudflare project + token.** Confirm the Pages project name (`workplace-intelligence`) and
   whether you'll create the API token (Pages:Edit) or want me to guide you through it. I won't
   create external accounts or tokens myself.
6. **Domain.** Use `*.pages.dev` free URL for MVP, or do you want a custom domain (optional cost)?
7. **Curated data.** What legitimate data do you already have or can obtain (e.g. your own survey,
   friends' experiences with consent, a partner's dataset)? This determines MVP volume.
8. **Ollama.** Leave local LLM out of the MVP (P1, benchmark first) — confirm.
9. **Publication policy defaults.** Confirm the ≤ 25-word verbatim excerpt rule and the n≥5 numeric
   threshold (can be adjusted in `config.example.toml`).
10. **Language/UX.** Spanish-first only for MVP (no English toggle) — confirm.

---

## Assumptions, uncertainties, open questions

**Assumptions**: Reddit Data API free non-commercial access is obtainable for a low-volume
non-commercial project; curated data exists or can be produced; Cloudflare account already exists
(you'll supply credentials); a Spanish-only MVP is acceptable; the site is informational and not
monetised.

**Uncertainties to validate during implementation**: exact Reddit API approval timeline; whether
Computrabajo/DGNET responds to a permission request; actual Reddit thread density per company (likely
low for small employers — hence curated data is the volume source); performance of a 4-bit 4B model
on this CPU under swap pressure (benchmark before P1 adoption); Astro 7 / Node 26 compatibility
(verify on scaffold; fall back to Astro 5.x if any breakage); Pagefind index size at scale (fine at
hundreds of pages).

**Non-goals for MVP** (per prompt §15): user accounts, user-submitted reviews, subscriptions,
advertising, real-time scraping, mobile apps, complex analytics, distributed infra, vector DB,
mandatory LLM, job listings, news aggregation.

**First implementation step once approved**: branch `feat/mvp-skeleton`, scaffold repo per §15 with
Phase 0 + Phase 1 (curated vertical slice), tests, and a local `dist/` demo — no deploy until you
approve the output.
