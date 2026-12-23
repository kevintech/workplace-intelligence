"""Tests for the curated import adapter."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest

from wpi.adapters import CuratedImportAdapter
from wpi.compliance import SourceNotAllowed, set_policy_status
from wpi.config import Settings
from wpi.db import apply_migrations
from wpi.extract.dates_es import normalize_text

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture()
def migrated_conn(conn: sqlite3.Connection, migrations_dir: Path) -> sqlite3.Connection:
    apply_migrations(conn, migrations_dir)
    return conn


def _inbox(settings: Settings, *fixture_names: str) -> Path:
    inbox = settings.data_dir / "imports"
    inbox.mkdir(parents=True, exist_ok=True)
    for name in fixture_names:
        shutil.copyfile(FIXTURES_DIR / name, inbox / name)
    return inbox


def test_csv_import_valid_rows(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    inbox = _inbox(settings, "curated_sample.csv")
    adapter = CuratedImportAdapter()

    result = adapter.import_records(migrated_conn, inbox, settings)

    assert result.source_key == "curated"
    assert result.seen == 3
    assert result.imported == 3
    assert result.rejected == 0
    assert result.errors == []

    rows = migrated_conn.execute("SELECT * FROM records ORDER BY id").fetchall()
    assert len(rows) == 3
    for row in rows:
        assert row["processing_status"] == "extracted"
        assert row["publication_eligible"] == 0
        assert row["consent_basis"]
        assert row["provenance"]
        assert row["body"].startswith("[SINTÉTICO]")
        assert row["collected_at"].endswith("Z")
        assert row["body_sha256"] == hashlib.sha256(
            normalize_text(row["body"]).encode("utf-8")
        ).hexdigest()

    first = rows[0]
    assert first["source_record_id"] == "sample-es-001"
    assert first["company_hint"] == "Banco Industrial"
    assert first["record_type"] == "employee_review"
    assert first["source_rating"] == 4.0
    assert first["rating_scale"] == "1-5"
    assert first["recommends"] == 1
    assert first["published_at"] == "2025-01-03"

    second = rows[1]
    expected_default_id = hashlib.sha256(second["body"].encode("utf-8")).hexdigest()[:16]
    assert second["source_record_id"] == expected_default_id
    assert second["source_rating"] is None
    assert second["recommends"] == 0
    assert second["record_type"] == "former_employee_review"

    third = rows[2]
    assert third["source_record_id"] == "sample-es-003"
    assert third["url"] is None
    assert third["source_rating"] == 4.5
    assert third["recommends"] == 1


def test_missing_consent_basis_or_provenance_rejected(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    inbox = settings.data_dir / "imports"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "partial.csv").write_text(
        "body,source_record_id,consent_basis,provenance\n"
        "[SINTÉTICO] Fila sin consentimiento,no-consent,,\"origen autorizado\"\n"
        "[SINTÉTICO] Fila sin procedencia,no-prov,\"consentimiento escrito\",\n"
        "[SINTÉTICO] Fila válida con ambos campos,ok-1,\"consentimiento escrito\","
        "\"correo autorizado\"\n",
        encoding="utf-8",
    )

    result = CuratedImportAdapter().import_records(migrated_conn, inbox, settings)

    assert result.seen == 3
    assert result.imported == 1
    assert result.rejected == 2
    assert result.errors == ["missing consent_basis/provenance"] * 2
    count = migrated_conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    assert count == 1
    row = migrated_conn.execute("SELECT * FROM records").fetchone()
    assert row["source_record_id"] == "ok-1"


def test_reimport_is_idempotent(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    inbox = _inbox(settings, "curated_sample.csv")
    adapter = CuratedImportAdapter()

    first = adapter.import_records(migrated_conn, inbox, settings)
    second = adapter.import_records(migrated_conn, inbox, settings)

    assert first.imported == 3
    assert second.seen == 3
    assert second.imported == 0
    assert second.rejected == 0
    assert second.errors == []
    count = migrated_conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    assert count == 3


def test_json_import_works(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    inbox = _inbox(settings, "curated_sample.json")
    result = CuratedImportAdapter().import_records(migrated_conn, inbox, settings)

    assert result.seen == 2
    assert result.imported == 2
    assert result.rejected == 0
    assert result.errors == []

    rows = migrated_conn.execute(
        "SELECT * FROM records ORDER BY source_record_id"
    ).fetchall()
    assert len(rows) == 2
    by_id = {row["source_record_id"]: row for row in rows}
    full = by_id["sample-json-001"]
    assert full["record_type"] == "former_employee_review"
    assert full["source_rating"] == 4.0
    assert full["recommends"] == 1
    assert full["published_at"] == "2025-02-10"

    minimal = next(row for sid, row in by_id.items() if sid != "sample-json-001")
    expected_id = hashlib.sha256(minimal["body"].encode("utf-8")).hexdigest()[:16]
    assert minimal["source_record_id"] == expected_id
    assert minimal["record_type"] == "unclear"
    assert minimal["collected_at"].endswith("Z")


def test_import_refused_when_policy_not_approved(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    inbox = _inbox(settings, "curated_sample.csv")
    set_policy_status(migrated_conn, "curated", "pending", reviewer="tester")

    with pytest.raises(SourceNotAllowed):
        CuratedImportAdapter().import_records(migrated_conn, inbox, settings)

    count = migrated_conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    assert count == 0
