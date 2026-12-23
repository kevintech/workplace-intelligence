-- Initial schema for Workplace Intelligence GT.
-- All timestamps are stored as ISO-8601 UTC strings ending in Z.

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE companies (
    id INTEGER PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    legal_name TEXT,
    industry TEXT NOT NULL DEFAULT 'otros',
    hq_department TEXT,
    website TEXT,
    status TEXT NOT NULL DEFAULT 'pending_review'
        CHECK (status IN ('approved', 'pending_review', 'rejected', 'merged')),
    merged_into INTEGER REFERENCES companies(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE company_aliases (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL UNIQUE,
    alias_type TEXT NOT NULL DEFAULT 'commercial'
        CHECK (alias_type IN (
            'commercial', 'legal', 'abbreviation', 'misspelling', 'subsidiary', 'social_handle'
        ))
);

CREATE TABLE sources (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('job_board', 'social', 'news_feed', 'curated', 'registry')),
    base_url TEXT,
    adapter TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE source_policies (
    source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('approved', 'pending', 'prohibited', 'blocked')),
    robots_url TEXT,
    robots_status TEXT,
    tos_url TEXT,
    tos_verdict TEXT,
    collection_basis TEXT,
    reuse_basis TEXT,
    max_rps REAL NOT NULL DEFAULT 0.5,
    auto_approve_eligible INTEGER NOT NULL DEFAULT 1,
    reviewed_by TEXT,
    reviewed_at TEXT,
    expires_at TEXT,
    notes TEXT,
    blocked_until TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE discovered_urls (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    url TEXT NOT NULL,
    canonical_url TEXT NOT NULL UNIQUE,
    query TEXT,
    company_id INTEGER REFERENCES companies(id),
    status TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'queued', 'fetched', 'skipped', 'blocked', 'dead')),
    discovered_at TEXT NOT NULL,
    etag TEXT,
    last_modified TEXT,
    next_crawl_at TEXT
);

CREATE TABLE crawl_jobs (
    id INTEGER PRIMARY KEY,
    run_id INTEGER,
    source_id INTEGER REFERENCES sources(id),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    urls_seen INTEGER DEFAULT 0,
    urls_fetched INTEGER DEFAULT 0,
    items_extracted INTEGER DEFAULT 0,
    error_count INTEGER DEFAULT 0,
    error_summary TEXT
);

CREATE TABLE raw_documents (
    id INTEGER PRIMARY KEY,
    url_id INTEGER REFERENCES discovered_urls(id),
    source_id INTEGER REFERENCES sources(id),
    content_sha256 TEXT NOT NULL UNIQUE,
    fetched_at TEXT NOT NULL,
    content_type TEXT,
    body_text TEXT,
    html_path TEXT,
    http_status INTEGER,
    is_private INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE records (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    source_record_id TEXT,
    url TEXT,
    raw_document_id INTEGER REFERENCES raw_documents(id),
    record_type TEXT NOT NULL DEFAULT 'unclear'
        CHECK (record_type IN (
            'employee_review', 'former_employee_review', 'social_discussion', 'news_article',
            'job_ad', 'customer_complaint', 'interview_experience', 'salary_report', 'other',
            'unclear'
        )),
    company_id INTEGER REFERENCES companies(id),
    company_match_confidence REAL,
    company_hint TEXT,
    guatemala_evidence TEXT,
    country_code TEXT DEFAULT 'GT',
    department TEXT,
    employment_status TEXT,
    job_title TEXT,
    source_rating REAL,
    rating_scale TEXT,
    normalized_rating REAL,
    published_at TEXT,
    collected_at TEXT NOT NULL,
    title TEXT,
    body TEXT NOT NULL,
    pros TEXT,
    cons TEXT,
    recommends INTEGER,
    body_sha256 TEXT NOT NULL,
    simhash TEXT,
    language TEXT DEFAULT 'es',
    relevance_score REAL,
    sentiment REAL,
    topics_json TEXT,
    processing_status TEXT NOT NULL DEFAULT 'extracted'
        CHECK (processing_status IN (
            'extracted', 'normalized', 'classified', 'validated', 'quarantined',
            'rejected', 'approved', 'published', 'removed'
        )),
    publication_eligible INTEGER NOT NULL DEFAULT 0,
    consent_basis TEXT,
    provenance TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (source_id, source_record_id)
);

CREATE TABLE record_topics (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    sentiment REAL,
    confidence REAL,
    matched_terms TEXT,
    UNIQUE (record_id, topic)
);

CREATE TABLE company_metrics (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    metric_key TEXT NOT NULL,
    value REAL,
    n INTEGER NOT NULL DEFAULT 0,
    source_breakdown TEXT,
    computed_at TEXT NOT NULL,
    algorithm_version TEXT NOT NULL
);

CREATE TABLE moderation_queue (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'normal',
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'approved', 'rejected', 'needs_info')),
    created_at TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    decision_note TEXT
);

