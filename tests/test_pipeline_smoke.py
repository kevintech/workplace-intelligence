"""Pipeline stages and end-to-end smoke test from an empty database."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from pathlib import Path

from wpi.cli import seed_companies
from wpi.config import Settings, load_settings
from wpi.db import apply_migrations, connect, utc_now_iso
from wpi.models import PublicCompanyPayload
from wpi.pipeline import STAGES, run_pipeline

REPO_ROOT = Path(__file__).resolve().parents[1]
PLANTED_EMAIL = "juan.perez@example.com"
PLANTED_PHONE = "+502 5555 1234"
SENSITIVE_MARKER = "ACOSO_SECRETO_NO_PUBLICAR"

CSV_HEADER = [
    "body",
    "source_record_id",
    "url",
    "title",
    "pros",
    "cons",
    "rating",
    "rating_scale",
    "published_at",
    "department",
    "job_title",
    "employment_status",
    "recommends",
    "company_hint",
    "record_type_hint",
    "consent_basis",
    "provenance",
]

SYNTHETIC_ROWS: list[dict[str, str]] = [
    {
        "body": (
            "[SINTÉTICO] En Guatemala, escribe a juan.perez@example.com o llama al "
            "+502 5555 1234. Trabajé en Banco Industrial y el ambiente laboral fue muy bueno; "
            "el salario, los beneficios y las prestaciones de ley se respetaron."
        ),
        "source_record_id": "smoke-001",
        "url": "https://example.test/smoke/1",
        "title": "Experiencia sintética 1",
        "pros": "Salario puntual y prestaciones",
        "cons": "Ninguno",
        "rating": "4",
        "rating_scale": "1-5",
        "published_at": "3 de enero de 2025",
        "department": "Guatemala",
        "job_title": "Analista",
        "employment_status": "current",
        "recommends": "si",
        "company_hint": "Banco Industrial",
        "record_type_hint": "employee_review",
        "consent_basis": "consentimiento escrito sintético",
        "provenance": "smoke test fixture",
    },
    {
        "body": (
            "[SINTÉTICO] Mi paso por Banco Industrial en Guatemala fue ordenado: el sueldo "
            "fue justo, los beneficios y las prestaciones de ley cumplieron y el horario "
            "de trabajo resultó estable durante todo el año."
        ),
        "source_record_id": "smoke-002",
        "url": "https://example.test/smoke/2",
        "title": "Experiencia sintética 2",
        "pros": "Horario estable",
        "cons": "Poco parqueo",
        "rating": "8",
        "rating_scale": "1-10",
        "published_at": "15 ene 2025",
        "department": "Guatemala",
        "job_title": "Contadora",
        "employment_status": "former",
        "recommends": "si",
        "company_hint": "Banco Industrial",
        "record_type_hint": "former_employee_review",
        "consent_basis": "consentimiento escrito sintético",
        "provenance": "smoke test fixture",
    },
    {
        "body": (
            "[SINTÉTICO] Recomiendo Banco Industrial en Guatemala por su buen ambiente "
            "laboral y beneficios claros; además el salario y la capacitación me parecieron "
            "muy profesionales."
        ),
        "source_record_id": "smoke-003",
        "url": "https://example.test/smoke/3",
        "title": "Experiencia sintética 3",
        "pros": "Buen ambiente y capacitación",
        "cons": "Turnos largos",
        "rating": "4.5",
        "rating_scale": "1-5",
        "published_at": "diciembre, 2026",
        "department": "Guatemala",
        "job_title": "Supervisora",
        "employment_status": "former",
        "recommends": "si",
        "company_hint": "Banco Industrial",
        "record_type_hint": "employee_review",
        "consent_basis": "consentimiento escrito sintético",
        "provenance": "smoke test fixture",
    },
    {
        "body": (
            "[SINTÉTICO] En Banco Industrial Guatemala denuncié acoso laboral y maltrato "
            f"de mi jefe; {SENSITIVE_MARKER}."
        ),
        "source_record_id": "smoke-004",
        "url": "https://example.test/smoke/4",
        "title": "Caso sensible sintético",
        "pros": "",
        "cons": "Acoso",
        "rating": "1",
        "rating_scale": "1-5",
        "published_at": "2025-03-01",
        "department": "Guatemala",
        "job_title": "Auxiliar",
        "employment_status": "former",
        "recommends": "no",
        "company_hint": "Banco Industrial",
        "record_type_hint": "former_employee_review",
        "consent_basis": "consentimiento escrito sintético",
        "provenance": "smoke test fixture",
    },
]


def _prepare_config(tmp_root: Path) -> Settings:
    config_dir = tmp_root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        REPO_ROOT / "config" / "companies.seed.toml",
        config_dir / "companies.seed.toml",
    )
    shutil.copy(
        REPO_ROOT / "config" / "topics.es-gt.yaml",
        config_dir / "topics.es-gt.yaml",
    )
    return load_settings(root=tmp_root)


def _write_smoke_csv(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADER)
        writer.writeheader()
        for row in SYNTHETIC_ROWS:
            writer.writerow({column: row.get(column, "") for column in CSV_HEADER})


def _all_export_text(exports_dir: Path) -> str:
    chunks: list[str] = []
    for path in sorted(exports_dir.rglob("*")):
        if path.is_file():
            chunks.append(path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def test_pipeline_smoke_from_empty_db_to_export(
    tmp_root: Path,
    migrations_dir: Path,
) -> None:
    settings = _prepare_config(tmp_root)
    inbox = settings.data_dir / "imports"
    _write_smoke_csv(inbox / "smoke.csv")

    conn = connect(settings.db_path)
    try:
        apply_migrations(conn, migrations_dir)
        seeded = seed_companies(conn, tmp_root / "config" / "companies.seed.toml")
        assert seeded["companies"] >= 30
        assert seeded["aliases"] > 0
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0
    finally:
        conn.close()

    result = run_pipeline(settings)
    assert set(result) == set(STAGES)
    manifest = result["export"]
    assert manifest["companies"] == 1
    assert manifest["published_records"] == 2
    assert manifest["total_records"] == 2
    assert manifest["build_id"]

    company_path = Path(settings.exports_dir) / "companies" / "banco-industrial.json"
    assert company_path.is_file()
    payload = PublicCompanyPayload.model_validate(
        json.loads(company_path.read_text(encoding="utf-8"))
    )
    assert payload.slug == "banco-industrial"
    assert payload.display_name == "Banco Industrial"
    assert payload.published_count == 2
    assert payload.record_count == 2
    assert payload.excerpts
    assert all(
        excerpt.word_count <= settings.thresholds.max_excerpt_words
        for excerpt in payload.excerpts
    )
    # With two published records the per-topic threshold (min_n_topic=3) is not met, so
    # topic aggregates are withheld rather than shown on a tiny sample.
    assert payload.topics == []
    # Ratings are below min_n_rating=5, so no rating aggregate is published.
    assert payload.ratings == {}

    exported_text = _all_export_text(Path(settings.exports_dir))
    assert PLANTED_EMAIL not in exported_text
    assert PLANTED_PHONE not in exported_text
    assert SENSITIVE_MARKER not in exported_text
    # A record that contained PII is withheld, so no scrub placeholder may be published.
    assert "[EMAIL]" not in exported_text
    assert "[TELÉFONO]" not in exported_text

    conn = connect(settings.db_path)
    try:
        rows = {
            str(row["source_record_id"]): row
            for row in conn.execute(
                "SELECT source_record_id, processing_status, normalized_rating, "
                "published_at, record_type, sentiment, relevance_score, topics_json "
                "FROM records"
            ).fetchall()
        }
        # smoke-001 carries an email + phone: scrubbed in storage, withheld from publication.
        assert rows["smoke-001"]["processing_status"] == "validated"
        assert rows["smoke-002"]["processing_status"] == "published"
        assert rows["smoke-002"]["normalized_rating"] == 4.0
        assert rows["smoke-003"]["processing_status"] == "published"
        assert rows["smoke-003"]["published_at"] == "2026-12-01"
        assert rows["smoke-004"]["processing_status"] == "quarantined"
        assert rows["smoke-001"]["topics_json"]
        assert float(rows["smoke-001"]["sentiment"]) > 0
        assert 0.0 <= float(rows["smoke-001"]["relevance_score"]) <= 1.0
        moderation_open = conn.execute(
            "SELECT COUNT(*) FROM moderation_queue WHERE status = 'open'"
        ).fetchone()[0]
        assert moderation_open == 1
        run_stages = {
            str(row["stage"])
            for row in conn.execute(
                "SELECT stage FROM processing_runs WHERE status = 'succeeded'"
            ).fetchall()
        }
        assert set(STAGES) <= run_stages
    finally:
        conn.close()

    # Re-running the pipeline is idempotent and does not duplicate records/publications.
    second = run_pipeline(settings)
    assert second["export"]["companies"] == 1
    assert second["export"]["published_records"] == 2
    conn = connect(settings.db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 4
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM publication_records WHERE withdrawn_at IS NULL"
                                ).fetchone()[0]
                                == 2
        )
    finally:
        conn.close()


def test_pipeline_normalize_resolve_and_classify_stage_details(
    tmp_root: Path,
    migrations_dir: Path,
) -> None:
    settings = _prepare_config(tmp_root)
    conn = connect(settings.db_path)
    try:
        apply_migrations(conn, migrations_dir)
        seed_companies(conn, tmp_root / "config" / "companies.seed.toml")
        source = conn.execute("SELECT id FROM sources WHERE key = 'curated'").fetchone()
        assert source is not None
        now = utc_now_iso()
        body = (
            "Trabajé en Banco Industrial Guatemala: el salario y el ambiente laboral "
            "fueron muy buenos y las prestaciones de ley cumplieron."
        )
        conn.execute(
            """
            INSERT INTO records (
                source_id, source_record_id, record_type, company_hint,
                source_rating, rating_scale, published_at, collected_at,
                body, body_sha256, processing_status, publication_eligible,
                consent_basis, provenance, created_at, updated_at
            ) VALUES (?, 'unit-001', 'unclear', 'Banco Industrial', ?, '1-10', ?, ?, ?, ?,
                      'extracted', 0, 'consent', 'fixture', ?, ?)
            """,
            (
                int(source["id"]),
                8.0,
                "3 de enero de 2025",
                now,
                body,
                hashlib.sha256(body.encode("utf-8")).hexdigest(),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    result = run_pipeline(settings, stages=["normalize", "resolve", "classify"])
    assert result["normalize"]["processed"] == 1
    assert result["resolve"]["matched"] == 1
    assert result["classify"]["processed"] == 1
    assert result["classify"]["topics"] >= 1

    conn = connect(settings.db_path)
    try:
        row = conn.execute(
            "SELECT * FROM records WHERE source_record_id = 'unit-001'"
        ).fetchone()
        assert row is not None
        assert row["processing_status"] == "classified"
        assert row["published_at"] == "2025-01-03"
        assert row["normalized_rating"] == 4.0
        assert str(row["simhash"]).startswith("0x")
        assert row["company_id"] is not None
        assert row["company_match_confidence"] == 1.0
        assert row["guatemala_evidence"]
        assert row["record_type"] == "employee_review"
        assert float(row["sentiment"]) > 0.0
        assert 0.0 < float(row["relevance_score"]) <= 1.0
        topic_rows = conn.execute(
            "SELECT topic, sentiment, confidence, matched_terms FROM record_topics "
            "WHERE record_id = ? ORDER BY topic",
            (int(row["id"]),),
        ).fetchall()
        topics = {str(topic["topic"]): topic for topic in topic_rows}
        assert "salario" in topics
        assert "ambiente_laboral" in topics
        assert topics["salario"]["sentiment"] is not None
        assert float(topics["salario"]["confidence"]) >= 0.6
        assert json.loads(str(topics["salario"]["matched_terms"]))
    finally:
        conn.close()


def test_pipeline_unknown_stage_rejected(settings: Settings) -> None:
    try:
        run_pipeline(settings, stages=["nope"])
    except ValueError as exc:
        assert "nope" in str(exc)
    else:
        raise AssertionError("expected ValueError for unknown stage")
