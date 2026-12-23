"""Query templates and lightweight company-name extraction for discovery."""

from __future__ import annotations

import re

from wpi.extract.dates_es import normalize_text

QUERY_TEMPLATES: list[str] = [
    '"{name}" Guatemala opiniones empleados',
    '"{name}" experiencia laboral',
    '"{name}" ambiente laboral Guatemala',
    '"{name}" salarios prestaciones',
    '"{name}" trabajar Guatemala opiniones',
    '"{name}" horas extras',
    'site:reddit.com/r/guatemala "{name}"',
]

_TOKEN = r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ0-9&'-]*"
_CONNECTOR = r"(?:de|del|la|las|los|y|e)"
_SEQUENCE = rf"{_TOKEN}(?:\s+(?:(?:{_CONNECTOR})\s+)?{_TOKEN}){{0,5}}"
_LEGAL_SUFFIX = (
    r"(?:"
    r"S\.?\s*A\.?(?:\s+de\s+C\.?\s*V\.?)?"
    r"|Sociedad\s+An[oó]nima(?:\s+de\s+C\.?\s*V\.?)?"
    r"|S\.?\s*de\s*R\.?\s*L\.?"
    r")"
)

_LEGAL_RE = re.compile(rf"\b(?P<name>{_SEQUENCE})\s*,?\s*{_LEGAL_SUFFIX}")
_CAPITALIZED_RE = re.compile(rf"\b{_TOKEN}(?:\s+(?:(?:{_CONNECTOR})\s+)?{_TOKEN})+")

_LEADING_NOISE = frozenset(
    {
        "En",
        "Para",
        "Por",
        "Con",
        "Sin",
        "Según",
        "Cuando",
        "Donde",
        "Pero",
        "Además",
        "También",
        "Trabajé",
        "Trabaje",
        "Hoy",
        "Ayer",
    }
)


def build_queries(name: str) -> list[str]:
    """Return the discovery query templates with ``name`` substituted."""

    cleaned = normalize_text(name)
    return [template.format(name=cleaned) for template in QUERY_TEMPLATES]


def _clean_candidate(value: str) -> str:
    text = normalize_text(value)
    text = re.sub(r"^[\s,;:.-]+", "", text)
    text = re.sub(r"[\s,;:]+$", "", text)
    tokens = text.split()
    while len(tokens) > 1 and tokens[0] in _LEADING_NOISE:
        tokens = tokens[1:]
    return " ".join(tokens)


def extract_company_candidates(text: str) -> list[str]:
    """Extract likely Guatemalan company names from free text.

    Combines capitalized multi-word sequences with legal-suffix heuristics
    (``S.A.``, ``Sociedad Anónima``, ``de C.V.``, ``S. de R.L.``).
    """

    if not text:
        return []

    candidates: list[str] = []
    seen: set[str] = set()
    occupied: list[tuple[int, int]] = []

    def add(value: str) -> None:
        cleaned = _clean_candidate(value)
        if not cleaned:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        seen.add(key)
        candidates.append(cleaned)

    for match in _LEGAL_RE.finditer(text):
        add(match.group(0))
        occupied.append(match.span())

    for match in _CAPITALIZED_RE.finditer(text):
        start, end = match.span()
        if any(start < used_end and end > used_start for used_start, used_end in occupied):
            continue
        add(match.group(0))

    return candidates