CREATE TABLE publication_records (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES records(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    public_payload TEXT NOT NULL,
    excerpt_text TEXT,
    excerpt_len INTEGER,
    policy_version TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    withdrawn_at TEXT,
    withdrawal_reason TEXT,
    UNIQUE (record_id)
);

CREATE TABLE corrections (
    id INTEGER PRIMARY KEY,
    target_type TEXT NOT NULL,
    target_id INTEGER,
    requester_contact TEXT,
    request_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution_note TEXT
);

CREATE TABLE processing_runs (
    id INTEGER PRIMARY KEY,
    stage TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    stats TEXT,
    error TEXT
);

CREATE TABLE deployments (
    id INTEGER PRIMARY KEY,
    build_id TEXT,
    deployed_at TEXT,
    provider TEXT DEFAULT 'cloudflare-pages',
    deployment_url TEXT,
    status TEXT NOT NULL,
    notes TEXT
);

CREATE INDEX idx_records_company_publication
    ON records(company_id, publication_eligible);
CREATE INDEX idx_records_source_published
    ON records(source_id, published_at);
CREATE INDEX idx_records_body_sha256
    ON records(body_sha256);
CREATE INDEX idx_records_processing_status
    ON records(processing_status);
CREATE INDEX idx_company_aliases_normalized
    ON company_aliases(normalized_alias);
CREATE INDEX idx_discovered_urls_status_next_crawl
    ON discovered_urls(status, next_crawl_at);
CREATE INDEX idx_record_topics_topic_record
    ON record_topics(topic, record_id);
CREATE INDEX idx_publication_records_company
    ON publication_records(company_id);

-- Seed sources and source policies. The compliance gate only allows sources with
-- enabled = 1 AND policy status = 'approved'. Never scrape Computrabajo: its ToS
-- prohibits automated copying and reproduction without written permission.

INSERT INTO sources (key, name, kind, base_url, adapter, enabled, created_at) VALUES
    (
        'curated',
        'Datos curados',
        'curated',
        NULL,
        'curated_import',
        1,
        strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    ),
    (
        'reddit_guatemala',
        'Reddit r/guatemala',
        'social',
        'https://www.reddit.com/r/guatemala',
        'reddit_api',
        0,
        strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    ),
    (
        'computrabajo_gt',
        'Computrabajo Guatemala',
        'job_board',
        'https://gt.computrabajo.com',
        'computrabajo',
        0,
        strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    );

INSERT INTO source_policies (
    source_id,
    status,
    robots_url,
    robots_status,
    tos_url,
    tos_verdict,
    collection_basis,
    reuse_basis,
    max_rps,
    auto_approve_eligible,
    reviewed_by,
    reviewed_at,
    expires_at,
    notes,
    blocked_until,
    updated_at
)
SELECT
    id,
    'approved',
    NULL,
    NULL,
    NULL,
    NULL,
    'User-provided data with documented consent_basis per row',
    'Rights held by project owner (consent_basis recorded per record)',
    0.5,
    1,
    NULL,
    NULL,
    NULL,
    NULL,
    NULL,
    strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM sources
WHERE key = 'curated';

INSERT INTO source_policies (
    source_id,
    status,
    robots_url,
    robots_status,
    tos_url,
    tos_verdict,
    collection_basis,
    reuse_basis,
    max_rps,
    auto_approve_eligible,
    reviewed_by,
    reviewed_at,
    expires_at,
    notes,
    blocked_until,
    updated_at
)
SELECT
    id,
    'pending',
    'https://www.reddit.com/robots.txt',
    NULL,
    'https://www.reddit.com/policies/user-agreement',
    NULL,
    'Official Reddit Data API (OAuth), non-commercial, 100 QPM',
    'Reddit Data API terms: attribution + deletion handling',
    0.5,
    1,
    NULL,
    NULL,
    NULL,
    'API access via official API only; HTML scraping prohibited by robots.txt',
    NULL,
    strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM sources
WHERE key = 'reddit_guatemala';

INSERT INTO source_policies (
    source_id,
    status,
    robots_url,
    robots_status,
    tos_url,
    tos_verdict,
    collection_basis,
    reuse_basis,
    max_rps,
    auto_approve_eligible,
    reviewed_by,
    reviewed_at,
    expires_at,
    notes,
    blocked_until,
    updated_at
)
SELECT
    id,
    'prohibited',
    'https://gt.computrabajo.com/robots.txt',
    NULL,
    'https://gt.computrabajo.com/avisolegal/',
    'ToS prohibits robot/crawler copying, scraping and reproduction; robots.txt allows /empresas/ paths',
    'None — blocked pending written permission',
    'None',
    0.5,
    1,
    NULL,
    NULL,
    NULL,
    'Do not enable without written permission from DGNET/Computrabajo',
    NULL,
    strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM sources
WHERE key = 'computrabajo_gt';
