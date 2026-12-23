# Sources and Compliance

This document records the source matrix, the compliance gate, how to approve a source, and what is
still pending. Source findings below come from the source review recorded in `PLAN.md` §8 (probed
on 2026-12-23 during planning). They have **not** been re-fetched by the test suite or by this
documentation pass, and **no live network collection has been run** by the pipeline. Re-verify
`robots.txt` and terms of service before approving or re-enabling any source, because policies and
site structure change.

## Source matrix

| Source | Data / GT relevance | `robots.txt` finding (2026-12-23 research) | Terms of service / reuse finding | MVP decision and current DB policy |
|---|---|---|---|---|
| **Computrabajo Guatemala** (`gt.computrabajo.com`) | Rich Spanish employee evaluations, salary and interview pages for Guatemalan employers | `/empresas/*` paths are not disallowed; robots disallows filter query strings, CV paths, and `/Ajax/*` | `/avisolegal/` explicitly prohibits copying via search-engine robot/crawler, "scrapping", web harvesting/data extraction, and reproduction/redistribution of contents. No published licensing program. | **Prohibited, disabled.** DO NOT scrape or enable without **written permission** from DGNET/Computrabajo. Seeded as `computrabajo_gt` (`prohibited`, `enabled=0`, `collection_basis` "None — blocked pending written permission"). No adapter implementation exists. |
| **Reddit — r/guatemala** (`reddit.com/r/guatemala`) | Anecdotal Guatemala workplace discussions in Spanish; no structured ratings | `User-agent: * → Disallow: /` — HTML scraping is forbidden | **Official Reddit Data API** is the sanctioned path: OAuth app registration, free tier 100 QPM per client for approved non-commercial use, with attribution and deletion handling required by the Data API terms/Public Content Policy. | **Pending, disabled.** Seeded as `reddit_guatemala` (`pending`, `enabled=0`) with `adapter="reddit_api"`. Offline client + listing parser exist and are tested with a local fixture; **live API calls are not made and the source is not approved**. Pending Reddit app registration and acceptance of the Data API terms. |
| **Glassdoor** | Partial Guatemala coverage; reviews + salaries | `/Reviews/` mostly allowed by robots | Prohibits scraping; anti-bot / login-wall protection | **Excluded** for MVP. No seeded source row. We will not bypass bot protection or login walls. |
| **Indeed** | Thin Guatemala review coverage; job ads dominate | Mostly allows content paths | Prohibits scraping; aggressive anti-bot | **Excluded** for MVP. No seeded source row. |
| **Curated import** (own survey / partner data / manual entries with consent) | Chosen by project owner; structured or semi-structured with provenance | n/a | Rights held by project owner / documented per-row `consent_basis` and `provenance` | **Approved, enabled** (`curated`, adapter `curated_import`). This is the only source the current pipeline ingests. Rows without both `consent_basis` and `provenance` are rejected. |

Additional candidates noted in `PLAN.md` for later phases (not seeded, not implemented): Guatemalan
news RSS feeds (P1, headline + short excerpt + link only), public registries/open data such as
MINTRAB/INE/COPRADEH/Registro Mercantil for company/salary context (P1), and an optional self-hosted
SearXNG discovery provider (P1).

## Seeded policy rows

`migrations/0001_init.sql` seeds:

- `curated` — kind `curated`, adapter `curated_import`, `enabled=1`, policy `approved`,
  `auto_approve_eligible=1`, `collection_basis`: "User-provided data with documented consent_basis
  per row", `reuse_basis`: "Rights held by project owner (consent_basis recorded per record)".
- `reddit_guatemala` — kind `social`, adapter `reddit_api`, `enabled=0`, policy `pending`,
  robots URL `https://www.reddit.com/robots.txt`, ToS URL
  `https://www.reddit.com/policies/user-agreement`, notes: "API access via official API only; HTML
  scraping prohibited by robots.txt".
- `computrabajo_gt` — kind `job_board`, adapter `computrabajo`, `enabled=0`, policy `prohibited`,
  robots URL `https://gt.computrabajo.com/robots.txt`, ToS URL
  `https://gt.computrabajo.com/avisolegal/`, ToS verdict: "ToS prohibits robot/crawler copying,
  scraping and reproduction; robots.txt allows /empresas/ paths", collection/reuse basis: "None",
  notes: "Do not enable without written permission from DGNET/Computrabajo".

The migration comment also states: never scrape Computrabajo without written permission.

## Compliance gate model

The gate lives in `src/wpi/compliance.py` and is enforced in code, not just in documentation:

