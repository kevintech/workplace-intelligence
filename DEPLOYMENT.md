# Deployment

**Status: NOT EXECUTED YET.** No Cloudflare Pages project has been created by this work and
nothing has been deployed to any live environment. The deployment code paths and dry-run gate exist
and are tested with fakes, but no real upload has been run. The first real deploy should only happen
after explicit owner approval and after reviewing the legal/compliance gates in `SOURCES.md` and
`DATA_POLICY.md`.

## Target: Cloudflare Pages Direct Upload

The intended host is **Cloudflare Pages using Direct Upload** (static files uploaded from this
machine with wrangler; no Git-connected cloud build, no inbound access to this local machine, no
cloud database or backend API). The implementation in `src/wpi/deploy.py` invokes:

```bash
npx wrangler pages deploy site/dist --project-name workplace-intelligence --branch main
```

from the repository root (using `npx wrangler`; wrangler is not installed globally in this
environment). This command is **gated** and has not been executed. The site is a static build of
`site/` into `site/dist/` using Astro 7 + Pagefind 1.6; the free-plan limits kept in mind in
`PLAN.md` are 20,000 files/site and 25 MiB/file (also enforced locally by `validate_dist`).

## Required environment variables

Set these only in an untracked local environment file such as `~/.config/wpi/wpi.env` (mode 600) or
your shell environment. Never commit secrets; `.env` and `wpi.env` are gitignored and `.env.example`
contains only variable names.

| Variable | Required for | Notes |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | Real upload | Cloudflare API token scoped for the target account with Cloudflare Pages edit/deploy permission |
| `CLOUDFLARE_ACCOUNT_ID` | Real upload | Cloudflare account ID that owns the Pages project |
| `WPI_DEPLOY_ENABLED` | Real upload | Must be exactly `1`; default/unset disables real deploys (`wpi publish --no-dry-run` returns `status: "disabled"` and exits 1) |
| `WPI_ROOT` | Optional | Repository root if not running from it |
| `WPI_DB_PATH` | Optional | SQLite path override (deployment logs write to `deployments` in this DB) |
| `WPI_REDDIT_CLIENT_ID` / `WPI_REDDIT_CLIENT_SECRET` | Not needed for deploy | Reddit API credentials, currently unused by the pipeline |

`npx wrangler` must be runnable from the environment used for deploy (Node/npm available; it may
download wrangler on first use). `wpi publish` does not read secrets from code or print tokens; it
records bounded wrangler output in the local `deployments` table.

## Local build steps before any deploy

```bash
uv sync
uv run wpi db migrate
uv run wpi companies seed
# ... obtain real curated data / run pipeline stages as appropriate ...
uv run wpi export
uv run wpi build
```

What `wpi build` does (`src/wpi/build.py`):

1. Requires `site/` to exist.
2. If `site/node_modules` is absent, runs `pnpm --dir site install`.
3. Runs `pnpm --dir site build` (`astro build && node scripts/postbuild.mjs`; postbuild copies
   generated JSON to `dist/companies/` and `dist/data/` and runs Pagefind over `dist/`).
4. Runs `validate_dist(site/dist)` and returns `status: "ok"` only when problems are empty; the CLI
   exits `1` otherwise.

`validate_dist()` checks:

- `index.html` exists;
- every `dist/companies/<slug>.json` has a matching `dist/empresas/<slug>/index.html`;
- a sitemap file exists;
- `pagefind/pagefind.js` exists;
- no file exceeds 25 MiB; total file count is under 20,000;
- no HTML/JSON contains leaked placeholder tokens `[EMAIL]`, `[TELÉFONO]`, `[USUARIO]`, leaked
  `@handles`, email addresses, or `+502` phone patterns.

## Dry-run and gated publish behavior

- `uv run wpi publish` (default, `--dry-run`): validates `site/dist`, records a `deployments` row
  with `status="dry_run"` and notes, and **never runs wrangler**. This is the safe command to check
  readiness. It still exits 0 even if validation reports problems (inspect the returned `problems`
  list).
- `uv run wpi publish --no-dry-run`:
  - if `validate_dist()` finds problems: records `status="failed"` and exits 1 (no upload);
  - if `WPI_DEPLOY_ENABLED` is not `1`: records `status="disabled"` and exits 1 (no upload);
  - otherwise runs `npx wrangler pages deploy <root>/site/dist --project-name
    workplace-intelligence --branch main`. On non-zero exit or execution error: records
    `status="failed"` with notes and exits 1. On success: parses a `*.pages.dev` URL if present,
    records `status="deployed"`, `deployment_url`, `build_id`, notes, and returns the result.

The `build_id` comes from `manifest.json` (SHA-256 of canonical manifest content) produced by
export.

## Rollback approach

There is no automated rollback CLI yet. Practical options, in order of preference:

1. **Cloudflare Pages dashboard rollback:** Pages keeps deployment history (per `PLAN.md`, the free
   plan retains the 100 most recent deployments, with older ones under a 30-day retention). Roll back
   to the previous working deployment from the Cloudflare dashboard if a deploy is bad. Verify
   exact retention in the Cloudflare dashboard at the time of use.
2. **Re-deploy a known-good snapshot:** before each real deploy, manually copy `site/dist/` to a
   local snapshot directory such as `releases/<build_id>/` (gitignored), then to roll back rebuild
   or re-upload that snapshot. **The automatic snapshot copy is not implemented in code**; if you
   rely on this, copy it yourself as part of the deploy checklist.
3. **Rebuild from previous state:** check out the previous committed code/data state, re-run
   `wpi export && wpi build`, validate, and deploy again. The `deployments` table records build ids,
   timestamps, provider, URL, status, and notes for auditability.

## Safety checklist for the future first deploy

- [ ] Explicit owner approval to deploy (not yet given/executed).
- [ ] Real consented data only; no synthetic `[SINTÉTICO]` demo rows in the published build.
- [ ] `wpi health` shows expected sources (only approved sources enabled; Computrabajo prohibited;
      Reddit pending unless properly approved).
- [ ] Legal review completed (engineering notes in `DATA_POLICY.md` are not legal advice).
- [ ] `uv run wpi export && uv run wpi build` succeeds with `status: "ok"` and zero validation
      problems.
- [ ] Inspect `site/dist` content manually (no PII, no demo content, sensible empty states).
- [ ] Cloudflare Pages project `workplace-intelligence` created/accessible, API token scoped, env
      file mode 600, `WPI_DEPLOY_ENABLED=1` set only for the deploy command.
- [ ] Rollback snapshot/plan confirmed before upload.
- [ ] After deploy, verify the live URL and record the deployment row.
