"""Tests for company metric computation and thresholds."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from wpi.config import Thresholds
from wpi.db import apply_migrations
from wpi.metrics import compute_company_metrics


def _seed_company(conn: sqlite3.Connection) -> tuple[int, int]:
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
    conn.commit()
    return company_id, int(source_row["id"])


def _insert_record(
    conn: sqlite3.Connection,
    *,
    source_id: int,
    company_id: int,
    source_record_id: str,
    processing_status: str = "published",
    source_rating: float | None = None,
    rating_scale: str | None = None,
    normalized_rating: float | None = None,
    topics: list[tuple[str, float | None]] | None = None,
) -> int:
    now = "2026-12-23T00:00:00Z"
    body = f"Reseña sintética {source_record_id} sobre el ambiente laboral en Guatemala."
    cursor = conn.execute(
        """
        INSERT INTO records (
            source_id, source_record_id, record_type, company_id, company_hint,
            guatemala_evidence, collected_at, body, body_sha256,
            source_rating, rating_scale, normalized_rating,
            processing_status, publication_eligible, consent_basis, provenance,
            created_at, updated_at
        ) VALUES (?, ?, 'employee_review', ?, 'Acme Guatemala', 'guatemala', ?, ?, ?,
                  ?, ?, ?, ?, 1, 'consent', 'fixture', ?, ?)
        """,
        (
            source_id,
            source_record_id,
            company_id,
            now,
            body,
            hashlib.sha256(body.encode("utf-8")).hexdigest(),
            source_rating,
            rating_scale,
            normalized_rating,
            processing_status,
            now,
            now,
        ),
    )
    record_id = int(cursor.lastrowid or 0)
    for topic, sentiment in topics or []:
        conn.execute(
            """
            INSERT INTO record_topics (record_id, topic, sentiment, confidence, matched_terms)
            VALUES (?, ?, ?, 0.8, '[]')
            """,
            (record_id, topic, sentiment),
        )
    conn.commit()
    return record_id


@pytest.fixture()
def migrated_conn(conn: sqlite3.Connection, migrations_dir: Path) -> sqlite3.Connection:
    apply_migrations(conn, migrations_dir)
    return conn


def test_metrics_counts_topics_and_thresholds(migrated_conn: sqlite3.Connection) -> None:
    company_id, source_id = _seed_company(migrated_conn)
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        source_record_id="r1",
        processing_status="published",
        source_rating=4.0,
        rating_scale="1-5",
        topics=[("salario", 0.5), ("acoso_laboral", 0.1)],
    )
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        source_record_id="r2",
        processing_status="published",
        source_rating=5.0,
        rating_scale="1-5",
        topics=[("salario", 0.25), ("acoso_laboral", 0.2)],
    )
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        source_record_id="r3",
        processing_status="approved",
        source_rating=3.0,
        rating_scale="1-5",
        topics=[("salario", 0.75)],
    )
    _insert_record(
        migrated_conn,
        source_id=source_id,
        company_id=company_id,
        source_record_id="r4",
        processing_status="approved",
        source_rating=4.0,
        rating_scale="1-5",
    )

    metrics = compute_company_metrics(
        migrated_conn,
        company_id,
        algorithm_version="topics-v1",
        thresholds=Thresholds(),
    )
    assert metrics["record_count"] == 4.0
    assert metrics["published_count"] == 2.0
    assert metrics["source.curated.count"] == 4.0
    assert metrics["topic.salario"] == 3.0
    assert metrics["sentiment.salario"] == pytest.approx(0.5)
    # Rare topic (< min_n_topic=3) and insufficient ratings (< min_n_rating=5) omitted.
    assert "topic.acoso_laboral" not in metrics
    assert "sentiment.acoso_laboral" not in metrics
    assert "rating.mean" not in metrics

    rows = migrated_conn.execute(
        "SELECT metric_key, value, n FROM company_metrics WHERE company_id = ? "
        "AND algorithm_version = 'topics-v1' ORDER BY metric_key",
        (company_id,),
    ).fetchall()
    assert len(rows) == len(metrics)
    by_key = {str(row["metric_key"]): (float(row["value"]), int(row["n"])) for row in rows}
    assert by_key["topic.salario"] == (3.0, 3)
    assert by_key["sentiment.salario"][1] == 3

    # Recomputing replaces rows for the same company/algorithm version.
    compute_company_metrics(
        migrated_conn,
        company_id,
        algorithm_version="topics-v1",
        thresholds=Thresholds(),
    )
    count = migrated_conn.execute(
        "SELECT COUNT(*) AS c FROM company_metrics WHERE company_id = ?",
        (company_id,),
    ).fetchone()
    assert count is not None
    assert int(count["c"]) == len(rows)


def test_rating_mean_normalizes_ten_point_scale(migrated_conn: sqlite3.Connection) -> None:
    company_id, source_id = _seed_company(migrated_conn)
    ratings = [8.0, 10.0, 6.0, 8.0, 10.0]
    for index, rating in enumerate(ratings, start=1):
        _insert_record(
            migrated_conn,
            source_id=source_id,
            company_id=company_id,
            source_record_id=f"rate-{index}",
            processing_status="published",
            source_rating=rating,
            rating_scale="1-10",
        )
    metrics = compute_company_metrics(
        migrated_conn,
        company_id,
        algorithm_version="topics-v1",
        thresholds=Thresholds(),
    )
    assert metrics["rating.mean"] == pytest.approx(4.2)
    row = migrated_conn.execute(
        "SELECT value, n FROM company_metrics WHERE company_id = ? AND metric_key = 'rating.mean'",
        (company_id,),
    ).fetchone()
    assert row is not None
    assert float(row["value"]) == pytest.approx(4.2)
    assert int(row["n"]) == 5
