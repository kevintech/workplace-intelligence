#!/usr/bin/env bash
# One-command local POC: builds a synthetic demo database, runs the full
# offline pipeline, and builds the Astro preview site. No cloud, no credentials.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

rm -rf data site/src/content/generated

uv run wpi db migrate
uv run wpi companies seed
uv run wpi seed-demo
uv run wpi import
uv run wpi run
uv run wpi health
uv run wpi build

echo "Preview: pnpm --dir site preview --host 0.0.0.0 --port 8085"
