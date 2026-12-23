"""Pydantic models shared across extraction, validation, and export."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class NormalizedRecord(BaseModel):
    source_key: str
    source_record_id: str
    url: str | None = None
    title: str | None = None
    body: str
    pros: str | None = None
    cons: str | None = None
    rating: float | None = None
    rating_scale: str | None = None  # e.g. "1-5"
    published_at: str | None = None  # ISO date or date-string normalized later
    department: str | None = None
    job_title: str | None = None
    employment_status: str | None = None  # "current" | "former" | "unknown" | None
    recommends: bool | None = None
    company_hint: str | None = None
    country_code: str = "GT"
    language: str = "es"
    record_type_hint: str | None = None
    consent_basis: str | None = None  # required for curated source
    provenance: str | None = None  # required for curated source
    collected_at: str | None = None
    raw_meta: dict[str, Any] = Field(default_factory=dict)


class TopicHit(BaseModel):
    topic: str
    matched_terms: list[str]
    confidence: float
    sentiment: float | None = None


class ValidationResult(BaseModel):
    eligible: bool
    reasons: list[str] = Field(default_factory=list)
    quarantine_reasons: list[str] = Field(default_factory=list)


class PublicExcerpt(BaseModel):
    text: str
    word_count: int
    source_key: str
    url: str | None
    published_at: str | None
    record_type: str


class PublicSourceBreakdown(BaseModel):
    source_key: str
    count: int


class PublicTopic(BaseModel):
    topic: str
    n: int
    sentiment: float | None
    positive_n: int
    negative_n: int


class PublicCompanyPayload(BaseModel):
    slug: str
    display_name: str
    legal_name: str | None
    aliases: list[str]
    industry: str
    hq_department: str | None
    updated_at: str
    record_count: int
    published_count: int
    source_breakdown: list[PublicSourceBreakdown]
    topics: list[PublicTopic]
    themes: dict[str, list[str]]  # {"positive": [...], "negative": [...]}
    excerpts: list[PublicExcerpt]
    ratings: dict[str, Any]  # {} if below threshold; else {"by_source": [...], "n": int}
    methodology_version: str
    policy_version: str
