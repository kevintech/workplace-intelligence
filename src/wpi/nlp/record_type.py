"""Rule-based record type classification."""

from __future__ import annotations

import re
import unicodedata

VALID_RECORD_TYPES: frozenset[str] = frozenset(
    {
        "employee_review",
        "former_employee_review",
        "social_discussion",
        "news_article",
        "job_ad",
        "customer_complaint",
        "interview_experience",
        "salary_report",
        "other",
        "unclear",
    }
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


_WORK_EXPERIENCE_RE = re.compile(
    r"\b(?:trabaje|labore|colabore|mi experiencia|renuncie|me despidieron|fui empleado)\b"
)
_CUSTOMER_COMPLAINT_RE = re.compile(
    r"\b(?:compre|me atendieron|queja)\b|servicio al cliente.*\bmal\b"
)
_JOB_AD_RE = re.compile(
    r"\b(?:buscamos|contratamos|se solicita|vacante|salario a convenir|envia tu cv|postulate)\b"
)
_NEWS_RE = re.compile(r"\b(?:segun|declaro|informo|fuente|redaccion|periodico)\b")


def classify_record_type(
    text: str,
    *,
    hint: str | None = None,
    source_kind: str | None = None,
    job_title: str | None = None,
    employment_status: str | None = None,
) -> str:
    """Classify a record into one of the schema's record types."""

    if hint is not None and hint.strip() in VALID_RECORD_TYPES:
        return hint.strip()
    if source_kind is not None and source_kind.strip().lower() == "social":
        return "social_discussion"

    folded = _fold(text or "")

    if _WORK_EXPERIENCE_RE.search(folded):
        if employment_status is not None and employment_status.strip().lower() == "former":
            return "former_employee_review"
        return "employee_review"

    if _CUSTOMER_COMPLAINT_RE.search(folded):
        return "customer_complaint"

    if _JOB_AD_RE.search(folded):
        return "job_ad"

    if _NEWS_RE.search(folded):
        return "news_article"

    return "unclear"
