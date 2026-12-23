"""Static site build and dist validation."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from wpi.config import Settings

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILE_COUNT = 20000

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?502[\s.\-]?)\d{4}[\s.\-]?\d{4}(?!\w)")
_HANDLE_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9_]{3,})\b")
_PLACEHOLDERS = ("[EMAIL]", "[TELÉFONO]", "[USUARIO]")
_SCHEMA_KEYWORDS = frozenset(
    {
        "context",
        "type",
        "id",
        "graph",
        "value",
        "language",
        "list",
        "set",
        "reverse",
        "vocab",
        "base",
        "container",
        "index",
        "nest",
        "prefix",
        "direction",
        "import",
        "included",
        "json",
        "propagate",
        "protected",
        "version",
    }
)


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


def validate_dist(dist_dir: Path) -> list[str]:
    """Validate the built static site and return a list of problems (empty == ok)."""

    dist = Path(dist_dir)
    if not dist.is_dir():
        return [f"dist directory not found: {dist}"]

    problems: list[str] = []

    if not (dist / "index.html").is_file():
        problems.append("missing index.html")

    companies_dir = dist / "companies"
    if companies_dir.is_dir():
        for json_path in sorted(companies_dir.glob("*.json")):
            slug = json_path.stem
            page = dist / "empresas" / slug / "index.html"
            if not page.is_file():
                problems.append(
                    f"missing page for companies/{json_path.name}: empresas/{slug}/index.html"
                )

    if not any(dist.glob("sitemap*.xml")):
        problems.append("missing sitemap.xml")
    if not (dist / "pagefind" / "pagefind.js").is_file():
        problems.append("missing pagefind/pagefind.js")

    file_count = 0
    for path in dist.rglob("*"):
        if not path.is_file():
            continue
        file_count += 1
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > MAX_FILE_BYTES:
            problems.append(f"file exceeds 25 MiB: {path.relative_to(dist)}")

    if file_count >= MAX_FILE_COUNT:
        problems.append(f"too many files in dist: {file_count}")

    for path in sorted(dist.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".html", ".json"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        relative = path.relative_to(dist)
        for placeholder in _PLACEHOLDERS:
            if placeholder in text:
                problems.append(f"{relative}: leaked placeholder {placeholder}")
        for match in _HANDLE_RE.finditer(text):
            if match.group(1).lower() not in _SCHEMA_KEYWORDS:
                problems.append(f"{relative}: leaked @handle")
                break
        if _EMAIL_RE.search(text):
            problems.append(f"{relative}: leaked email address")
        if _PHONE_RE.search(text):
            problems.append(f"{relative}: leaked phone number")

    return problems


def run_site_build(settings: Settings) -> dict[str, Any]:
    """Install site dependencies if needed, build the site, and validate ``dist``."""

    site_dir = settings.root / "site"
    dist_dir = site_dir / "dist"
    if not site_dir.is_dir():
        return {
            "status": "error",
            "dist_dir": str(dist_dir),
            "problems": [f"site directory not found: {site_dir}"],
            "build_id": None,
        }

    try:
        if not (site_dir / "node_modules").exists():
            subprocess.run(
                ["pnpm", "--dir", "site", "install"],
                cwd=settings.root,
                check=True,
                capture_output=True,
                text=True,
            )
        subprocess.run(
            ["pnpm", "--dir", "site", "build"],
            cwd=settings.root,
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        return {
            "status": "error",
            "dist_dir": str(dist_dir),
            "problems": [f"could not execute pnpm: {exc}"],
            "build_id": None,
        }
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip().splitlines()
        summary = detail[-1] if detail else f"exit code {exc.returncode}"
        return {
            "status": "error",
            "dist_dir": str(dist_dir),
            "problems": [f"pnpm failed: {summary}"],
            "build_id": None,
        }

    problems = validate_dist(dist_dir)
    return {
        "status": "ok" if not problems else "invalid",
        "dist_dir": str(dist_dir),
        "problems": problems,
        "build_id": _find_build_id(settings, dist_dir),
    }
