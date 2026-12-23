"""SQLite connection, migration, and backup helpers."""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_MIGRATION_FILE_RE = re.compile(r"^(\d{4})_.+\.sql$")
_BACKUP_FILE_RE = re.compile(r"^wpi-(\d{8})-(\d{6})\.sqlite3$")


def utc_now_iso() -> str:
    """Return the current UTC timestamp as an ISO-8601 ``Z`` string."""

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(db_path: Path | str) -> sqlite3.Connection:
    """Open a SQLite connection with row factory, WAL, and foreign keys enabled."""

    db_str = str(db_path)
    if db_str != ":memory:" and not db_str.startswith("file:"):
        Path(db_str).expanduser().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_str)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def current_version(conn: sqlite3.Connection) -> int:
    """Return the migration version tracked in ``PRAGMA user_version``."""

    row = conn.execute("PRAGMA user_version").fetchone()
    if row is None:
        return 0
    return int(row[0])


def _applied_versions(conn: sqlite3.Connection) -> set[int]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if exists is None:
        return set()
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {int(row["version"]) for row in rows}


def apply_migrations(conn: sqlite3.Connection, migrations_dir: Path) -> list[int]:
    """Apply pending ``NNNN_*.sql`` migrations in order and return their versions."""

    if not migrations_dir.is_dir():
        raise FileNotFoundError(f"migrations directory not found: {migrations_dir}")

    migration_files: list[tuple[int, Path]] = []
    for path in sorted(migrations_dir.glob("*.sql"), key=lambda item: item.name):
        match = _MIGRATION_FILE_RE.match(path.name)
        if match is not None:
            migration_files.append((int(match.group(1)), path))

    applied = _applied_versions(conn)
    tracked_version = current_version(conn)
    newly_applied: list[int] = []

    for version, path in migration_files:
        if version in applied:
            logger.debug("Skipping applied migration %s", path.name)
            continue

        sql = path.read_text(encoding="utf-8")
        now = utc_now_iso()
        escaped_name = path.name.replace("'", "''")
        target_version = max(tracked_version, version)
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{sql}\n"
            "INSERT INTO schema_migrations(version, name, applied_at) "
            f"VALUES ({version}, '{escaped_name}', '{now}');\n"
            f"PRAGMA user_version = {target_version};\n"
            "COMMIT;\n"
        )
        try:
            conn.executescript(script)
        except Exception:
            conn.rollback()
            raise

        applied.add(version)
        tracked_version = target_version
        newly_applied.append(version)
        logger.info("Applied migration %s", path.name)

    return newly_applied


def backup_db(conn: sqlite3.Connection, backups_dir: Path) -> Path:
    """Back up ``conn`` into ``backups_dir`` using SQLite's online backup API."""

    backups_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    destination = backups_dir / f"wpi-{timestamp}.sqlite3"
    target = sqlite3.connect(destination)
    try:
        conn.backup(target)
    finally:
        target.close()
    return destination


def prune_backups(backups_dir: Path, keep_daily: int = 14) -> list[Path]:
    """Delete old timestamped backups, keeping the latest for each of N recent days."""

    if not backups_dir.is_dir():
        return []

    backups_by_day: dict[date, list[tuple[datetime, Path]]] = {}
    all_backups: list[Path] = []
    for path in sorted(backups_dir.iterdir(), key=lambda item: item.name):
        if not path.is_file():
            continue
        match = _BACKUP_FILE_RE.match(path.name)
        if match is None:
            continue
        try:
            stamp = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S")
        except ValueError:
            continue
        all_backups.append(path)
        backups_by_day.setdefault(stamp.date(), []).append((stamp, path))

    keep_days = sorted(backups_by_day, reverse=True)[: max(keep_daily, 0)]
    keep_paths: set[Path] = set()
    for day in keep_days:
        latest = max(backups_by_day[day], key=lambda item: item[0])[1]
        keep_paths.add(latest)

    removed: list[Path] = []
    for path in all_backups:
        if path not in keep_paths:
            path.unlink()
            removed.append(path)
    return removed
