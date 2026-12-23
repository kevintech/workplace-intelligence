"""Tests for record validation, PII scrubbing, and quarantine."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from wpi.db import apply_migrations
from wpi.validate import apply_validation, evaluate_record


def _seed_company(conn: sqlite3.Connection) -> int:
    cursor = conn.execute(
        """
        INSERT INTO companies (
            slug, display_name, industry, hq_department, status, created_at, updated_at
        ) VALUES ('acme', 'Acme Guatemala', 'otros', 'Guatemala', 'approved', ?, ?)
        """,
        ("2026-12-23T00:00:00Z", "2026-12-23T00:00:00Z"),
    )
    company_id = int(cursor.lastrowid or 0)
    conn.execute(
        """
        INSERT INTO company_aliases (company_id, alias, normalized_alias)
        VALUES (?, 'Acme Guatemala', 'acme')
        """,
        (company_id,),
    )
    conn.commit()
    return company_id


def _insert_record(
    conn: sqlite3.Connection,
    *,
    source_key: str = "curated",
    source_record_id: str,
    body: str,
    company_id: int | None,
    record_type: str = "employee_review",
    guatemala_evidence: str | None = "guatemala",
    consent_basis: str | None = "user consent 2026-12-23",
    title: str | None = None,
    pros: str | None = None,
    cons: str | None = None,
    processing_status: str = "normalized",
) -> int:
    source_row = conn.execute("SELECT id FROM sources WHERE key = ?", (source_key,)).fetchone()
    assert source_row is not None
    now = "2026-12-23T00:00:00Z"
    cursor = conn.execute(
        """
        INSERT INTO records (
            source_id, source_record_id, record_type, company_id, company_hint,
            guatemala_evidence, collected_at, title, body, pros, cons,
            body_sha256, processing_status, publication_eligible,
            consent_basis, provenance, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'Acme Guatemala', ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 'fixture', ?, ?)
        """,
        (
            int(source_row["id"]),
            source_record_id,
            record_type,
            company_id,
            guatemala_evidence,
            now,
            title,
            body,
            pros,
            cons,
            hashlib.sha256(body.encode("utf-8")).hexdigest(),
            processing_status,
            consent_basis,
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


@pytest.fixture()
def seeded_conn(migrated_conn: sqlite3.Connection) -> sqlite3.Connection:
    _seed_company(migrated_conn)
    return migrated_conn


def test_eligible_record_is_approved(seeded_conn: sqlite3.Connection) -> None:
    company_row = seeded_conn.execute("SELECT id FROM companies WHERE slug = 'acme'").fetchone()
    assert company_row is not None
    company_id = int(company_row["id"])
    record_id = _insert_record(
        seeded_conn,
        source_record_id="good-1",
        company_id=company_id,
        body=(
            "Trabajé dos años en Acme Guatemala y el ambiente laboral fue muy bueno; "
            "las prestaciones de ley se pagaron puntual."
        ),
    )

    result = evaluate_record(seeded_conn, record_id)
    assert result.eligible is True
    assert result.reasons == []
    assert result.quarantine_reasons == []

    stats = apply_validation(seeded_conn)
    assert stats["approved"] == 1
    assert stats["quarantined"] == 0

    row = seeded_conn.execute(
        "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    assert row is not None
    assert row["processing_status"] == "approved"
    assert row["publication_eligible"] == 1

    publication = seeded_conn.execute(
        "SELECT record_id, company_id, public_payload, policy_version "
        "FROM publication_records WHERE record_id = ?",
        (record_id,),
    ).fetchone()
    assert publication is not None
    assert int(publication["company_id"]) == company_id
    assert publication["public_payload"] == "{}"
    assert publication["policy_version"] == "policy-v1"


def test_no_company_is_not_eligible(seeded_conn: sqlite3.Connection) -> None:
    record_id = _insert_record(
        seeded_conn,
        source_record_id="no-company",
        company_id=None,
        body=(
            "Trabajé en una empresa de Guatemala con buen ambiente laboral "
            "y prestaciones puntuales."
        ),
    )
    result = evaluate_record(seeded_conn, record_id)
    assert result.eligible is False
    assert "no_company" in result.reasons

    stats = apply_validation(seeded_conn)
    assert stats["validated"] == 1
    row = seeded_conn.execute(
        "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    assert row is not None
    assert row["processing_status"] == "validated"
    assert row["publication_eligible"] == 0


def test_sensitive_record_is_quarantined(seeded_conn: sqlite3.Connection) -> None:
    company_row = seeded_conn.execute("SELECT id FROM companies WHERE slug = 'acme'").fetchone()
    assert company_row is not None
    company_id = int(company_row["id"])
    record_id = _insert_record(
        seeded_conn,
        source_record_id="sensitive-1",
        company_id=company_id,
        body=(
            "En Acme Guatemala hubo acoso laboral por parte de mi jefe durante "
            "varios meses y nadie hizo nada."
        ),
    )
    result = evaluate_record(seeded_conn, record_id)
    assert result.eligible is False
    assert result.quarantine_reasons
    assert any("acoso" in reason for reason in result.quarantine_reasons)

    stats = apply_validation(seeded_conn)
    assert stats["quarantined"] == 1
    row = seeded_conn.execute(
        "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    assert row is not None
    assert row["processing_status"] == "quarantined"
    assert row["publication_eligible"] == 0

    queue_row = seeded_conn.execute(
        "SELECT reason, status FROM moderation_queue WHERE record_id = ?",
        (record_id,),
    ).fetchone()
    assert queue_row is not None
    assert queue_row["status"] == "open"
    assert "acoso" in str(queue_row["reason"])


def test_short_body_is_not_eligible(seeded_conn: sqlite3.Connection) -> None:
    company_row = seeded_conn.execute("SELECT id FROM companies WHERE slug = 'acme'").fetchone()
    assert company_row is not None
    company_id = int(company_row["id"])
    record_id = _insert_record(
        seeded_conn,
        source_record_id="short-1",
        company_id=company_id,
        body="Muy bueno en Guatemala.",
    )
    result = evaluate_record(seeded_conn, record_id)
    assert result.eligible is False
    assert "body_too_short" in result.reasons

    apply_validation(seeded_conn)
    row = seeded_conn.execute(
        "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    assert row is not None
    assert row["processing_status"] == "validated"
    assert row["publication_eligible"] == 0


def test_pii_is_scrubbed_and_record_withheld(seeded_conn: sqlite3.Connection) -> None:
    company_row = seeded_conn.execute("SELECT id FROM companies WHERE slug = 'acme'").fetchone()
    assert company_row is not None
    company_id = int(company_row["id"])
    record_id = _insert_record(
        seeded_conn,
        source_record_id="pii-1",
        company_id=company_id,
        body=(
            "Trabajé en Acme Guatemala; escribí a juan.perez@example.com para "
            "pedir mi constancia laboral y el ambiente fue bueno."
        ),
        title="Contacto juan.perez@example.com",
    )
    stats = apply_validation(seeded_conn)
    assert stats["scrubbed"] == 1
    # Records containing PII are scrubbed for private storage but never auto-published:
    # placeholder text ("[EMAIL]") must not reach published excerpts.
    assert stats["approved"] == 0
    assert stats["validated"] == 1
    row = seeded_conn.execute(
        "SELECT processing_status, publication_eligible, body, title FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    assert row is not None
    assert row["processing_status"] == "validated"
    assert row["publication_eligible"] == 0
    assert "juan.perez@example.com" not in str(row["body"])
    assert "[EMAIL]" in str(row["body"])
    assert "juan.perez@example.com" not in str(row["title"])


def test_negative_record_type_and_missing_consent_are_not_approved(
    seeded_conn: sqlite3.Connection,
) -> None:
    company_row = seeded_conn.execute("SELECT id FROM companies WHERE slug = 'acme'").fetchone()
    assert company_row is not None
    company_id = int(company_row["id"])
    ad_id = _insert_record(
        seeded_conn,
        source_record_id="ad-1",
        company_id=company_id,
        record_type="job_ad",
        body=(
            "Buscamos agentes para nuestro call center en Guatemala con salario "
            "competitivo y beneficios atractivos."
        ),
    )
    no_consent_id = _insert_record(
        seeded_conn,
        source_record_id="noconsent-1",
        company_id=company_id,
        consent_basis=None,
        body=(
            "Trabajé en Acme Guatemala y considero que el ambiente laboral es "
            "bastante estable y agradable."
        ),
    )
    apply_validation(seeded_conn)
    for record_id in (ad_id, no_consent_id):
        row = seeded_conn.execute(
            "SELECT processing_status, publication_eligible FROM records WHERE id = ?",
            (record_id,),
        ).fetchone()
        assert row is not None
        assert row["processing_status"] == "validated"
        assert row["publication_eligible"] == 0
