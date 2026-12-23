# Data Policy

This document describes the data-handling and publication rules implemented in the MVP pipeline
(`policy_version = "policy-v1"`, `algorithm_version = "topics-v1"` by default). Rules are enforced in
code and tested offline; where something is only a schema field or planned process, it is marked as
such.

## Source compliance

Only sources whose `sources.enabled = 1` and `source_policies.status = 'approved'` (and not expired
or blocked) may be collected/imported. `computrabajo_gt` is `prohibited` and must not be scraped or
enabled without written permission from DGNET/Computrabajo. `reddit_guatemala` is `pending` and
disabled. Curated rows must carry both a non-empty `consent_basis` and `provenance`; rows missing
either are rejected at import. See `SOURCES.md` for details and the gate model.

No fabricated data or metrics are permitted: there are no placeholder reviews and no hardcoded
statistics. Synthetic demo rows written by `wpi seed-demo` are prefixed with `[SINTÉTICO]` and
labelled as synthetic in `consent_basis`/`provenance`; they are for local testing and must not be
presented as real data.

## Thresholds

Defaults are defined in `config/example.toml` / `Settings` (overridable in `config/config.toml`):

| Setting | Default | Meaning in current code |
|---|---|---|
| `min_n_rating` | `5` | A rating mean (`ratings.mean`, `rating.mean`) is published/stored only when at least this many records with ratings exist for the company |
| `min_n_topic` | `3` | Topic frequency and topic sentiment are published/stored only when at least this many approved/published records mention the topic |
| `min_n_ranking` | `10` | Configured minimum sample for ranking-like claims; **no ranking feature is currently emitted** (reserved threshold) |
| `max_excerpt_words` | `25` | Maximum words per published excerpt |

Other rules implemented in code:

- A company profile is exported only if the company has `status='approved'` and at least one
  `processing_status='published'` record. Companies with only quarantined/unvalidated records do not
  get a page.
- Topic, sentiment, rating, and source breakdown calculations use only `approved`/`published` records
  (i.e., records that passed validation). Excerpts use only `published` records with no withdrawal.
- Ratings are normalized to a 0–5 scale using `rating_scale` (e.g., `1-5`, `1-10`); the published
  `ratings` block includes `n`, mean, and per-source breakdown when the threshold is met. If the
  threshold is not met, `ratings` is `{}` and the UI hides the ratings block.
- Source breakdown and counts are always computed; they are not suppressed by the topic/rating
  thresholds.

## Excerpt rule and publication whitelist

- Public output contains **short excerpts of at most 25 words** (configurable via
  `thresholds.max_excerpt_words`), **at most 5 excerpts per company**, deduplicated
  case-insensitively, and each attributed with its source key, source URL (if available),
  publication date, and record type when present.
- **Full record bodies, titles, pros/cons, raw documents, usernames, emails, phones, and other PII
  are never exported.** The exporter does not read `raw_documents`, and only whitelisted fields are
  serialized through `PublicCompanyPayload` (validated by Pydantic before writing). Export clears
  the entire target directory first so stale or withdrawn content cannot remain.
- Excerpt text is passed through the PII scrubber again at export time, as a second layer after
  validation scrubbing.
- Export artifacts: `companies/<slug>.json`, `companies.index.json`, `industries.json`,
  `sources.json`, and `manifest.json` (build id, generated timestamp, counts, source keys,
  methodology/policy versions).
- Build output validation (`validate_dist`) rejects the build if it finds leaked placeholders
  (`[EMAIL]`, `[TELÉFONO]`, `[USUARIO]`), handles, email addresses, or `+502` phone numbers in
  HTML/JSON.

## PII handling

`validate.apply_validation()` evaluates eligibility **before** scrubbing (so PII is detected), then
scrubs body/title/pros/cons in place for private storage. A record that contained PII is **never
auto-published**: it ends as `validated` with `publication_eligible=0`, so scrub placeholders can
never reach exported excerpts. `nlp/pii.py` detects and replaces:

- emails → `[EMAIL]`
- phone numbers (Guatemala `+502`/local formats and `NNNN-NNNN` local patterns) → `[TELÉFONO]`
- `@handles` → `[USUARIO]`
- URLs → `[URL]`
- NIT/DPI/CUI-style numeric IDs in context → `[ID]`
- capitalized names after introductions such as "me llamo", "soy", "mi nombre es", "hablé con",
  "mi jefe/gerente/supervisor" → `[NOMBRE]`

The scrubber returns findings so validation can record that scrubbing occurred and withhold the
record; placeholders remain only in the private database text. Curated rows are expected to avoid unnecessary personal data in the
first place, and sensitive allegations are quarantined as described below.

## Labels (Spanish site copy)

The public site is Spanish-first and must not present unverified content as fact:

- Excerpt cards display the badge **"No verificada por la plataforma"** along with the record type
  label (e.g., reseña de empleado actual, ex-empleado, discusión en red social) and a link to the
  original publication when available. The site also carries a methodological notice that excerpts
  are unverified and may reflect non-representative individual experiences.
