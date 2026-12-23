"""Tests for SQLite connections, migrations, seeds, and backups."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wpi.db import (
    apply_migrations,
    backup_db,
    connect,
    current_version,
    prune_backups,
)

EXPECTED_TABLES = {
    "schema_migrations",
    "companies",
    "company_aliases",
    "sources",
    "source_policies",
    "discovered_urls",
    "crawl_jobs",
    "raw_documents",
    "records",
    "record_topics",
    "company_metrics",
    "moderation_queue",
    "publication_records",
    "corrections",
    "processing_runs",
    "deployments",
}

EXPECTED_INDEXES = {
    "idx_records_company_publication",
    "idx_records_source_published",
    "idx_records_body_sha256",
    "idx_records_processing_status",
    "idx_company_aliases_normalized",
    "idx_discovered_urls_status_next_crawl",
    "idx_record_topics_topic_record",
    "idx_publication_records_company",
}


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {str(row["name"]) for row in rows}


def test_connect_sets_pragmas_and_row_factory(db_path: Path) -> None:
    conn = connect(db_path)
    try:
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_migrate_empty_db_creates_schema_and_seeds(
    db_path: Path, migrations_dir: Path
) -> None:
    conn = connect(db_path)
    try:
        assert current_version(conn) == 0
        assert _tables(conn) == set()

        applied = apply_migrations(conn, migrations_dir)

        assert applied == [1]
        assert current_version(conn) == 1
        assert EXPECTED_TABLES <= _tables(conn)
        assert EXPECTED_INDEXES <= {
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }

        migration_rows = conn.execute(
            "SELECT version, name, applied_at FROM schema_migrations"
        ).fetchall()
        assert len(migration_rows) == 1
        assert migration_rows[0]["version"] == 1
        assert migration_rows[0]["name"] == "0001_init.sql"
        assert migration_rows[0]["applied_at"].endswith("Z")

        sources = {
            row["key"]: row
            for row in conn.execute(
                "SELECT s.id, s.key, s.kind, s.adapter, s.enabled, p.status, "
                "p.collection_basis, p.reuse_basis, p.robots_url, p.tos_url, p.notes, "
                "p.tos_verdict "
                "FROM sources s JOIN source_policies p ON p.source_id = s.id"
            ).fetchall()
        }
        assert set(sources) == {"curated", "reddit_guatemala", "computrabajo_gt"}

        curated = sources["curated"]
        assert curated["kind"] == "curated"
        assert curated["adapter"] == "curated_import"
        assert curated["enabled"] == 1
        assert curated["status"] == "approved"
        assert curated["collection_basis"] == (
            "User-provided data with documented consent_basis per row"
        )
        assert curated["reuse_basis"] == (
            "Rights held by project owner (consent_basis recorded per record)"
        )

        reddit = sources["reddit_guatemala"]
        assert reddit["kind"] == "social"
        assert reddit["adapter"] == "reddit_api"
        assert reddit["enabled"] == 0
        assert reddit["status"] == "pending"
        assert reddit["robots_url"] == "https://www.reddit.com/robots.txt"
        assert reddit["tos_url"] == "https://www.reddit.com/policies/user-agreement"
        assert reddit["collection_basis"] == (
            "Official Reddit Data API (OAuth), non-commercial, 100 QPM"
        )
        assert reddit["reuse_basis"] == (
            "Reddit Data API terms: attribution + deletion handling"
        )
        assert "HTML scraping prohibited" in reddit["notes"]

        computrabajo = sources["computrabajo_gt"]
        assert computrabajo["kind"] == "job_board"
        assert computrabajo["adapter"] == "computrabajo"
        assert computrabajo["enabled"] == 0
        assert computrabajo["status"] == "prohibited"
        assert computrabajo["robots_url"] == "https://gt.computrabajo.com/robots.txt"
        assert computrabajo["tos_url"] == "https://gt.computrabajo.com/avisolegal/"
        assert "ToS prohibits robot/crawler copying" in computrabajo["tos_verdict"]
        assert computrabajo["collection_basis"] == (
            "None — blocked pending written permission"
        )
        assert computrabajo["reuse_basis"] == "None"
        assert computrabajo["notes"] == (
            "Do not enable without written permission from DGNET/Computrabajo"
        )
    finally:
        conn.close()


def test_migrations_are_idempotent(db_path: Path, migrations_dir: Path) -> None:
    conn = connect(db_path)
    try:
        first = apply_migrations(conn, migrations_dir)
        second = apply_migrations(conn, migrations_dir)

        assert first == [1]
        assert second == []
        assert current_version(conn) == 1
        assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM source_policies").fetchone()[0] == 3
    finally:
        conn.close()


def test_migration_runner_applies_numbered_files_in_order(tmp_root: Path) -> None:
    migrations = tmp_root / "migrations"
    migrations.mkdir()
    (migrations / "0001_base.sql").write_text(
        "CREATE TABLE schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL);\n"
        "CREATE TABLE alpha (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )
    (migrations / "0002_extra.sql").write_text(
        "CREATE TABLE beta (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )
    conn = connect(tmp_root / "runner.sqlite3")
    try:
        assert apply_migrations(conn, migrations) == [1, 2]
        assert current_version(conn) == 2
        assert "alpha" in _tables(conn)
        assert "beta" in _tables(conn)
        assert apply_migrations(conn, migrations) == []
        versions = [
            row["version"]
            for row in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
        assert versions == [1, 2]
    finally:
        conn.close()


def test_schema_constraints_and_foreign_keys(db_path: Path, migrations_dir: Path) -> None:
    conn = connect(db_path)
    try:
        apply_migrations(conn, migrations_dir)
        now = "2026-12-23T18:00:00Z"
        conn.execute(
            "INSERT INTO companies (slug, display_name, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            ("example-gt", "Example GT", now, now),
        )
        company_id = conn.execute(
            "SELECT id FROM companies WHERE slug = ?", ("example-gt",)
        ).fetchone()["id"]
        assert conn.execute(
            "SELECT status, industry FROM companies WHERE id = ?", (company_id,)
        ).fetchone()[:] == ("pending_review", "otros")

        try:
            conn.execute(
                "INSERT INTO companies (slug, display_name, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("bad-status", "Bad", "invalid", now, now),
            )
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("invalid company status should fail CHECK constraint")

        try:
            conn.execute(
                "INSERT INTO discovered_urls "
                "(source_id, url, canonical_url, discovered_at) VALUES (?, ?, ?, ?)",
                (999999, "https://example.com", "https://example.com", now),
            )
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("foreign key constraint should reject invalid source_id")
    finally:
        conn.close()


def test_backup_creates_restorable_file(
    db_path: Path, migrations_dir: Path, tmp_root: Path
) -> None:
    conn = connect(db_path)
    try:
        apply_migrations(conn, migrations_dir)
        conn.execute(
            "INSERT INTO companies (slug, display_name, created_at, updated_at) "
            "VALUES (?, ?, ?, ?)",
            ("backup-check", "Backup Check", "2026-12-23T18:00:00Z", "2026-12-23T18:00:00Z"),
        )
        conn.commit()

        backups_dir = tmp_root / "backups"
        backup_path = backup_db(conn, backups_dir)

        assert backup_path.parent == backups_dir
        assert re.fullmatch(r"wpi-\d{8}-\d{6}\.sqlite3", backup_path.name)
        assert backup_path.is_file()
        assert backup_path.stat().st_size > 0
    finally:
        conn.close()

    restored = sqlite3.connect(backup_path)
    try:
        row = restored.execute(
            "SELECT display_name FROM companies WHERE slug = ?", ("backup-check",)
        ).fetchone()
        assert row is not None
        assert row[0] == "Backup Check"
    finally:
        restored.close()


def test_prune_backups_keeps_latest_per_recent_day(tmp_root: Path) -> None:
    backups = tmp_root / "backups"
    backups.mkdir()
    now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)

    old_10 = backups / f"wpi-{(now - timedelta(days=10)).strftime('%Y%m%d-%H%M%S')}.sqlite3"
    old_3 = backups / f"wpi-{(now - timedelta(days=3)).strftime('%Y%m%d-%H%M%S')}.sqlite3"
    later_3 = backups / (
        f"wpi-{(now - timedelta(days=3) + timedelta(minutes=5)).strftime('%Y%m%d-%H%M%S')}"
        ".sqlite3"
    )
    keep_1 = backups / f"wpi-{(now - timedelta(days=1)).strftime('%Y%m%d-%H%M%S')}.sqlite3"
    keep_0 = backups / f"wpi-{now.strftime('%Y%m%d-%H%M%S')}.sqlite3"
    for path in (old_10, old_3, later_3, keep_1, keep_0):
        path.write_bytes(b"fake")
    unrelated = backups / "notes.txt"
    unrelated.write_text("keep me", encoding="utf-8")

    removed = prune_backups(backups, keep_daily=3)

    assert unrelated.exists()
    assert set(removed) == {old_10, old_3}
    assert not old_10.exists()
    assert not old_3.exists()
    assert sorted(p.name for p in backups.glob("wpi-*.sqlite3")) == sorted(
        p.name for p in (later_3, keep_1, keep_0)
    )
