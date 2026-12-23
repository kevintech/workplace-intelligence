"""Tests for the deterministic synthetic demo generator."""

from __future__ import annotations

from collections import Counter

from wpi.demo import generate_demo_rows
from wpi.nlp.pii import scrub_pii

COMPANIES: list[dict[str, str]] = [
    {
        "slug": "empresa-sintetica-uno",
        "display_name": "Empresa Sintética Uno",
        "hq_department": "Guatemala",
        "industry": "otros",
    },
    {
        "slug": "empresa-sintetica-dos",
        "display_name": "Empresa Sintética Dos",
        "hq_department": "Quetzaltenango",
        "industry": "retail",
    },
]

REQUIRED_TOPIC_TERMS = {
    "salario",
    "prestaciones",
    "igss",
    "aguinaldo",
    "bono 14",
    "horas extras",
    "turnos",
    "ambiente laboral",
    "jefatura",
    "supervisor",
    "ascenso",
    "capacitación",
    "beneficios",
    "trabajo remoto",
    "comisión",
}


def test_generate_demo_rows_is_deterministic() -> None:
    first = generate_demo_rows(COMPANIES, per_company=8)
    second = generate_demo_rows(COMPANIES, per_company=8)
    assert first == second


def test_generate_demo_rows_count_prefix_and_columns() -> None:
    rows = generate_demo_rows(COMPANIES, per_company=8)
    assert len(rows) == len(COMPANIES) * 8 + 6
    assert all(row["body"].startswith("[SINTÉTICO] ") for row in rows)
    for row in rows:
        assert row["rating_scale"] == "1-5"
        assert 1.0 <= float(row["rating"]) <= 5.0
        assert row["employment_status"] in {"current", "former"}
        assert row["recommends"] in {"si", "no"}
        assert row["record_type_hint"] == "employee_review"
        assert row["consent_basis"]
        assert row["provenance"]
        assert row["published_at"][:4] in {"2024", "2025", "2026"}
        assert row["department"]


def test_generate_demo_rows_covers_topics_and_sentiments() -> None:
    rows = generate_demo_rows(COMPANIES, per_company=8)
    generated = rows[: len(COMPANIES) * 8]
    joined = " ".join(row["body"].lower() for row in generated)
    for term in REQUIRED_TOPIC_TERMS:
        assert term in joined, term
    for row in generated:
        assert scrub_pii(row["body"])[1] == []
    ratings = {row["rating"] for row in generated}
    assert {"1", "1.5", "2.5", "3", "3.5", "4.5", "5"} <= ratings
    years = {row["published_at"][:4] for row in generated}
    assert years == {"2024", "2025", "2026"}
    assert {row["employment_status"] for row in generated} == {"current", "former"}
    assert {row["recommends"] for row in generated} == {"si", "no"}


def test_generate_demo_rows_includes_pii_sensitive_and_duplicate_rows() -> None:
    rows = generate_demo_rows(COMPANIES, per_company=4)
    bodies = [row["body"] for row in rows]

    email_phone = [
        body for body in bodies if "example.com" in body and "5555-1234" in body
    ]
    assert len(email_phone) == 1

    handle_name = [
        body
        for body in bodies
        if "@usuario" in body and "me llamo Juan Pérez" in body
    ]
    assert len(handle_name) == 1

    sensitive = [
        row
        for row in rows
        if "acoso laboral" in row["body"] or "discriminación" in row["body"]
    ]
    assert len(sensitive) == 2

    counts = Counter(bodies)
    duplicate_bodies = [body for body, count in counts.items() if count == 2]
    assert len(duplicate_bodies) == 1
    duplicate_rows = [row for row in rows if row["body"] == duplicate_bodies[0]]
    assert len(duplicate_rows) == 2
    assert (
        duplicate_rows[0]["source_record_id"] != duplicate_rows[1]["source_record_id"]
    )