- Ratings blocks show the normalized 0–5 scale, the sample size `n`, and per-source breakdown when
  available; otherwise the block is hidden.
- The `/metodologia`, `/limitaciones`, `/privacidad`, `/fuentes`, and `/correcciones` pages describe
  the limitations, privacy handling, source policies, and correction process in Spanish.
- In the design plan, labels such as "Experiencia reportada por empleados — no verificada por la
  plataforma" and "Discusión pública en redes (anecdótica)" are the intended wording for
  source-specific elements; the current UI realizes this through the excerpt badge, record-type
  labels, and methodology notices rather than a separate generated summary or AI-assisted text.
- If an LLM provider is added later, AI-assisted text must be labelled as AI-assisted and
  evidence-bound; currently the default `NullLlm` is used and no LLM-generated text is published.

## Quarantine and moderation

- **Sensitive allegations always win.** Before other eligibility checks, validation scans
  title/body/pros/cons (accent-folded, case-insensitive) for sensitive patterns: `acoso (sexual|
  laboral)?`, `hostigamiento`, `discriminación`, `amenaza*`, `soborno*`, `fraude*`, `agresión`,
  `violación`, `me despidieron por`, `robo`, `falsific*`, `lavado de dinero`, `muerte`, `suicidio`.
  Matching records become `processing_status='quarantined'`, `publication_eligible=0`, and get a
  `moderation_queue` row (`severity='high'`, `status='open'`, reason listing matched patterns).
  Quarantine prevents automatic publication regardless of other checks.
- **Other non-eligible records** (no company match, negative record type such as customer complaint,
  job ad, news, unclear, missing Guatemala evidence, body shorter than 40 characters after strip,
  missing curated consent basis, source policy not approved, or `auto_approve_eligible != 1`) are
  set to `validated` with `publication_eligible=0` (or remain quarantined if sensitive). They do not
  produce public pages or excerpts.
- **Moderation workflow:** `wpi review --list` lists queue items. `wpi review --approve <ID>` (queue
  id or record id) records the decision, sets the record `approved` / `publication_eligible=1`, and
  creates/updates the `publication_records` row; `wpi review --reject <ID> --note ...` records the
  decision, sets the record `rejected`, and withdraws any `publication_records` row
  (`withdrawn_at`, `withdrawal_reason`). `wpi health` reports the open moderation count.
- Sensitive or high-risk content requires a human decision before it can appear; the pipeline never
  auto-approves quarantined records.

## Corrections and removal

- The schema includes `publication_records.withdrawn_at` / `withdrawal_reason` and a `corrections`
  table (`target_type`, `target_id`, `requester_contact`, `request_text`, `status`, timestamps,
  resolution note). Rejecting a record in moderation withdraws its publication record, and export
  excludes withdrawn records.
- The public `/correcciones` page documents how to request a correction or removal via the GitHub
  issue tracker (`https://github.com/kevintech/workplace-intelligence/issues`), asking requesters not
  to include third-party sensitive data. The `/privacidad` page explains the local storage and
  privacy approach.
- The intended operational response is to verify the request, apply the correction/withdrawal in the
  local DB, then re-run `wpi export` and `wpi build` so the static site is regenerated from scratch.
  A 72-hour response target and prior-notice process are policy goals from `PLAN.md`; there is
  currently **no automated takedown CLI/form or `corrections` workflow command** — handling is
  manual. Database deletions are avoided in favour of withdraw/tombstone fields where possible.

## Guatemala legal notes (engineering analysis, not legal advice)

This section is an engineering-level summary based on `PLAN.md` §2/§14.2. It is **not legal
advice**. Before any public launch, especially one that publishes reviews from new sources, obtain
advice from a qualified Guatemalan attorney.

- **Data protection:** Guatemala has no general comprehensive data-protection statute in the
  analysis recorded in `PLAN.md`. Privacy protections rely on Constitutional articles 24 and 31,
  habeas data / constitutional protections, and Decreto 57-2008 (Ley de Acceso a la Información
  Pública) for public bodies. The project nonetheless minimizes personal data, scrubs PII, avoids
  publishing full texts, and quarantines sensitive allegations.
- **Copyright / quotation:** Decreto 33-98 article 66 recognises a right of quotation for short
  passages, with attribution, for informational purposes, and without reproducing substantial
  continuous portions. This motivates the **≤ 25-word attributed excerpt** rule and mandatory link
  to the original; the MVP publishes derived metrics and excerpts, not full reviews.
- **Defamation / reputational risk:** The Código Penal addresses calumnia (art. 159) and related
  offenses, with a veracity-of-imputation defense in art. 160. Accordingly, opinions are presented
  as unverified, allegations of sensitive misconduct are quarantined for human review, methodology
  and correction channels are published, and the platform does not assert that allegations are
  true.
- **Source terms are separate from law:** even where material is publicly accessible, collection
  must respect each source's terms and robots policies. That is why the pipeline hard-gates sources
  and why Computrabajo remains prohibited pending written permission.
- **Pre-launch recommendation:** have a Guatemalan attorney review the publication, privacy,
  corrections/removal, and source-permission posture before the site is made public. No public
  launch or deployment has occurred yet.
