"""PII detection and deterministic scrubbing."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PiiFinding:
    kind: str
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class _Candidate:
    kind: str
    placeholder: str
    priority: int
    start: int
    end: int
    value: str


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"']+")
_HANDLE_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_]{3,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:(?:\+?502[\s.\-]?)\d{4}[\s.\-]?\d{4}|\d{4}[\s.\-]\d{4})(?!\w)"
)
_ID_RE = re.compile(r"(?<!\w)\d{5,12}-?\d?(?!\w)")
_NAME_INTRO_RE = re.compile(
    r"(?i)\b(?:me\s+llamo|soy|mi\s+nombre\s+es|habl[eé]\s+con|mi\s+jefe|mi\s+gerente|"
    r"mi\s+supervisor)\s+"
    r"([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+){1,2})\b"
)
_ID_CONTEXT_RE = re.compile(r"(?i)\b(?:nit|dpi|cui)\b")


def _candidates(text: str) -> list[_Candidate]:
    found: list[_Candidate] = []

    for match in _EMAIL_RE.finditer(text):
        found.append(
            _Candidate("email", "[EMAIL]", 0, match.start(), match.end(), match.group(0))
        )

    for match in _URL_RE.finditer(text):
        value = match.group(0)
        trimmed = value.rstrip(".,);]")
        end = match.start() + len(trimmed)
        found.append(_Candidate("url", "[URL]", 1, match.start(), end, trimmed))

    for match in _ID_RE.finditer(text):
        window = text[max(0, match.start() - 30) : min(len(text), match.end() + 30)]
        if _ID_CONTEXT_RE.search(window):
            found.append(
                _Candidate(
                    "nit_or_dpi", "[ID]", 2, match.start(), match.end(), match.group(0)
                )
            )

    for match in _PHONE_RE.finditer(text):
        found.append(
            _Candidate("phone", "[TELÉFONO]", 3, match.start(), match.end(), match.group(0))
        )

    for match in _HANDLE_RE.finditer(text):
        found.append(
            _Candidate("handle", "[USUARIO]", 4, match.start(), match.end(), match.group(0))
        )

    for match in _NAME_INTRO_RE.finditer(text):
        found.append(
            _Candidate(
                "name_intro",
                "[NOMBRE]",
                5,
                match.start(1),
                match.end(1),
                match.group(1),
            )
        )

    found.sort(key=lambda item: (item.start, -item.end, item.priority))
    return found


def scrub_pii(text: str) -> tuple[str, list[PiiFinding]]:
    """Replace detected PII with Spanish placeholders and return the findings."""

    if not text:
        return text, []

    selected: list[_Candidate] = []
    for candidate in _candidates(text):
        if any(candidate.start < prev.end and candidate.end > prev.start for prev in selected):
            continue
        selected.append(candidate)
    selected.sort(key=lambda item: item.start)

    parts: list[str] = []
    findings: list[PiiFinding] = []
    cursor = 0
    for candidate in selected:
        parts.append(text[cursor : candidate.start])
        parts.append(candidate.placeholder)
        findings.append(
            PiiFinding(
                kind=candidate.kind,
                value=candidate.value,
                start=candidate.start,
                end=candidate.end,
            )
        )
        cursor = candidate.end
    parts.append(text[cursor:])
    return "".join(parts), findings
