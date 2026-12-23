"""Tests for sanitized public JSON export."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from wpi.config import Settings
from wpi.db import apply_migrations
from wpi.export import export_public
from wpi.models import PublicCompanyPayload

FIXED_TIME = "2026-12-23T00:00:00Z"
LONG_BODY = (
    "Trabajé en Acme Guatemala durante tres años y el ambiente laboral fue respetuoso, "
    "las prestaciones de ley se pagaron puntual y el salario base siempre llegó a tiempo "
    "aunque los horarios de turnos rotativos eran exigentes y la carga operativa crecía "
    "en temporada alta con supervisores presentes en cada jornada diaria."
)


def _seed_company(
    conn: sqlite3.Connection,
    *,
    slug: str,
    display_name: str,
    industry: str = "banca",
    status: str = "approved",
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO companies (
            slug, display_name, legal_name, industry, hq_department, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'Guatemala', ?, ?, ?)
        """,
        (slug, display_name, f"{display_name}, S.A.", industry, status, FIXED_TIME, FIXED_TIME),
    )
    company_id = int(cursor.lastrowid or 0)
    if status == "approved":
        conn.execute(
            """
            INSERT INTO company_aliases (company_id, alias, normalized_alias, alias_type)
            VALUES (?, ?, ?, 'legal')
            """,
            (company_id, f"{display_name}, S.A.", f"{slug}-sa"),
        )
    conn.commit()
    return company_id


