# MVP Implementation Spec (Phase 0 + Phase 1 vertical slice)

Source of truth for architecture: `PLAN.md`. This file pins down the exact code for the MVP.
Follow it literally where names/signatures are given. Work chunk by chunk as instructed.

Environment facts already verified on this machine (do not re-probe):
- `uv 0.12.13`, Python 3.12 venv works: `uv venv --python 3.12 .venv && uv sync`. `scrapling==0.5.4`,
  `pydantic 2.14.4`, `rapidfuzz 4.0.1` install fine.
- Node 26.8.1, pnpm 12.15.0, npm 12.0.2. npm registry reachable.
- `sqlite3` 3.53.4 CLI; SQLite in Python 3.12 supports `RETURNING`.
- No Ollama. `wrangler` not installed globally (deployment is out of scope for now).

## 0. Repo layout (target)

```text
pyproject.toml
uv.lock
.env.example
.gitignore
config/
  example.toml
  sources.toml
  topics.es-gt.yaml
  companies.seed.toml
migrations/0001_init.sql
src/wpi/
  __init__.py  config.py  logging.py  db.py  models.py  compliance.py
  cli.py
  discover/__init__.py  base.py  registry.py
  adapters/__init__.py  base.py  curated_import.py  reddit_api.py
  extract/__init__.py  dates_es.py
  nlp/__init__.py  topics.py  sentiment.py  record_type.py  pii.py  llm.py
  resolve.py  dedupe.py  validate.py  metrics.py  export.py  build.py  deploy.py
  pipeline.py
site/                      # Astro project (chunk C6)
tests/…                    # fixtures + one test file per module
README.md ARCHITECTURE.md SOURCES.md DATA_POLICY.md ROADMAP.md DEPLOYMENT.md TROUBLESHOOTING.md
IMPLEMENTATION_CHECKLIST.md
```

## 1. pyproject.toml

- `[project] name = "workplace-intelligence"`, `version = "0.1.0"`, `requires-python = ">=3.12,<3.13"`.
- dependencies: `scrapling[fetchers]>=0.5.4`, `pydantic>=2.10`, `rapidfuzz>=3.9`, `click>=8.1`,
  `pyyaml>=6.0`. (Do NOT add httpx, requests, pandas, SQLAlchemy, or LLM SDKs.)
- `[project.scripts] wpi = "wpi.cli:main"`.
- `[dependency-groups] dev = ["pytest>=8", "ruff>=0.6", "mypy>=1.11", "types-PyYAML"]`.
- `[tool.ruff] line-length = 100`, `[tool.ruff.lint] select = ["E","F","I","W"]`.
- `[tool.mypy] python_version="3.12"`, `warn_unused_ignores=true`, `ignore_missing_imports=true`.
- `[tool.pytest.ini_options] testpaths=["tests"]`, `addopts="-q"`.
- `[build-system] requires=["hatchling"]`, `build-backend="hatchling.build"`,
  `[tool.hatch.build.targets.wheel] packages=["src/wpi"]`.

`.gitignore`: `data/`, `backups/`, `.venv/`, `dist/`, `site/dist/`, `site/node_modules/`,
`site/.astro/`, `.env`, `wpi.env`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`,
`releases/`, `*.sqlite3*`, `*.log`.

## 2. Config (`src/wpi/config.py`)

Use `tomllib` (stdlib) + `os.environ`. No pydantic-settings.

```python
@dataclass(frozen=True)
class Thresholds:
    min_n_rating: int = 5
    min_n_topic: int = 3
    min_n_ranking: int = 10
    max_excerpt_words: int = 25

@dataclass(frozen=True)
class LlmConfig:
    provider: str = "null"        # "null" | "opencode"
    model: str = "opencode/deepseek-v4.1-flash-free"
    timeout_s: int = 120

@dataclass(frozen=True)
class Settings:
    root: Path
    db_path: Path
    data_dir: Path
    backups_dir: Path
    exports_dir: Path         # <root>/site/src/content/generated  (or dist/data; see C4)
    config_dir: Path
    thresholds: Thresholds
    llm: LlmConfig
    user_agent: str = "workplace-intelligence-gt/0.1 (+https://github.com/kevintech/workplace-intelligence; polite crawler)"
    timezone: str = "America/Guatemala"
    algorithm_version: str = "topics-v1"
    policy_version: str = "policy-v1"
    reddit_client_id: str | None = None   # env WPI_REDDIT_CLIENT_ID
    reddit_client_secret: str | None = None

def load_settings(root: Path | None = None, config_file: Path | None = None) -> Settings
```

- `load_settings` resolves root from arg, else env `WPI_ROOT`, else current working directory.
- Reads `<root>/config/config.toml` if it exists (copy of `config/example.toml`), else defaults.
- `config/example.toml` documents every field with comments (db path, thresholds, llm provider,
  user_agent). `WPI_DB_PATH` env overrides db path.

## 3. Database (`src/wpi/db.py`, `migrations/0001_init.sql`)

`db.py` API:

```python
def connect(db_path: Path | str) -> sqlite3.Connection  # Row factory, WAL, foreign_keys ON
def apply_migrations(conn: sqlite3.Connection, migrations_dir: Path) -> list[int]
    # applies migrations/NNNN_*.sql in order, skips those already in schema_migrations, tracked by PRAGMA user_version
