"""Deployment gate: validate dist, dry-run logging, optional Cloudflare Pages upload."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from wpi.build import validate_dist
from wpi.config import Settings
from wpi.db import connect, utc_now_iso

_PAGES_URL_RE = re.compile(r"https://[A-Za-z0-9.\-]+\.pages\.dev[^\s]*")
_URL_RE = re.compile(r"https://[^\s]+")


def _find_build_id(settings: Settings, dist_dir: Path) -> str | None:
    candidates = (
        settings.exports_dir / "manifest.json",
        dist_dir / "manifest.json",
        dist_dir / "data" / "manifest.json",
    )
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("build_id"):
            return str(data["build_id"])
    return None


def _record_deployment(
    settings: Settings,
    *,
    build_id: str | None,
    status: str,
    deployment_url: str | None = None,
    notes: str | None = None,
) -> int:
    conn = connect(settings.db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO deployments (
                build_id, deployed_at, provider, deployment_url, status, notes
            ) VALUES (?, ?, 'cloudflare-pages', ?, ?, ?)
            """,
            (build_id, utc_now_iso(), deployment_url, status, notes),
        )
        conn.commit()
        return int(cursor.lastrowid or 0)
    finally:
        conn.close()


def publish(settings: Settings, *, dry_run: bool = True) -> dict[str, Any]:
    """Validate the built site and record a deployment row.

    ``dry_run=True`` never invokes wrangler. Real deployment requires
    ``dry_run=False`` and environment ``WPI_DEPLOY_ENABLED=1``.
    """

    dist_dir = settings.root / "site" / "dist"
    problems = validate_dist(dist_dir)
    build_id = _find_build_id(settings, dist_dir)

    if dry_run:
        notes = (
            "validation problems: " + "; ".join(problems)
            if problems
            else "dry run validation ok"
        )
        _record_deployment(
            settings,
            build_id=build_id,
            status="dry_run",
            notes=notes,
        )
        return {
            "status": "dry_run",
            "build_id": build_id,
            "problems": problems,
        }

    if problems:
        _record_deployment(
            settings,
            build_id=build_id,
            status="failed",
            notes="validation failed: " + "; ".join(problems),
        )
        return {
            "status": "failed",
            "build_id": build_id,
            "problems": problems,
        }

    if os.environ.get("WPI_DEPLOY_ENABLED") != "1":
        _record_deployment(
            settings,
            build_id=build_id,
            status="disabled",
            notes="real deploy disabled; set WPI_DEPLOY_ENABLED=1",
        )
        return {
            "status": "disabled",
            "build_id": build_id,
            "problems": problems,
        }

    command = [
        "npx",
        "wrangler",
        "pages",
        "deploy",
        str(dist_dir),
        "--project-name",
        "workplace-intelligence",
        "--branch",
        "main",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=settings.root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        _record_deployment(
            settings,
            build_id=build_id,
            status="failed",
            notes=f"could not execute wrangler: {exc}",
        )
        return {
            "status": "failed",
            "build_id": build_id,
            "problems": problems,
            "error": str(exc),
        }

    output = "\n".join(
        part for part in (completed.stdout or "", completed.stderr or "") if part
    ).strip()
    if completed.returncode != 0:
        notes = output[-1000:] if output else f"wrangler exited {completed.returncode}"
        _record_deployment(
            settings,
            build_id=build_id,
            status="failed",
            notes=notes,
        )
        return {
            "status": "failed",
            "build_id": build_id,
            "problems": problems,
            "error": notes,
        }

    pages_match = _PAGES_URL_RE.search(output)
    url_match = pages_match or _URL_RE.search(output)
    deployment_url = url_match.group(0).rstrip(".,);") if url_match else None
    _record_deployment(
        settings,
        build_id=build_id,
        status="deployed",
        deployment_url=deployment_url,
        notes=output[-1000:] if output else "wrangler deploy succeeded",
    )
    return {
        "status": "deployed",
        "build_id": build_id,
        "problems": problems,
        "deployment_url": deployment_url,
    }
