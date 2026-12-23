"""Tests for SimHash near-duplicate detection and marking."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from wpi.db import apply_migrations
from wpi.dedupe import find_near_duplicates, hamming, mark_duplicates, simhash64


def _seed_company_and_source(conn: sqlite3.Connection) -> tuple[int, int]:
    cursor = conn.execute(
        """
        INSERT INTO companies (
            slug, display_name, industry, hq_department, status, created_at, updated_at
        ) VALUES ('acme', 'Acme Guatemala', 'otros', 'Guatemala', 'approved', ?, ?)
        """,
        ("2026-12-23T00:00:00Z", "2026-12-23T00:00:00Z"),
    )
    company_id = int(cursor.lastrowid or 0)
    source_row = conn.execute("SELECT id FROM sources WHERE key = 'curated'").fetchone()
    assert source_row is not None
    source_id = int(source_row["id"])
    conn.commit()
    return company_id, source_id


def _insert_record(
    conn: sqlite3.Connection,
    *,
    source_id: int,
    company_id: int | None,
    body: str,
    record_type: str = "employee_review",
    processing_status: str = "classified",
) -> int:
    now = "2026-12-23T00:00:00Z"
    sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    max_row = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 AS n FROM records").fetchone()
    assert max_row is not None
    next_id = int(max_row["n"])
    cursor = conn.execute(
        """
        INSERT INTO records (
            source_id, source_record_id, record_type, company_id, company_hint,
            guatemala_evidence, collected_at, body, body_sha256, simhash,
            processing_status, publication_eligible, consent_basis, provenance,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'guatemala', ?, ?, ?, ?, ?, 0, 'consent', 'fixture', ?, ?)
        """,
        (
            source_id,
            f"rec-{next_id}-{sha[:12]}",
            record_type,
            company_id,
            "Acme Guatemala",
            now,
            body,
            sha,
            format(simhash64(body), "x"),
            processing_status,
            now,
            now,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid or 0)


@pytest.fixture()
def migrated_conn(conn: sqlite3.Connection, migrations_dir: Path) -> sqlite3.Connection:
    apply_migrations(conn, migrations_dir)
    return conn


def test_simhash64_deterministic_and_hamming() -> None:
    text = "El ambiente laboral es bueno y el horario es flexible."
    a = simhash64(text)
    b = simhash64(text)
    assert a == b
    assert 0 <= a < (1 << 64)
    assert hamming(a, b) == 0
    other = simhash64("La empresa paga tarde y hay mucha rotación de personal.")
    assert other != a
    assert hamming(a, other) > 0
    assert hamming(a, other) == hamming(other, a)
    assert simhash64("") == 0


def test_exact_and_near_duplicates_found_unique_kept(migrated_conn: sqlite3.Connection) -> None:
    company_id, source_id = _seed_company_and_source(migrated_conn)
    body = "El ambiente laboral en esta empresa es bueno y respetuoso con el personal."
    keep_id = _insert_record(
        migrated_conn, source_id=source_id, company_id=company_id, body=body
    )
    exact_dup_id = _insert_record(
        migrated_conn, source_id=source_id, company_id=company_id, body=body
    )
    near_dup_id = _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        body="El ambiente laboral en esta empresa es bueno y muy respetuoso con el personal.",
    )
    unique_id = _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        body="Pagaban tarde y los turnos rotativos eran agotadores cada semana.",
    )

    pairs = find_near_duplicates(migrated_conn, max_hamming=3)
    duplicates = {dup for _, dup in pairs}
    assert exact_dup_id in duplicates
    assert near_dup_id in duplicates
    assert unique_id not in duplicates
    assert all(keep == keep_id for keep, _ in pairs)

    marked = mark_duplicates(migrated_conn, pairs)
    assert marked == len(pairs)
    for duplicate_id in duplicates:
        row = migrated_conn.execute(
            "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
            (duplicate_id,),
        ).fetchone()
        assert row is not None
        assert row["processing_status"] == "rejected"
        assert row["publication_eligible"] == 0
    keep_row = migrated_conn.execute(
        "SELECT processing_status FROM records WHERE id = ?", (keep_id,)
    ).fetchone()
    assert keep_row is not None
    assert keep_row["processing_status"] == "classified"

    queue_rows = migrated_conn.execute(
        "SELECT record_id, reason FROM moderation_queue WHERE record_id IN (?, ?)",
        (exact_dup_id, near_dup_id),
    ).fetchall()
    assert len(queue_rows) == len(duplicates)
    assert all(str(row["reason"]).startswith("duplicate of record") for row in queue_rows)

    assert find_near_duplicates(migrated_conn, max_hamming=3) == []


def test_duplicates_only_within_same_company_and_type(migrated_conn: sqlite3.Connection) -> None:
    company_id, source_id = _seed_company_and_source(migrated_conn)
    other_cursor = migrated_conn.execute(
        """
        INSERT INTO companies (
            slug, display_name, industry, hq_department, status, created_at, updated_at
        ) VALUES ('other', 'Otra Guatemala', 'otros', 'Guatemala', 'approved', ?, ?)
        """,
        ("2026-12-23T00:00:00Z", "2026-12-23T00:00:00Z"),
    )
    other_company_id = int(other_cursor.lastrowid or 0)
    migrated_conn.commit()

    body = "El ambiente laboral en esta empresa es bueno y respetuoso con el personal."
    _insert_record(migrated_conn, source_id=source_id, company_id=company_id, body=body)
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=other_company_id,
        body=body,
    )
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        body=body,
        record_type="salary_report",
    )
    assert find_near_duplicates(migrated_conn, max_hamming=3) == []
