"""Spanish topic classification from a YAML lexicon."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from wpi.extract.dates_es import normalize_text
from wpi.models import TopicHit


@dataclass(frozen=True)
class TopicConfig:
    name: str
    terms: tuple[str, ...]
    sensitive: bool


def _fold(value: str) -> str:
    """Lowercase and strip accents for accent-insensitive matching."""

    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower()


def _matchable(value: str) -> str:
    return normalize_text(_fold(value))


def load_topic_config(path: Path) -> list[TopicConfig]:
    """Load the topic lexicon YAML into ordered ``TopicConfig`` entries."""

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"invalid topic config: expected mapping in {path}")
    configs: list[TopicConfig] = []
    for name, entry in raw.items():
        if not isinstance(name, str) or not isinstance(entry, dict):
            raise ValueError(f"invalid topic entry for {name!r} in {path}")
        terms_raw = entry.get("terms", [])
        if not isinstance(terms_raw, list) or not all(isinstance(t, str) for t in terms_raw):
            raise ValueError(f"invalid terms for topic {name!r} in {path}")
        sensitive = bool(entry.get("sensitive", False))
        configs.append(
            TopicConfig(
                name=name,
                terms=tuple(terms_raw),
                sensitive=sensitive,
            )
        )
    return configs


def classify_topics(text: str, config: list[TopicConfig]) -> list[TopicHit]:
    """Return topic hits for ``text`` using accent-insensitive word-boundary matching."""

    if not text or not text.strip():
        return []
    folded_text = _matchable(text)
    if not folded_text:
        return []

    hits: list[TopicHit] = []
    for topic in config:
        ordered_terms = sorted(topic.terms, key=lambda term: len(term.split()), reverse=True)
        matched: list[str] = []
        seen: set[str] = set()
        for term in ordered_terms:
            folded_term = _matchable(term)
            if not folded_term or folded_term in seen:
                continue
            pattern = rf"\b{re.escape(folded_term)}\b"
            if re.search(pattern, folded_text):
                seen.add(folded_term)
                matched.append(term)
        if not matched:
            continue
        confidence = min(0.95, 0.6 + 0.1 * (len(matched) - 1))
        hits.append(TopicHit(topic=topic.name, matched_terms=matched, confidence=confidence))
    return hits
