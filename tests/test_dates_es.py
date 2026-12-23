"""Tests for text normalization and Spanish date parsing."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from wpi.extract.dates_es import normalize_text, parse_spanish_date

REF = datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)


def test_normalize_text() -> None:
    assert normalize_text("  Hola\u200b\n\tmundo  ") == "Hola mundo"
    assert normalize_text("ＡＢＣ") == "ABC"
    assert normalize_text("  uno   dos  ") == "uno dos"
    assert normalize_text("  México  ") == "México"
    assert normalize_text("Hola   Mundo", lowercase=True) == "hola mundo"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-12-01", "2026-12-01"),
        ("2026-12-01T10:00:00Z", "2026-12-01"),
        ("2026-12-01T10:00:00+00:00", "2026-12-01"),
    ],
)
def test_parse_iso_dates(raw: str, expected: str) -> None:
    assert parse_spanish_date(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("diciembre, 2026", "2026-12-01"),
        ("diciembre 2026", "2026-12-01"),
        ("setiembre 2025", "2025-09-01"),
        ("septiembre de 2025", "2025-09-01"),
        ("enero, 2024", "2024-01-01"),
    ],
)
def test_parse_month_year(raw: str, expected: str) -> None:
    assert parse_spanish_date(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("3 de enero de 2025", "2025-01-03"),
        ("15 ene 2025", "2025-01-15"),
        ("15 FEB 2025", "2025-02-15"),
        ("2 ago 2026", "2026-08-02"),
        ("1 de septiembre de 2025", "2025-09-01"),
        ("31 de diciembre de 2025", "2025-12-31"),
    ],
)
def test_parse_day_month_year(raw: str, expected: str) -> None:
    assert parse_spanish_date(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("hace 2 días", "2026-12-21"),
        ("hace 2 dias", "2026-12-21"),
        ("hace 1 día", "2026-12-22"),
        ("hace una semana", "2026-12-16"),
        ("hace 2 semanas", "2026-12-09"),
        ("hace un mes", "2026-11-23"),
        ("hace un año", "2025-12-23"),
        ("hoy", "2026-12-23"),
        ("ayer", "2026-12-22"),
    ],
)
def test_parse_relative_dates(raw: str, expected: str) -> None:
    assert parse_spanish_date(raw, ref=REF) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "no es fecha",
        "32 de enero de 2025",
        "2026-13-01",
        "2026-02-30",
        "diciembre 2026 extra",
        "hace 0 días",
    ],
)
def test_parse_invalid_returns_none(raw: str | None) -> None:
    assert parse_spanish_date(raw, ref=REF) is None