def current_version(conn) -> int
def backup_db(conn: sqlite3.Connection, backups_dir: Path) -> Path  # sqlite3 .backup via conn.backup(); name wpi-YYYYMMDD-HHMMSS.sqlite3
def prune_backups(backups_dir: Path, keep_daily: int = 14) -> list[Path]
```

`migrations/0001_init.sql` creates (SQLite types; all timestamps TEXT ISO-8601 UTC):

- `schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)`
- `companies(id INTEGER PK, slug TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL, legal_name TEXT,
  industry TEXT NOT NULL DEFAULT 'otros', hq_department TEXT, website TEXT,
  status TEXT NOT NULL DEFAULT 'pending_review' CHECK(status IN ('approved','pending_review','rejected','merged')),
  merged_into INTEGER REFERENCES companies(id), created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
- `company_aliases(id INTEGER PK, company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  alias TEXT NOT NULL, normalized_alias TEXT NOT NULL UNIQUE, alias_type TEXT NOT NULL DEFAULT 'commercial'
  CHECK(alias_type IN ('commercial','legal','abbreviation','misspelling','subsidiary','social_handle')))`
- `sources(id INTEGER PK, key TEXT UNIQUE NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL
  CHECK(kind IN ('job_board','social','news_feed','curated','registry')),
  base_url TEXT, adapter TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)`
- `source_policies(source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('approved','pending','prohibited','blocked')),
  robots_url TEXT, robots_status TEXT, tos_url TEXT, tos_verdict TEXT,
  collection_basis TEXT, reuse_basis TEXT, max_rps REAL NOT NULL DEFAULT 0.5,
  auto_approve_eligible INTEGER NOT NULL DEFAULT 1,
  reviewed_by TEXT, reviewed_at TEXT, expires_at TEXT, notes TEXT,
  blocked_until TEXT, updated_at TEXT NOT NULL)`
- `discovered_urls(id INTEGER PK, source_id INTEGER NOT NULL REFERENCES sources(id),
  url TEXT NOT NULL, canonical_url TEXT NOT NULL UNIQUE, query TEXT, company_id INTEGER REFERENCES companies(id),
  status TEXT NOT NULL DEFAULT 'new' CHECK(status IN ('new','queued','fetched','skipped','blocked','dead')),
  discovered_at TEXT NOT NULL, etag TEXT, last_modified TEXT, next_crawl_at TEXT)`
- `crawl_jobs(id INTEGER PK, run_id INTEGER, source_id INTEGER REFERENCES sources(id),
  started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL DEFAULT 'running',
  urls_seen INTEGER DEFAULT 0, urls_fetched INTEGER DEFAULT 0, items_extracted INTEGER DEFAULT 0,
  error_count INTEGER DEFAULT 0, error_summary TEXT)`
- `raw_documents(id INTEGER PK, url_id INTEGER REFERENCES discovered_urls(id), source_id INTEGER REFERENCES sources(id),
  content_sha256 TEXT NOT NULL UNIQUE, fetched_at TEXT NOT NULL, content_type TEXT, body_text TEXT,
  html_path TEXT, http_status INTEGER, is_private INTEGER NOT NULL DEFAULT 1)`
- `records(id INTEGER PK, source_id INTEGER NOT NULL REFERENCES sources(id),
  source_record_id TEXT, url TEXT, raw_document_id INTEGER REFERENCES raw_documents(id),
  record_type TEXT NOT NULL DEFAULT 'unclear' CHECK(record_type IN
    ('employee_review','former_employee_review','social_discussion','news_article','job_ad',
     'customer_complaint','interview_experience','salary_report','other','unclear')),
  company_id INTEGER REFERENCES companies(id), company_match_confidence REAL,
  company_hint TEXT, guatemala_evidence TEXT, country_code TEXT DEFAULT 'GT', department TEXT,
  employment_status TEXT, job_title TEXT, source_rating REAL, rating_scale TEXT, normalized_rating REAL,
  published_at TEXT, collected_at TEXT NOT NULL, title TEXT, body TEXT NOT NULL, pros TEXT, cons TEXT,
  recommends INTEGER, body_sha256 TEXT NOT NULL, simhash TEXT, language TEXT DEFAULT 'es',
  relevance_score REAL, sentiment REAL, topics_json TEXT,
  processing_status TEXT NOT NULL DEFAULT 'extracted' CHECK(processing_status IN
    ('extracted','normalized','classified','validated','quarantined','rejected','approved','published','removed')),
  publication_eligible INTEGER NOT NULL DEFAULT 0,
  consent_basis TEXT, provenance TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(source_id, source_record_id))`
- `record_topics(id INTEGER PK, record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
  topic TEXT NOT NULL, sentiment REAL, confidence REAL, matched_terms TEXT, UNIQUE(record_id, topic))`
- `company_metrics(id INTEGER PK, company_id INTEGER NOT NULL REFERENCES companies(id),
  metric_key TEXT NOT NULL, value REAL, n INTEGER NOT NULL DEFAULT 0, source_breakdown TEXT,
  computed_at TEXT NOT NULL, algorithm_version TEXT NOT NULL)`
- `moderation_queue(id INTEGER PK, record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
  reason TEXT NOT NULL, severity TEXT NOT NULL DEFAULT 'normal',
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','approved','rejected','needs_info')),
  created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, decision_note TEXT)`
- `publication_records(id INTEGER PK, record_id INTEGER NOT NULL REFERENCES records(id),
  company_id INTEGER NOT NULL REFERENCES companies(id), public_payload TEXT NOT NULL,
  excerpt_text TEXT, excerpt_len INTEGER, policy_version TEXT NOT NULL, approved_by TEXT,
  approved_at TEXT, version INTEGER NOT NULL DEFAULT 1, withdrawn_at TEXT, withdrawal_reason TEXT,
  UNIQUE(record_id))`
- `corrections(id INTEGER PK, target_type TEXT NOT NULL, target_id INTEGER, requester_contact TEXT,
  request_text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
  resolved_at TEXT, resolution_note TEXT)`
- `processing_runs(id INTEGER PK, stage TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT NOT NULL DEFAULT 'running', stats TEXT, error TEXT)`
- `deployments(id INTEGER PK, build_id TEXT, deployed_at TEXT, provider TEXT DEFAULT 'cloudflare-pages',
  deployment_url TEXT, status TEXT NOT NULL, notes TEXT)`

Indexes: `records(company_id, publication_eligible)`, `records(source_id, published_at)`,
`records(body_sha256)`, `records(processing_status)`, `company_aliases(normalized_alias)`,
`discovered_urls(status, next_crawl_at)`, `record_topics(topic, record_id)`,
`publication_records(company_id)`.

Seed `sources` + `source_policies` in the migration by key:
- `curated` (kind `curated`, adapter `curated_import`, enabled 1, policy `approved`,
  collection_basis `"User-provided data with documented consent_basis per row"`,
  reuse_basis `"Rights held by project owner (consent_basis recorded per record)"`).
- `reddit_guatemala` (kind `social`, adapter `reddit_api`, enabled 0, policy `pending`,
  robots_url `https://www.reddit.com/robots.txt`, tos_url `https://www.reddit.com/policies/user-agreement`,
  collection_basis `"Official Reddit Data API (OAuth), non-commercial, 100 QPM"`,
  reuse_basis `"Reddit Data API terms: attribution + deletion handling"`, notes `"API access via official API only; HTML scraping prohibited by robots.txt"`).
- `computrabajo_gt` (kind `job_board`, adapter `computrabajo`, enabled 0, policy `prohibited`,
  robots_url `https://gt.computrabajo.com/robots.txt`, tos_url `https://gt.computrabajo.com/avisolegal/`,
  tos_verdict `"ToS prohibits robot/crawler copying, scraping and reproduction; robots.txt allows /empresas/ paths"`,
  collection_basis `"None — blocked pending written permission"`, reuse_basis `"None"`,
  notes `"Do not enable without written permission from DGNET/Computrabajo"`).

## 4. Models (`src/wpi/models.py`, Pydantic v2)

```python
class NormalizedRecord(BaseModel):
    source_key: str
    source_record_id: str
    url: str | None = None
    title: str | None = None
    body: str
    pros: str | None = None
    cons: str | None = None
    rating: float | None = None
    rating_scale: str | None = None           # e.g. "1-5"
    published_at: str | None = None           # ISO date or date-string normalized later
    department: str | None = None
    job_title: str | None = None
    employment_status: str | None = None      # "current" | "former" | "unknown" | None
    recommends: bool | None = None
    company_hint: str | None = None
    country_code: str = "GT"
    language: str = "es"
    record_type_hint: str | None = None
    consent_basis: str | None = None          # required for curated source
    provenance: str | None = None             # required for curated source
    collected_at: str | None = None
    raw_meta: dict[str, Any] = Field(default_factory=dict)

class TopicHit(BaseModel):
    topic: str
    matched_terms: list[str]
    confidence: float
    sentiment: float | None = None

class ValidationResult(BaseModel):
    eligible: bool
    reasons: list[str] = []
    quarantine_reasons: list[str] = []

class PublicExcerpt(BaseModel):
    text: str
    word_count: int
    source_key: str
    url: str | None
    published_at: str | None
    record_type: str

class PublicSourceBreakdown(BaseModel):
    source_key: str
    count: int

class PublicTopic(BaseModel):
    topic: str
    n: int
    sentiment: float | None
    positive_n: int
    negative_n: int

class PublicCompanyPayload(BaseModel):
    slug: str
    display_name: str
    legal_name: str | None
    aliases: list[str]
    industry: str
    hq_department: str | None
    updated_at: str
    record_count: int
    published_count: int
    source_breakdown: list[PublicSourceBreakdown]
    topics: list[PublicTopic]
    themes: dict[str, list[str]]          # {"positive": [...], "negative": [...]}
    excerpts: list[PublicExcerpt]
    ratings: dict[str, Any]               # {} if below threshold; else {"by_source": [...], "n": int}
    methodology_version: str
    policy_version: str
```

All exported payloads must validate against `PublicCompanyPayload` before writing.

## 5. Compliance (`src/wpi/compliance.py`)

```python
@dataclass(frozen=True)
class PolicyDecision:
    source_key: str
    allowed: bool
    status: str
    reason: str

def get_policy(conn, source_key) -> sqlite3.Row | None
def decide(conn, source_key) -> PolicyDecision
    # allowed only if sources.enabled=1 AND source_policies.status='approved'
    #   AND (expires_at is None or expires_at > now) AND (blocked_until is None or < now)
def assert_allowed(conn, source_key) -> None  # raises SourceNotAllowed(reason)
def set_policy_status(conn, source_key, status, *, reviewer, note=None, now=None) -> None
def record_robots(conn, source_key, robots_txt: str, path: str) -> bool
    # urllib.robotparser.RobotFileParser().parse(robots_txt.splitlines()); returns can_fetch(user_agent, path)
    # stores "robots_status" = "allowed"|"disallowed"
def mark_blocked(conn, source_key, *, reason, days=7) -> None  # status='blocked', blocked_until=now+days
```

`class SourceNotAllowed(RuntimeError)`.

Tests: approving a `pending` source via `set_policy_status` flips `decide` to allowed; expired policy
denies; `computrabajo_gt` is prohibited out of the box and `assert_allowed` raises; robots
allow/disallow parsing works with a small sample robots text.

## 6. Adapters

`src/wpi/adapters/base.py`:

```python
class SourceAdapter(Protocol):
    key: str
    def import_records(self, conn: sqlite3.Connection, inbox_dir: Path, settings: Settings) -> ImportResult: ...
```

`ImportResult` dataclass: `source_key`, `seen: int`, `imported: int`, `rejected: int`, `errors: list[str]`.

`src/wpi/adapters/curated_import.py`:
- `class CuratedImportAdapter` with `key = "curated"`.
- Scans `<data_dir>/imports/*.csv` and `*.json`. CSV columns (header required): `body` required;
  optional: `source_record_id, url, title, pros, cons, rating, rating_scale, published_at, department,
  job_title, employment_status, recommends, company_hint, record_type_hint, consent_basis, provenance`.
  JSON: list of objects with the same keys.
- **Consent gate**: rows without non-empty `consent_basis` AND `provenance` are rejected (`rejected += 1`,
  error recorded `"missing consent_basis/provenance"`). This is how the platform only ingests
  legitimately obtained data.
- `source_record_id` defaults to `sha256(body)[:16]` when absent. `collected_at` defaults to now UTC.
- Inserts into `records` with `processing_status='extracted'`, `publication_eligible=0`,
  `body_sha256=sha256(normalize_text(body))`. `INSERT ... ON CONFLICT(source_id, source_record_id) DO NOTHING`.
- Returns `ImportResult`. Uses `NormalizedRecord` for validation.

`src/wpi/adapters/reddit_api.py` (skeleton, offline-testable):
- `key = "reddit_guatemala"`, `subreddit = "guatemala"`.
- `class RedditClient`: `__init__(client_id, client_secret, user_agent)`; `get_token()` POST
  `https://www.reddit.com/api/v1/access_token` (basic auth, `grant_type=client_credentials`) using
  stdlib `urllib`; `search(subreddit, query, limit=25)` GET
  `https://oauth.reddit.com/r/{subreddit}/search?q=...&restrict_sr=1&sort=new&limit=25` with
  `Authorization: bearer`. Include a `_request` that enforces a 1.0 s min interval and raises
  `RedditNotConfigured` if credentials missing. Never called at import/test time.
- Pure function `parse_listing(payload: dict) -> list[NormalizedRecord]` (module-level, no network):
  maps a Reddit listing JSON to `NormalizedRecord` (body = selftext or title, title, url =
  permalink prefixed with `https://www.reddit.com`, published_at from created_utc, record_type_hint
  `"social_discussion"`, source_record_id = id, raw_meta {author_flair, score, num_comments, subreddit}).
  Skips stickied/deleted bodies; strips `[removed]`/`[deleted]`.
- Tests: `parse_listing` on `tests/fixtures/reddit_listing.json` produces expected records;
  `RedditClient` construction without creds raises `RedditNotConfigured`.

## 7. Extraction (`src/wpi/extract/dates_es.py`)

```python
def normalize_text(text: str) -> str   # unicode NFKC, collapse whitespace, strip zero-width, trim; lowercase option separate
def parse_spanish_date(text: str | None, *, ref: datetime | None = None) -> str | None
```
Handles: ISO (`2026-12-01`, `2026-12-01T10:00:00Z`), `"diciembre, 2026"` / `"diciembre 2026"`,
`"3 de enero de 2025"`, `"15 ene 2025"`, `"hace 2 días"`, `"hace una semana"`, `"hoy"`, `"ayer"`.
Returns ISO date `YYYY-MM-DD`. Spanish months with/without accents (`setiembre` variant too).
Unknown → `None` (never raises).

## 8. Local intelligence (`src/wpi/nlp/`)

`config/topics.es-gt.yaml`: mapping `topic -> {terms: [...], sensitive: false}`. Required topics with
Spanish terms (lowercase, accent-insensitive matching is handled in code):
`salario` (salario, sueldo, salario base, pago quincenal), `bonificaciones` (bonificación, incentivo,
bono, bonos), `comisiones` (comisión, comisiones, comisionista), `bono_14` (bono 14, bono catorce),
`aguinaldo` (aguinaldo), `igss` (igss), `prestaciones` (prestaciones, prestaciones laborales,
prestaciones de ley), `liquidacion` (liquidación, finiquito, prestaciones e indemnización),
`horas_extras` (horas extras, hora extra, tiempo extra), `horarios` (horario, jornada, horario de
trabajo, 8 horas, 12 horas), `turnos` (turno, turnos, turno rotativo, noche), `ambiente_laboral`
(ambiente laboral, clima laboral, ambiente de trabajo, buen ambiente, mal ambiente), `jefaturas`
(jefatura, jefe, jefa, gerente, gerencia, dirección), `supervisores` (supervisor, supervisora,
supervisión), `ascensos` (ascenso, ascensos, oportunidad de crecimiento, oportunidades de carrera,
crecimiento profesional), `capacitacion` (capacitación, capacitaciones, entrenamiento, training),
`despidos` (despido, despidos, despidieron, renuncia, rotación), `contratacion` (contratación,
contrataron, proceso de selección, entrevista, pruebas), `trabajo_remoto` (trabajo remoto, remoto,
teletrabajo, home office, híbrido, hibrido), `acoso_laboral` (acoso laboral, acoso sexual,
hostigamiento, discriminación, maltrato, focos rojos — marked `sensitive: true`),
`beneficios` (beneficios, seguro médico, seguro de vida, vales, comedor, transporte, gym, parqueo).

`topics.py`:
```python
@dataclass(frozen=True)
class TopicConfig: name: str; terms: tuple[str, ...]; sensitive: bool
def load_topic_config(path: Path) -> list[TopicConfig]
def classify_topics(text: str, config: list[TopicConfig]) -> list[TopicHit]
```
Matching: accent-insensitive, case-insensitive, word-boundary regex (`\b`), multi-word terms
prioritised; confidence = 0.6 + 0.1 * (extra distinct terms matched - 1), capped at 0.95.
Empty/blank text → [].

`sentiment.py`:
```python
POSITIVE_TERMS: dict[str, float]  # ~60 Spanish positive words (bueno, excelente, recomendable, agradable, justo, puntual, aprendí, crecimiento, estable, flexible, respetuoso, …)
NEGATIVE_TERMS: dict[str, float]  # ~60 Spanish negative words (malo, pésimo, explotación, abuso, estrés, burnout, rotación, injusto, retraso, sucio, inseguro, acoso, discriminación, favoritismo, …)
NEGATIONS = {"no","nunca","jamás","tampoco","ni","sin"}
INTENSIFIERS = {"muy":1.5,"súper":1.6,"bastante":1.3,"demasiado":1.5,"poco":0.6}
def score_sentiment(text: str) -> float            # [-1, 1]; 0.0 if no terms
def sentence_sentiment(text: str, term: str) -> float  # sentiment of the sentence containing term, fallback whole text
```
Negation: flip sign of the term polarity when a negation token appears within the 3 tokens before the
term. Normalise by `1 + log(1 + hits)` then clamp to [-1, 1]. Deterministic, no external deps.

`record_type.py`:
```python
def classify_record_type(text: str, *, hint: str | None = None, source_kind: str | None = None,
                         job_title: str | None = None, employment_status: str | None = None) -> str
```
Rule order: explicit valid `hint` wins; source_kind `social` → `social_discussion`; regex for
first-person work experience (`trabaj[eé]|labor[eé]|colabor[eé]|mi experiencia|renunci[eé]|me despidieron|fui empleado`)
+ `employment_status == "former"` → `former_employee_review`; same without former → `employee_review`;
customer complaint (`compr[eé]|me atendieron|servicio al cliente.*mal|queja`) → `customer_complaint`;
job ad (`buscamos|contratamos|se solicita|vacante|salario a convenir|envía tu cv|postulate`) → `job_ad`;
news (`según|declaró|informó|fuente|redacción|periódico`) → `news_article`; else `unclear`.

`pii.py`:
```python
@dataclass(frozen=True)
class PiiFinding: kind: str; value: str; start: int; end: int
def scrub_pii(text: str) -> tuple[str, list[PiiFinding]]
```
Kinds: `email`, `phone` (GT `+502`/`502` + 8 digits, or 8 digits with spaces/dashes `1234-5678`),
`handle` (`@\w{3,}` not preceded by a word char), `url`, `nit_or_dpi` (pattern `\d{5,12}-?\d?`,
inside context words NIT/DPI/CUI), `name_intro` — a capitalized 2–3 word name directly after
`me llamo|soy|mi nombre es|hablé con|mi jefe|mi gerente|mi supervisor`. Replace with placeholder
`[EMAIL]`, `[TELÉFONO]`, `[USUARIO]`, `[URL]`, `[ID]`, `[NOMBRE]`. Also return findings.

`llm.py`:
```python
class LlmProvider(Protocol):
    name: str
    def complete_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any] | None: ...
class NullLlm: ...  # returns None always
def get_llm(settings: Settings) -> LlmProvider
```
`get_llm` returns `NullLlm()` for provider `"null"`; for `"opencode"` returns an
`OpenCodeLlm` that shells out to `opencode run --model <model> --format json -- <prompt>` with a
`<untrusted_text>`-delimited payload and a strict "respond only with JSON matching schema" instruction,
subprocess timeout, and returns `None` on any failure/parse error. Never used by default; no tests
require the binary; tests only assert `get_llm` returns `NullLlm` for default config.

## 9. Entity resolution (`src/wpi/resolve.py`)

```python
def normalize_company_name(name: str) -> str
   # NFKD accent strip, lower, remove punctuation, strip legal suffixes/sociedad tokens:
   # sa, s a, s a de c v, sociedad anonima, s de r l, limitada, ltda, de c v, corp, inc, llc, guatemala
   # collapse spaces, trim
def resolve_company(conn, hint: str | None, text: str, *, threshold: float = 90.0)
    -> tuple[int | None, float, str | None]
```
Steps: (1) exact `normalized_alias` match → (id, 1.0, "exact_alias"); (2) `display_name`/`legal_name`
normalized exact; (3) RapidFuzz `token_sort_ratio` over all approved companies' aliases+names; accept
best ≥ threshold only if unique within 5 points; (4) Guatemala evidence check: text or hint or
department must contain a GT signal — one of the 22 department names (`guatemala, alta verapaz, baja
verapaz, chimaltenango, chiquimula, el progreso, escuintla, huehuetenango, izabal, jalapa, jutiapa,
petén, quetzaltenango, quiché, retalhuleu, sacatepéquez, san marcos, santa rosa, sololá,
suchitepéquez, totonicapán, zacapa`), `guatemala`, `gt`, `+502`, `q` currency, or a `.gt` URL. If no
evidence → confidence 0.0 and (None, 0.0, "no_guatemala_evidence"). Ambiguity (two candidates within
5 points) → (None, best_score/100, "ambiguous").

`registry.py` (in `discover/`):
```python
QUERY_TEMPLATES: list[str]  # ["\"{name}\" Guatemala opiniones empleados", "\"{name}\" experiencia laboral", "\"{name}\" ambiente laboral Guatemala", "\"{name}\" salarios prestaciones", "\"{name}\" trabajar Guatemala opiniones", "\"{name}\" horas extras", "site:reddit.com/r/guatemala \"{name}\""]
def build_queries(name: str) -> list[str]
def extract_company_candidates(text: str) -> list[str]  # capitalized sequences + S.A./Sociedad Anónima/de C.V. heuristics for P1
```
`discover/base.py`: `class SearchProvider(Protocol): name: str; def search(self, query: str, limit: int = 10) -> list[SearchResult]` and `@dataclass SearchResult(url, title, snippet, provider)`.

## 10. Dedupe (`src/wpi/dedupe.py`)

```python
def simhash64(text: str) -> int          # shingle 3-grams of lowercase normalized tokens, 64-bit
def hamming(a: int, b: int) -> int
def find_near_duplicates(conn, *, max_hamming: int = 3) -> list[tuple[int, int]]
    # returns (keep_id, duplicate_id) pairs among records of the same company_id and record_type
    # also uses rapidfuzz token_set_ratio >= 92 for bodies < 500 chars
def mark_duplicates(conn, pairs: list[tuple[int, int]]) -> int   # sets duplicate processing_status='rejected', logs reason
```

## 11. Validation (`src/wpi/validate.py`)

```python
SENSITIVE_PATTERNS: list[str]   # acoso (sexual|laboral)?, hostigamiento, discriminación, amenaza,
                                # soborno, fraude, agresión, violación, "me despidieron por", robo,
                                # "falsific", "lavado de dinero", "muerte", "suicidio"
NEGATIVE_RECORD_TYPES = {"customer_complaint", "job_ad", "unclear", "news_article"}

def evaluate_record(conn, record_id: int) -> ValidationResult
def apply_validation(conn, *, source_key: str | None = None) -> dict[str, int]
    # for each record in ('extracted','normalized','classified'):
    #   scrub PII from body/title/pros/cons (update text), detect sensitive -> quarantine
    #   eligible only if: company_id not null, record_type not in NEGATIVE_RECORD_TYPES,
    #     guatemala_evidence not null, body length >= 40 chars, no PII findings,
    #     consent_basis present (curated), source policy auto_approve_eligible=1
    #   sets processing_status: eligible & auto_approve -> 'approved' (and insert publication_records);
    #     sensitive -> 'quarantined' + moderation_queue row (reason);
    #     else -> 'validated' with publication_eligible=0
```
Note: the sensitive check runs first; quarantine always wins. `publication_records.public_payload`
is written at export time; at approval time insert row with `public_payload='{}'`.

## 12. Metrics (`src/wpi/metrics.py`)

```python
def compute_company_metrics(conn, company_id: int, *, algorithm_version: str, thresholds: Thresholds) -> dict[str, float]
```
For approved/published records of the company:
- `record_count` (n), `published_count` (n).
- `topic.<name>` = frequency share (n=number of records mentioning topic, value = count).
- `sentiment.<name>` = mean topic sentiment, only stored if n >= thresholds.min_n_topic.
- `rating.mean` only if n >= thresholds.min_n_rating and source has numeric ratings; value normalized 0–5.
- `source.<key>.count`.
Rows written to `company_metrics` (delete-then-insert per company+algorithm_version).

## 13. Export (`src/wpi/export.py`)

```python
def export_public(conn, settings: Settings) -> dict[str, Any]
```
Outputs into `settings.exports_dir` (default `<root>/site/src/content/generated/`):
- `companies/<slug>.json` — `PublicCompanyPayload`, only for companies with `status='approved'` and
  `published_count > 0`.
- `companies.index.json` — list of `{slug, display_name, industry, hq_department, published_count,
  topics: [top 5 topic names], updated_at}` for directory/filter/search.
- `industries.json` — `{industry: count}` + list of `{slug, name, count, companies: [...]}`.
- `manifest.json` — `{build_id (sha256 of manifest content), generated_at, companies: n,
  published_records: n, total_records: n, sources: [...], methodology_version, policy_version}`.
- `sources.json` — for `/fuentes`: source key, name, kind, policy status, collection_basis,
  reuse_basis, latest record date.
Rules: only `processing_status='published'` records feed excerpts (max 5 per company, ≤
`thresholds.max_excerpt_words` words each, PII-scrubbed text only, no duplicates); companies with
only quarantined/unvalidated records produce no page; never read `raw_documents`. Clear the target
dir before writing to avoid stale pages.

## 14. Build + deploy + pipeline

`build.py`:
```python
def run_site_build(settings: Settings) -> dict[str, Any]   # subprocess: pnpm --dir site install(if needed) + pnpm --dir site build; then validate_dist
def validate_dist(dist_dir: Path) -> list[str]             # returns list of problems ([] == ok)
```
`validate_dist` checks: index.html exists, every `companies/<slug>.json` has a matching
`empresas/<slug>/index.html` (Astro static paths), no file > 25 MiB, file count < 20000, sitemap
exists, `pagefind/pagefind.js` exists, no `[EMAIL]`/`[TELÉFONO]`/`[USUARIO]` placeholders or `@`
handles from the export leak, no PII regex hits in `dist/**/*.html`/`*.json` (emails, `+502` 8-digit
phone).

`deploy.py`:
```python
def publish(settings: Settings, *, dry_run: bool = True) -> dict[str, Any]
```
Default `dry_run=True` → validates dist, records a `deployments` row with status `dry_run` and returns
`{"status":"dry_run","build_id":...,"problems":[...]}` without running wrangler. Real deploy only when
`dry_run=False` AND env `WPI_DEPLOY_ENABLED=1`: runs `npx wrangler pages deploy <dist> --project-name
workplace-intelligence --branch main`, records result. No secrets in code.

`pipeline.py`:
```python
def run_pipeline(settings: Settings, stages: list[str] | None = None) -> dict[str, Any]
```
Stages: `import`, `normalize`, `resolve`, `classify`, `dedupe`, `validate`, `metrics`, `export`.
Defaults to all. Each stage is idempotent and wrapped in a `processing_runs` row. `normalize`:
parse dates (`parse_spanish_date`), normalize ratings to 1–5 (if `rating` and `rating_scale` like
"1-5"/"1-10"), compute `simhash`, clean text, set status `normalized`. `resolve`: use
`company_hint` + body → `resolve_company`; set `company_id`, `company_match_confidence`,
`guatemala_evidence`; if no company → leave null (record stays, not eligible). `classify`: record_type
+ topics + sentiment → `record_topics` rows, `sentiment`, `topics_json`, `relevance_score` (0–1:
0.4 * type_weight + 0.3 * min(1, len(topics)/3) + 0.3 * (1 if guatemala evidence else 0)),
status `classified`.

## 15. CLI (`src/wpi/cli.py`, click)

`@click.group() def main()`. Global options: `--root PATH`, `--config PATH`, `--json` (json logs).
Commands:
- `wpi db migrate` / `wpi db backup` / `wpi db status`
- `wpi sources list` / `wpi sources approve KEY --reviewer NAME --note TEXT` /
  `wpi sources revoke KEY --reviewer NAME` / `wpi sources health`
- `wpi companies seed` (load `config/companies.seed.toml` into companies/aliases; idempotent) /
  `wpi companies list` / `wpi companies approve SLUG`
- `wpi import [--inbox PATH]` (run curated import; refuses if policy not approved)
- `wpi run [--stages import,normalize,resolve,classify,dedupe,validate,metrics,export]`
- `wpi records list [--company SLUG] [--status STATUS] [--limit N]`
- `wpi review [--list] [--approve ID] [--reject ID] [--note TEXT]` (moderation queue)
- `wpi export`
- `wpi build`
- `wpi publish [--dry-run/--no-dry-run]`
- `wpi health` (source policy status, last processing run per stage, record counts by status,
  moderation open count, db size)
- `wpi seed-demo` (optional: writes `data/imports/demo.csv` with clearly-labelled **synthetic**
  fixtures for local testing — mark every body with `[SINTÉTICO]` prefix so it can never be mistaken
  for real data; document that in README).

Exit codes: 0 ok, 1 user error, 2 refused by policy (compliance gate).

`config/companies.seed.toml`: at least 30 real Guatemalan employers in the format:
```toml
[[companies]]
slug = "banco-industrial"
display_name = "Banco Industrial"
legal_name = "Banco Industrial, S.A."
industry = "banca"
hq_department = "Guatemala"
aliases = ["Banco Industrial, S.A.", "BI", "Banco Industrial Guatemala"]
status = "approved"
```
Industries used (slugs): `banca`, `telecomunicaciones`, `bpo_call_centers`, `retail`,
`manufactura`, `logistica`, `tecnologia`, `alimentos_bebidas`, `seguros`, `energia`, `construccion`,
`salud`, `educacion`, `otros`. Include ~8 call centers/BPO (Teleperformance, Concentrix, IntouchCX,
Alorica, Foundever, Telus International, Ibex, Webhelp/Concentrix), banks (Banco Industrial, G&T
Continental, BAM, BAC Credomatic, Banrural, Banco Promerica, Banco de los Trabajadores), telecom
(Tigo Guatemala/Millicom, Claro Guatemala), retail (Walmart Guatemala, La Torre, Cemaco, PriceSmart),
alimentos (Cervecería Centro Americana, Alimentos Diana, Nestlé Guatemala, Pollo Campero), logística
(Cargo Expreso, Guatex, DHL Guatemala), tech (Galileo, Tigo Business, Navegia, Grupo Cerca),
aseguradoras (Seguros G&T, Aseguradora General), energía (Enel Guatemala/Energuate, DEOCSA/DEORSA),
manufactura (Cementos Progreso, Grupo Solid, Cervecería), etc. Set `status = "approved"` for all
seeded ones (they are curated by the project owner).

## 16. Site (`site/`, chunk C6)

Astro 7 + Tailwind (v4 via `@tailwindcss/vite`) + `@astrojs/sitemap` + Pagefind 1.6.
- `site/package.json` scripts: `dev`, `build` (`astro build && pagefind --site dist`), `preview`.
- Astro reads JSON from `src/content/generated/` via a small loader module `src/lib/data.ts`
  (plain `fs`/`import.meta.glob` — do NOT use Astro content collections if it complicates typing;
  a simple `import.meta.glob('../content/generated/**/*.json', { eager: true })` is fine and
  bundle-friendly; must build with zero generated files present).
- Pages (Spanish, `lang="es-GT"`, dark mode via `prefers-color-scheme` + toggle, responsive, a11y):
  `/` (search box with Pagefind UI or custom, latest companies, industry list, real manifest stats,
  methodology teaser), `/empresas` (directory with client-side text filter + industry filter +
  sort by count; data from `companies.index.json`), `/empresas/[slug]` (profile: name, industry,
  source breakdown, topic table with n and sentiment bar, themes, compensation/beneficios section
  from `beneficios`/`salario` topics, excerpts with source link and "no verificada" label, ratings
  block only when present, `last updated`, methodology notice, JSON-LD `Organization`),
  `/industrias` + `/industrias/[sector]`, `/metodologia`, `/fuentes`, `/privacidad`,
  `/limitaciones`, `/correcciones`, `/acerca`, `404.astro`.
- Honest empty state when no companies: "Aún no hay perfiles publicados" (no fabricated numbers).
- `public/robots.txt`, `_headers` with CSP + security headers, `public/CNAME` NOT created.
- `site/src/content/generated/` is gitignored (generated); add `.gitkeep`? Not needed; export
  creates it. Ensure `pnpm build` works with the folder absent or empty.
- Build output `site/dist` (Astro default).

## 17. Docs (chunk C7)

Write concise, accurate: `README.md` (what it is, install with uv, commands, curated CSV format,
demo data warning, no deploy), `ARCHITECTURE.md` (module map + data flow), `SOURCES.md` (matrix with
verified robots/ToS findings and the policy gate), `DATA_POLICY.md` (thresholds, excerpt rule,
quarantine, corrections), `ROADMAP.md` (P0/P1/P2, what is implemented vs pending),
`DEPLOYMENT.md` (Cloudflare Pages via wrangler direct upload, env vars, rollback, not executed yet),
`TROUBLESHOOTING.md`, `IMPLEMENTATION_CHECKLIST.md` (tick only what is actually done and tested),
`.env.example`, `config/example.toml`.

## 18. Tests (must exist and pass offline)

1. `test_dates_es.py` — ISO, "diciembre, 2026", "3 de enero de 2025", "hace 2 días", "hoy", invalid.
2. `test_db.py` — migrate empty → tables exist, idempotent re-run, backup creates file, seeded sources.
3. `test_compliance.py` — curated allowed; reddit pending refused; computrabajo prohibited refused;
   approve→allowed; revoke→refused; robots parsing.
4. `test_curated_import.py` — valid CSV rows imported, missing consent_basis rejected, idempotent
   re-import, JSON import works.
5. `test_reddit_adapter.py` — fixture listing parses to NormalizedRecord list; no creds raises.
6. `test_topics.py` — IGSS/aguinaldo/bono 14/horas extras/topic matches; sensitive flag on acoso;
   accent-insensitive; empty text.
7. `test_sentiment.py` — positive/negative/negation/intensifier; bounds.
8. `test_record_type.py` — employee vs former vs customer complaint vs job ad vs news vs unclear.
9. `test_pii.py` — email, phone, handle, url, name_intro scrubbed with placeholders.
10. `test_resolve.py` — exact alias, accent/suffix normalization, fuzzy match above threshold,
    ambiguous → None, no Guatemala evidence → None.
11. `test_dedupe.py` — exact/near duplicates found, unique kept.
12. `test_validate.py` — eligible record approved; no company not eligible; sensitive → quarantined;
    short body rejected; PII scrubbed.
13. `test_metrics.py` — thresholds respected (topic n<3 omitted, rating n<5 omitted).
14. `test_export.py` — payload validates, no full body text leaks, excerpts ≤ 25 words, only
    published records, stale files cleared, manifest counts correct.
15. `test_pipeline_smoke.py` — from empty DB: seed companies → import synthetic fixture CSV →
    `run_pipeline` → export → assert company JSON exists and validates; assert a planted PII string
    does not appear anywhere under exports dir.
16. `test_cli.py` — `CliRunner` runs `db migrate`, `sources list`, `sources approve curated` etc.
17. `test_fixtures` — fixture files committed under `tests/fixtures/` (synthetic reviews; reddit listing).

## 19. Out of scope for this pass

Live network crawling, Reddit API calls, Computrabajo adapter implementation (only its policy row and
the prohibition are in scope), deployment to Cloudflare, systemd installation, LLM usage. Include the
systemd unit files (`systemd/wpi-pipeline.service`, `systemd/wpi-pipeline.timer`) dormant and a
`scripts/install_systemd_user.sh` that only prints instructions (do not install).
