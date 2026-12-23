"""Tests for entity resolution and company name normalization."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from wpi.db import apply_migrations
from wpi.resolve import normalize_company_name, resolve_company


def _seed_company(
    conn: sqlite3.Connection,
    *,
    slug: str,
    display_name: str,
    legal_name: str | None = None,
    aliases: list[str] | None = None,
    status: str = "approved",
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO companies (
            slug, display_name, legal_name, industry, hq_department,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, 'otros', 'Guatemala', ?, ?, ?)
        """,
        (
            slug,
            display_name,
            legal_name,
            status,
            "2026-12-23T00:00:00Z",
            "2026-12-23T00:00:00Z",
        ),
    )
    company_id = int(cursor.lastrowid or 0)
    for alias in [display_name, *(aliases or [])]:
        normalized = normalize_company_name(alias)
        if not normalized:
            continue
        try:
            conn.execute(
                """
                INSERT INTO company_aliases (company_id, alias, normalized_alias, alias_type)
                VALUES (?, ?, ?, 'commercial')
                """,
                (company_id, alias, normalized),
            )
        except sqlite3.IntegrityError:
            pass
    conn.commit()
    return company_id


@pytest.fixture()
def migrated_conn(conn: sqlite3.Connection, migrations_dir: Path) -> sqlite3.Connection:
    apply_migrations(conn, migrations_dir)
    return conn


@pytest.fixture()
def seeded_conn(migrated_conn: sqlite3.Connection) -> sqlite3.Connection:
    _seed_company(
        migrated_conn,
        slug="banco-industrial",
        display_name="Banco Industrial",
        legal_name="Banco Industrial, S.A.",
        aliases=["BI", "Banco Industrial Guatemala"],
    )
    _seed_company(
        migrated_conn,
        slug="textiles-maya",
        display_name="Textiles Maya",
        legal_name="Textiles Maya, S.A.",
    )
    _seed_company(
        migrated_conn,
        slug="textiles-mayan",
        display_name="Textiles Mayan",
        legal_name="Textiles Mayan, S.A.",
    )
    _seed_company(
        migrated_conn,
        slug="pending-co",
        display_name="Pendiente Corp",
        status="pending_review",
    )
    return migrated_conn


def test_normalize_company_name_accents_and_suffixes() -> None:
    assert normalize_company_name("Banco Industrial, S.A.") == "banco industrial"
    assert normalize_company_name("Café & Té, S. de R.L.") == "cafe te"
    assert normalize_company_name("Sociedad Anónima Prueba, S.A. de C.V.") == "prueba"
    assert normalize_company_name("Nestlé Guatemala, S.A.") == "nestle"
    assert normalize_company_name("  ") == ""


def test_exact_alias_resolves(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "BI",
        "Trabajé en Guatemala y el ambiente laboral fue bueno.",
    )
    assert company_id is not None
    assert confidence == 1.0
    assert reason == "exact_alias"


def test_suffix_and_accent_normalization_resolves(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "Banco Industrial, S.A.",
        "Prestaciones de ley en Guatemala.",
    )
    assert reason == "exact_alias"
    assert confidence == 1.0
    expected = seeded_conn.execute(
        "SELECT id FROM companies WHERE slug = 'banco-industrial'"
    ).fetchone()
    assert expected is not None
    assert company_id == int(expected["id"])


def test_fuzzy_match_above_threshold(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "Banco Industiral",
        "En Guatemala, el horario fue estable.",
    )
    expected = seeded_conn.execute(
        "SELECT id FROM companies WHERE slug = 'banco-industrial'"
    ).fetchone()
    assert expected is not None
    assert company_id == int(expected["id"])
    assert confidence >= 0.90
    assert reason == "fuzzy_match"


def test_ambiguous_match_returns_none(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "Textiles Mayas",
        "Trabajé en Guatemala, ambiente laboral regular.",
    )
    assert company_id is None
    assert reason == "ambiguous"
    assert confidence > 0.0


def test_no_guatemala_evidence_returns_none(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "Banco Industrial",
        "Excelente ambiente laboral y buen salario.",
    )
    assert company_id is None
    assert confidence == 0.0
    assert reason == "no_guatemala_evidence"


def test_guatemala_department_and_currency_evidence(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "BI",
        "En Quetzaltenango pagaban Q3,500 al mes.",
    )
    assert company_id is not None
    assert confidence == 1.0
    assert reason == "exact_alias"


def test_unapproved_company_is_not_resolved(seeded_conn: sqlite3.Connection) -> None:
    company_id, confidence, reason = resolve_company(
        seeded_conn,
        "Pendiente Corp",
        "Empresa en Guatemala.",
    )
    assert company_id is None
    assert reason in {"no_match", "no_guatemala_evidence"}
    assert confidence < 1.0