def _insert_record(
    conn: sqlite3.Connection,
    *,
    company_id: int,
    source_record_id: str,
    body: str,
    status: str,
    published_at: str | None = "2026-01-01",
    source_rating: float | None = None,
    rating_scale: str | None = None,
    record_type: str = "employee_review",
    topics: list[tuple[str, float | None]] | None = None,
    url: str | None = None,
) -> int:
    source_row = conn.execute("SELECT id FROM sources WHERE key = 'curated'").fetchone()
    assert source_row is not None
    cursor = conn.execute(
        """
        INSERT INTO records (
            source_id, source_record_id, url, record_type, company_id, company_hint,
            guatemala_evidence, published_at, collected_at, body, body_sha256,
            source_rating, rating_scale, processing_status, publication_eligible,
            consent_basis, provenance, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'Acme Guatemala', 'guatemala', ?, ?, ?, ?, ?, ?, ?, 1,
                  'consent', 'fixture', ?, ?)
        """,
        (
            int(source_row["id"]),
            source_record_id,
            url,
            record_type,
            company_id,
            published_at,
            FIXED_TIME,
            body,
            hashlib.sha256(body.encode("utf-8")).hexdigest(),
            source_rating,
            rating_scale,
            status,
            FIXED_TIME,
            FIXED_TIME,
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


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_export_writes_valid_payloads_and_only_published_excerpts(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    acme_id = _seed_company(migrated_conn, slug="acme", display_name="Acme Guatemala")
    empty_id = _seed_company(
        migrated_conn,
        slug="solo-cuarentena",
        display_name="Solo Cuarentena",
    )
    _insert_record(
        migrated_conn,
        company_id=empty_id,
        source_record_id="q-only",
        body=LONG_BODY,
        status="quarantined",
        topics=[("salario", 0.2)],
    )

    # Seven published records plus one approved record to exercise the 5-excerpt cap.
    published_ids: list[int] = []
    for index in range(1, 8):
        body = f"Reseña publicada {index}: {LONG_BODY}"
        if index == 7:
            body = (
                "Mi experiencia en Acme Guatemala fue estable; escribí a "
                "juan.perez@example.com para pedir constancia y el ambiente fue bueno. "
                + LONG_BODY
            )
        record_id = _insert_record(
            migrated_conn,
            company_id=acme_id,
            source_record_id=f"pub-{index}",
            body=body,
            status="published",
            published_at=f"2026-01-{index:02d}",
            source_rating=4.0,
            rating_scale="1-5",
            topics=[("salario", 0.6), ("beneficios", 0.4)],
            url=f"https://example.gt/review/{index}",
        )
        published_ids.append(record_id)
    migrated_conn.execute(
        """
        INSERT INTO record_topics (record_id, topic, sentiment, confidence, matched_terms)
        VALUES (?, 'acoso_laboral', 0.1, 0.7, '[]')
        """,
        (published_ids[0],),
    )
    _insert_record(
        migrated_conn,
        company_id=acme_id,
        source_record_id="approved-only",
        body="APPROVED_ONLY_SECRET esta reseña solo está aprobada y no debe publicarse.",
        status="approved",
        topics=[("salario", 0.5), ("beneficios", 0.5)],
    )
    _insert_record(
        migrated_conn,
        company_id=acme_id,
        source_record_id="quarantined-only",
        body="QUARANTINED_ONLY_SECRET texto en cuarentena que no debe exportarse nunca.",
        status="quarantined",
        topics=[("salario", -0.9)],
    )
    # Create a stale artifact and a stale company page before exporting.
    stale_dir = Path(settings.exports_dir)
    (stale_dir / "companies").mkdir(parents=True, exist_ok=True)
    (stale_dir / "companies" / "stale.json").write_text("{}", encoding="utf-8")
    (stale_dir / "stale.txt").write_text("old", encoding="utf-8")
    (stale_dir / "companies" / "solo-cuarentena.json").write_text("{}", encoding="utf-8")

    manifest = export_public(migrated_conn, settings)

    assert not (stale_dir / "stale.txt").exists()
    assert not (stale_dir / "companies" / "stale.json").exists()
    assert not (stale_dir / "companies" / "solo-cuarentena.json").exists()

    company_path = stale_dir / "companies" / "acme.json"
    assert company_path.is_file()
    raw_company = company_path.read_text(encoding="utf-8")
    payload = PublicCompanyPayload.model_validate(json.loads(raw_company))
    assert payload.slug == "acme"
    assert payload.display_name == "Acme Guatemala"
    assert payload.legal_name == "Acme Guatemala, S.A."
    assert payload.aliases == ["Acme Guatemala, S.A."]
    assert payload.industry == "banca"
    assert payload.hq_department == "Guatemala"
    assert payload.record_count == 8
    assert payload.published_count == 7
    assert payload.methodology_version == settings.algorithm_version
    assert payload.policy_version == settings.policy_version
    assert payload.source_breakdown[0].source_key == "curated"
    assert payload.source_breakdown[0].count == 8

    # Excerpts: max 5, <= max_excerpt_words, only published records, deduped.
    assert len(payload.excerpts) == 5
    assert all(
        excerpt.word_count <= settings.thresholds.max_excerpt_words
        for excerpt in payload.excerpts
    )
    assert all(
        len(excerpt.text.split()) <= settings.thresholds.max_excerpt_words
        for excerpt in payload.excerpts
    )
    assert "APPROVED_ONLY_SECRET" not in raw_company
    assert "QUARANTINED_ONLY_SECRET" not in raw_company
    assert "juan.perez@example.com" not in raw_company
    assert "[EMAIL]" in raw_company
    # The full long body must not leak; excerpts are truncated.
    assert LONG_BODY not in raw_company
    excerpt_texts = [excerpt.text for excerpt in payload.excerpts]
    assert len(excerpt_texts) == len(set(excerpt_texts))

    # Topics respect thresholds; one-off acoso_laboral is omitted.
    topic_names = {topic.topic for topic in payload.topics}
    assert "salario" in topic_names
    assert "acoso_laboral" not in topic_names
    salario = next(topic for topic in payload.topics if topic.topic == "salario")
    assert salario.n == 8
    assert salario.positive_n == 8
    assert salario.negative_n == 0
    assert salario.sentiment is not None
    assert "salario" in payload.themes["positive"]

    # Ratings present because n >= min_n_rating (7 published? 8 active records without ratings
    # only 7 have ratings, threshold is 5).
    assert payload.ratings["n"] == 7
    assert payload.ratings["by_source"][0]["source_key"] == "curated"

    # Index, industries, sources, manifest.
    index = _read_json(stale_dir / "companies.index.json")
    assert isinstance(index, list)
    assert len(index) == 1
    assert index[0]["slug"] == "acme"
    assert index[0]["published_count"] == 7

    industries = _read_json(stale_dir / "industries.json")
    assert industries["counts"] == {"banca": 1}
    assert industries["industries"][0]["companies"] == ["acme"]

    sources = _read_json(stale_dir / "sources.json")
    source_keys = {source["key"] for source in sources}
    assert {"curated", "reddit_guatemala", "computrabajo_gt"} <= source_keys
    curated = next(source for source in sources if source["key"] == "curated")
    assert curated["policy_status"] == "approved"
    assert curated["latest_record_date"] == "2026-01-07"

    manifest_file = _read_json(stale_dir / "manifest.json")
    assert manifest_file == manifest
    assert manifest["companies"] == 1
    assert manifest["published_records"] == 7
    assert manifest["total_records"] == 8
    assert manifest["sources"] == ["curated"]
    assert len(manifest["build_id"]) == 64
    without_build_id = {key: value for key, value in manifest.items() if key != "build_id"}
    canonical = json.dumps(
        without_build_id,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    assert manifest["build_id"] == hashlib.sha256(canonical).hexdigest()

    # Publication records keep the sanitized excerpt metadata up to date.
    row = migrated_conn.execute(
        "SELECT excerpt_text, excerpt_len, public_payload FROM publication_records "
        "WHERE record_id = ?",
        (published_ids[6],),
    ).fetchone()
    assert row is not None
    assert "juan.perez@example.com" not in str(row["excerpt_text"])
    assert int(row["excerpt_len"]) <= settings.thresholds.max_excerpt_words
    assert json.loads(str(row["public_payload"]))["text"] == row["excerpt_text"]


def test_export_empty_database_produces_empty_index_and_manifest(
    migrated_conn: sqlite3.Connection,
    settings: Settings,
) -> None:
    manifest = export_public(migrated_conn, settings)
    exports_dir = Path(settings.exports_dir)
    assert _read_json(exports_dir / "companies.index.json") == []
    assert list((exports_dir / "companies").iterdir()) == []
    assert manifest["companies"] == 0
    assert manifest["published_records"] == 0
    assert manifest["total_records"] == 0
    assert (exports_dir / "manifest.json").is_file()