- `decide(conn, source_key) -> PolicyDecision` allows a source **only if all** of these hold:
  1. the source row exists and `sources.enabled = 1`;
  2. `source_policies.status = 'approved'`;
  3. `blocked_until` is `NULL` or in the past (an unparsable non-null value is treated as blocked);
  4. `expires_at` is `NULL` or strictly in the future (an unparsable non-null value is treated as
     expired).
- Otherwise `PolicyDecision.allowed` is `False` with a human-readable reason (`unknown source`,
  `disabled`, `blocked until …`, `policy status …`, `expired at …`).
- `assert_allowed(conn, source_key)` raises `SourceNotAllowed(reason)` when the decision is not
  allowed. Adapters call this before ingesting/collecting (the curated adapter does; there is no
  live crawler stage).
- CLI `import` and `run` catch `SourceNotAllowed`, print `Fuente rechazada por política: ...` to
  stderr, and **exit with code 2**. That is the policy-refusal exit code (0 = ok, 1 = user error,
  2 = refused by policy).
- `set_policy_status(conn, key, status, reviewer=..., note=...)` validates the status is one of
  `approved`, `pending`, `prohibited`, `blocked`; sets `sources.enabled=1` only for `approved` and
  `0` otherwise; records `reviewed_by`, `reviewed_at`, optional note in `notes`, clears
  `blocked_until` when approving, and updates `updated_at`. Unknown keys raise.
- `mark_blocked(conn, key, reason=..., days=7)` sets status `blocked`, `blocked_until = now + days`,
  and note.
- `record_robots(conn, key, robots_txt, path)` parses robots text with `urllib.robotparser` against
  the configured user agent and stores `robots_status = 'allowed' | 'disallowed'`. This helper is
  covered by tests with sample robots text; it is not automatically run against the network and
  `decide()` does not itself re-check `robots_status`, so human review / any future crawler must
  consult it.

The seeded `computrabajo_gt` row is `prohibited`, so `assert_allowed` refuses it out of the box.
`reddit_guatemala` is `pending` and disabled, so it is refused until explicitly approved.

## How to approve a source

Only approve a source after reviewing its current `robots.txt`, terms of service, reuse basis, and
collection basis. The procedural flow is:

1. Ensure the source has a `sources` row with the right adapter and a `source_policies` row (new
   sources require a migration/seed change and, for actual collection, an adapter implementation).
2. Confirm its compliance metadata (`robots_url`, `tos_url`, `collection_basis`, `reuse_basis`,
   `notes`) is current and accurate.
3. Record the human decision with the CLI:

   ```bash
   uv run wpi sources list
   uv run wpi sources health
   uv run wpi sources approve <source_key> --reviewer "<name>" --note "<why approved, what was reviewed>"
   ```

   This sets `status='approved'`, enables the source, and records reviewer/time/note.
4. Verify the decision:

   ```bash
   uv run wpi sources health
   ```

5. To revoke/disable a source:

   ```bash
   uv run wpi sources revoke <source_key> --reviewer "<name>" --note "<why>"
   ```

   This sets status `pending` and disables the source, so the gate refuses it immediately (curated
   imports then exit with code 2).

**Do not approve `computrabajo_gt` without written permission from DGNET/Computrabajo.** The
approval command is a technical mechanism, not legal authorization. There is no written permission
on file in this repository.

## What remains pending

- **Computrabajo GT:** written permission request to DGNET/Computrabajo; if granted, a formal policy
  update, reviewer record, and a real adapter (currently no adapter module exists; only the policy
  row). Until then it stays prohibited and must not be scraped. Its publication/legal posture also
  needs review before any future collection.
- **Reddit r/guatemala:** register an OAuth app, accept the Reddit Data API terms/Public Content
  Policy, supply `WPI_REDDIT_CLIENT_ID` and `WPI_REDDIT_CLIENT_SECRET` via env, approve the source
  with reviewer metadata, and wire live API search/ingestion into the pipeline. Currently only the
  offline-tested client/parser exist, and no live requests have been made.
- **Glassdoor and Indeed:** remain excluded because of ToS/scraping prohibitions and anti-bot
  protections; do not add bypasses.
- **P1 sources:** Guatemalan news RSS feeds, public registries/open data, and optional SearXNG
  discovery are not implemented or seeded.
- **Operational automation:** no live jobs fetch robots.txt/ToS periodically, update
  `robots_status`, expire policies, or auto-block sources after repeated 403/429 responses; those
  mechanisms are partial helpers/schema only. Re-verify policies manually before each approval or
  periodic review.
- **Site sources page:** `/fuentes` displays seeded policy metadata from exported `sources.json`;
  it does not independently verify external policies.
