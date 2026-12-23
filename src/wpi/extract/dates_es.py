"""Text normalization and Spanish date parsing."""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_WHITESPACE_RE = re.compile(r"\s+")

_MONTHS: dict[str, int] = {
    "enero": 1,
    "ene": 1,
    "febrero": 2,
    "feb": 2,
    "marzo": 3,
    "mar": 3,
    "abril": 4,
    "abr": 4,
    "mayo": 5,
    "may": 5,
    "junio": 6,
    "jun": 6,
    "julio": 7,
    "jul": 7,
    "agosto": 8,
    "ago": 8,
    "septiembre": 9,
    "setiembre": 9,
    "sept": 9,
    "sep": 9,
    "set": 9,
    "octubre": 10,
    "oct": 10,
    "noviembre": 11,
    "nov": 11,
    "diciembre": 12,
    "dic": 12,
}

_NUMBER_WORDS: dict[str, int] = {
    "un": 1,
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
}

_ISO_DATE_RE = re.compile(
    r"^(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:?\d{2})?)?$"
)
_DAY_MONTH_YEAR_RE = re.compile(
    r"^(?P<day>\d{1,2})\s*(?:de\s+)?(?P<month>[a-z]+)\.?\s*(?:de\s+)?(?P<year>\d{4})$"
)
_MONTH_YEAR_RE = re.compile(r"^(?P<month>[a-z]+)\.?\s*(?:de\s+)?(?P<year>\d{4})$")
_RELATIVE_RE = re.compile(
    r"^hace\s+(?P<count>\d+|un|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|"
    r"once|doce)\s+(?P<unit>[a-z]+)$"
)


def normalize_text(text: str, *, lowercase: bool = False) -> str:
    """Normalize unicode, remove zero-width characters, and collapse whitespace."""

    normalized = unicodedata.normalize("NFKC", text)
    normalized = _ZERO_WIDTH_RE.sub("", normalized)
    normalized = _WHITESPACE_RE.sub(" ", normalized).strip()
    if lowercase:
        normalized = normalized.lower()
    return normalized


def _strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _safe_date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _add_months(base: date, months: int) -> date:
    total = (base.year * 12 + base.month - 1) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    day = min(base.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _parse_relative(count_text: str, unit_text: str, ref_date: date) -> str | None:
    if count_text.isdigit():
        count = int(count_text)
    else:
        count = _NUMBER_WORDS.get(count_text, 0)
    if count <= 0:
        return None

    unit = _strip_accents(unit_text).lower()
    if unit in {"dia", "dias"}:
        return (ref_date - timedelta(days=count)).isoformat()
    if unit in {"hora", "horas"}:
        return (ref_date - timedelta(days=count // 24)).isoformat()
    if unit in {"semana", "semanas"}:
        return (ref_date - timedelta(weeks=count)).isoformat()
    if unit in {"mes", "meses"}:
        return _add_months(ref_date, -count).isoformat()
    if unit in {"ano", "anos"}:
        return _add_months(ref_date, -12 * count).isoformat()
    return None


def parse_spanish_date(text: str | None, *, ref: datetime | None = None) -> str | None:
    """Parse a Spanish or ISO date string into ``YYYY-MM-DD``.

    Returns ``None`` for unknown or invalid input; never raises.
    """

    if text is None:
        return None
    if not isinstance(text, str):
        return None
    try:
        cleaned = normalize_text(text)
    except Exception:
        return None
    if not cleaned:
        return None

    reference = ref if ref is not None else datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    ref_date = reference.date()

    iso_match = _ISO_DATE_RE.fullmatch(cleaned)
    if iso_match is not None:
        return _safe_date(
            int(iso_match.group("year")),
            int(iso_match.group("month")),
            int(iso_match.group("day")),
        )

    lowered = _strip_accents(cleaned).lower()
    lowered = re.sub(r"\s*,\s*", " ", lowered)
    lowered = _WHITESPACE_RE.sub(" ", lowered).strip()
    lowered = lowered.rstrip(".")

    if lowered == "hoy":
        return ref_date.isoformat()
    if lowered == "ayer":
        return (ref_date - timedelta(days=1)).isoformat()
    if lowered == "anteayer":
        return (ref_date - timedelta(days=2)).isoformat()

    relative_match = _RELATIVE_RE.fullmatch(lowered)
    if relative_match is not None:
        return _parse_relative(
            relative_match.group("count"),
            relative_match.group("unit"),
            ref_date,
        )

    day_match = _DAY_MONTH_YEAR_RE.fullmatch(lowered)
    if day_match is not None:
        month = _MONTHS.get(day_match.group("month"))
        if month is None:
            return None
        return _safe_date(
            int(day_match.group("year")),
            month,
            int(day_match.group("day")),
        )

    month_match = _MONTH_YEAR_RE.fullmatch(lowered)
    if month_match is not None:
        month = _MONTHS.get(month_match.group("month"))
        if month is None:
            return None
        return _safe_date(int(month_match.group("year")), month, 1)

    return None
