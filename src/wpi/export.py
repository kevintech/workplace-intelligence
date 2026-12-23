"""Sanitized JSON export for the static site.

Only approved companies with at least one published record produce profile
files.  Excerpts are drawn exclusively from ``processing_status='published'``
records, scrubbed for PII, deduplicated, and truncated to the configured word
limit.  The entire target directory is cleared before writing to avoid stale
pages.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from wpi.config import Settings
from wpi.db import utc_now_iso
from wpi.extract.dates_es import normalize_text
from wpi.models import (
    PublicCompanyPayload,
    PublicExcerpt,
    PublicSourceBreakdown,
    PublicTopic,
)
from wpi.nlp.pii import scrub_pii

_MAX_EXCERPTS_PER_COMPANY = 5
_MAX_THEMES = 5


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(payload + "\n", encoding="utf-8")


def _clear_directory(directory: Path) -> None:
    if directory.exists():
        for child in directory.iterdir():
            if child.is_symlink() or child.is_file():
                child.unlink()
            elif child.is_dir():
                shutil.rmtree(child)
    directory.mkdir(parents=True, exist_ok=True)


def _normalize_rating_value(value: float, scale: str | None) -> float:
    maximum = 5.0
    if scale:
        text = scale.strip().lower().replace(",", ".")
        range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–/a]\s*(\d+(?:\.\d+)?)", text)
        if range_match is not None:
            parsed = float(range_match.group(2))
            if parsed > 0:
                maximum = parsed
        else:
            single_match = re.search(r"(\d+(?:\.\d+)?)", text)
            if single_match is not None:
                parsed = float(single_match.group(1))
                if parsed > 0:
                    maximum = parsed
    if maximum == 5.0:
        normalized = value
    else:
        normalized = value * 5.0 / maximum
    return min(5.0, max(0.0, normalized))


def _load_metric_map(
    conn: sqlite3.Connection,
    company_id: int,
    algorithm_version: str,
) -> dict[str, tuple[float, int]]:
    rows = conn.execute(
        """
        SELECT metric_key, value, n, algorithm_version
        FROM company_metrics
        WHERE company_id = ?
        ORDER BY computed_at, id
        """,
        (company_id,),
    ).fetchall()
    metrics: dict[str, tuple[float, int]] = {}
    for row in rows:
        key = str(row["metric_key"])
        if key in metrics and str(row["algorithm_version"]) != algorithm_version:
            continue
        value = float(row["value"]) if row["value"] is not None else 0.0
        n = int(row["n"]) if row["n"] is not None else 0
        metrics[key] = (value, n)
    return metrics


def _build_topics(
    conn: sqlite3.Connection,
    company_id: int,
    settings: Settings,
    metrics: dict[str, tuple[float, int]],
) -> list[PublicTopic]:
    rows = conn.execute(
        """
        SELECT rt.topic AS topic, rt.sentiment AS sentiment
        FROM record_topics rt
        JOIN records r ON r.id = rt.record_id
        WHERE r.company_id = ?
          AND r.processing_status IN ('approved', 'published')
        ORDER BY rt.topic, rt.record_id
        """,
        (company_id,),
    ).fetchall()

    stats: dict[str, dict[str, Any]] = {}
    for row in rows:
        topic = str(row["topic"])
        entry = stats.setdefault(topic, {"n": 0, "sentiments": []})
        entry["n"] = int(entry["n"]) + 1
        if row["sentiment"] is not None:
            entry["sentiments"].append(float(row["sentiment"]))

    min_n = settings.thresholds.min_n_topic
    topics: list[PublicTopic] = []
    for topic, entry in stats.items():
        n = int(entry["n"])
        if n < min_n:
            continue
        sentiments: list[float] = entry["sentiments"]
        mean_sentiment = sum(sentiments) / len(sentiments) if sentiments else None
        positive_n = sum(1 for value in sentiments if value > 0.0)
        negative_n = sum(1 for value in sentiments if value < 0.0)
        topics.append(
            PublicTopic(
                topic=topic,
                n=n,
                sentiment=mean_sentiment,
                positive_n=positive_n,
                negative_n=negative_n,
            )
        )

    # Fall back to persisted metrics for topics absent from record_topics.
    for key, (value, n) in metrics.items():
        if not key.startswith("topic."):
            continue
        topic = key[len("topic.") :]
        if topic in stats or n < min_n:
            continue
        sentiment_metric = metrics.get(f"sentiment.{topic}")
        sentiment_value: float | None = None
        if sentiment_metric is not None and sentiment_metric[1] >= min_n:
            sentiment_value = sentiment_metric[0]
        positive_n = n if sentiment_value is not None and sentiment_value > 0 else 0
        negative_n = n if sentiment_value is not None and sentiment_value < 0 else 0
        topics.append(
            PublicTopic(
                topic=topic,
                n=n,
                sentiment=sentiment_value,
                positive_n=positive_n,
                negative_n=negative_n,
            )
        )

    topics.sort(key=lambda item: (-item.n, item.topic))
    return topics


def _build_themes(topics: list[PublicTopic]) -> dict[str, list[str]]:
    positive: list[str] = []
    negative: list[str] = []
    for topic in sorted(topics, key=lambda item: (-item.n, item.topic)):
        if topic.sentiment is None:
            continue
        if topic.sentiment > 0.0 and len(positive) < _MAX_THEMES:
            positive.append(topic.topic)
        elif topic.sentiment < 0.0 and len(negative) < _MAX_THEMES:
            negative.append(topic.topic)
    return {"positive": positive, "negative": negative}


def _build_ratings(
    rows: list[sqlite3.Row],
    metrics: dict[str, tuple[float, int]],
    settings: Settings,
) -> dict[str, Any]:
    by_source: dict[str, list[float]] = {}
    all_values: list[float] = []
    for row in rows:
        normalized: float | None = None
        if row["normalized_rating"] is not None:
            normalized = float(row["normalized_rating"])
        elif row["source_rating"] is not None:
            normalized = _normalize_rating_value(
                float(row["source_rating"]),
                row["rating_scale"],
            )
        else:
            continue
        normalized = min(5.0, max(0.0, normalized))
        all_values.append(normalized)
        by_source.setdefault(str(row["source_key"]), []).append(normalized)

    min_n = settings.thresholds.min_n_rating
    if len(all_values) >= min_n and min_n > 0:
        source_entries = [
            {
                "source_key": source_key,
                "n": len(values),
                "mean": sum(values) / len(values),
            }
            for source_key, values in sorted(by_source.items())
        ]
        return {
            "n": len(all_values),
            "mean": sum(all_values) / len(all_values),
            "by_source": source_entries,
        }

    metric = metrics.get("rating.mean")
    if metric is not None and metric[1] >= min_n and min_n > 0:
        return {"n": metric[1], "mean": metric[0], "by_source": []}
    return {}


def _build_source_breakdown(
    rows: list[sqlite3.Row],
    metrics: dict[str, tuple[float, int]],
) -> list[PublicSourceBreakdown]:
    counts: dict[str, int] = {}
    for row in rows:
        source_key = str(row["source_key"])
        counts[source_key] = counts.get(source_key, 0) + 1

    if not counts:
        for key, (_value, n) in metrics.items():
            if key.startswith("source.") and key.endswith(".count"):
                source_key = key[len("source.") : -len(".count")]
                if source_key and n > 0:
                    counts[source_key] = n

    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [PublicSourceBreakdown(source_key=key, count=count) for key, count in ordered]


def _excerpt_text(text: str, max_words: int) -> tuple[str, int]:
    if max_words <= 0:
        return "", 0
    scrubbed, _findings = scrub_pii(text)
    cleaned = normalize_text(scrubbed)
    words = cleaned.split()
    selected = words[:max_words]
    return " ".join(selected), len(selected)


def export_public(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    """Export public JSON artifacts into ``settings.exports_dir``."""

    exports_dir = Path(settings.exports_dir)
    _clear_directory(exports_dir)
    companies_dir = exports_dir / "companies"
    companies_dir.mkdir(parents=True, exist_ok=True)
    now = utc_now_iso()

    companies = conn.execute(
        """
        SELECT id, slug, display_name, legal_name, industry, hq_department, updated_at
        FROM companies
        WHERE status = 'approved'
        ORDER BY id
        """
    ).fetchall()

    index_entries: list[dict[str, Any]] = []
    industry_companies: dict[str, list[str]] = {}
    manifest_sources: set[str] = set()
    total_published = 0
    total_records = 0
    publication_updates: list[tuple[int, int, str, str, int, str]] = []

    for company in companies:
        company_id = int(company["id"])
        published_rows = conn.execute(
            """
            SELECT
                r.id AS id,
                r.url AS url,
                r.body AS body,
                r.record_type AS record_type,
                r.published_at AS published_at,
                r.updated_at AS updated_at,
                r.source_rating AS source_rating,
                r.rating_scale AS rating_scale,
                r.normalized_rating AS normalized_rating,
                r.processing_status AS processing_status,
                s.key AS source_key,
                pr.excerpt_text AS publication_excerpt,
                pr.withdrawn_at AS withdrawn_at
            FROM records r
            JOIN sources s ON s.id = r.source_id
            LEFT JOIN publication_records pr ON pr.record_id = r.id
            WHERE r.company_id = ?
              AND r.processing_status = 'published'
              AND pr.withdrawn_at IS NULL
            ORDER BY COALESCE(r.published_at, '') DESC, r.id ASC
            """,
            (company_id,),
        ).fetchall()
        if not published_rows:
            continue

        active_rows = conn.execute(
            """
            SELECT
                r.id AS id,
                r.source_rating AS source_rating,
                r.rating_scale AS rating_scale,
                r.normalized_rating AS normalized_rating,
                s.key AS source_key
            FROM records r
            JOIN sources s ON s.id = r.source_id
            WHERE r.company_id = ?
              AND r.processing_status IN ('approved', 'published')
            ORDER BY r.id
            """,
            (company_id,),
        ).fetchall()

        metrics = _load_metric_map(conn, company_id, settings.algorithm_version)
        topics = _build_topics(conn, company_id, settings, metrics)
        themes = _build_themes(topics)
        ratings = _build_ratings(active_rows, metrics, settings)
        source_breakdown = _build_source_breakdown(active_rows, metrics)

        aliases = [
            str(row["alias"])
            for row in conn.execute(
                "SELECT alias FROM company_aliases WHERE company_id = ? ORDER BY id",
                (company_id,),
            ).fetchall()
        ]

        excerpts: list[PublicExcerpt] = []
        seen_excerpts: set[str] = set()
        for row in published_rows:
            if len(excerpts) >= _MAX_EXCERPTS_PER_COMPANY:
                break
            raw_source = row["publication_excerpt"] or row["body"] or ""
            text, word_count = _excerpt_text(
                str(raw_source),
                settings.thresholds.max_excerpt_words,
            )
            if not text or word_count == 0:
                continue
            dedupe_key = text.casefold()
            if dedupe_key in seen_excerpts:
                continue
            seen_excerpts.add(dedupe_key)
            excerpt = PublicExcerpt(
                text=text,
                word_count=word_count,
                source_key=str(row["source_key"]),
                url=str(row["url"]) if row["url"] is not None else None,
                published_at=str(row["published_at"]) if row["published_at"] else None,
                record_type=str(row["record_type"]),
            )
            excerpts.append(excerpt)
            record_payload = excerpt.model_dump(mode="json")
            publication_updates.append(
                (
                    int(row["id"]),
                    company_id,
                    json.dumps(record_payload, ensure_ascii=False, sort_keys=True),
                    excerpt.text,
                    excerpt.word_count,
                    now,
                )
            )

        published_count = len(published_rows)
        record_count = len(active_rows)
        payload = PublicCompanyPayload(
            slug=str(company["slug"]),
            display_name=str(company["display_name"]),
            legal_name=str(company["legal_name"]) if company["legal_name"] is not None else None,
            aliases=aliases,
            industry=str(company["industry"] or "otros"),
            hq_department=(
                str(company["hq_department"]) if company["hq_department"] is not None else None
            ),
            updated_at=str(company["updated_at"]),
            record_count=record_count,
            published_count=published_count,
            source_breakdown=source_breakdown,
            topics=topics,
            themes=themes,
            excerpts=excerpts,
            ratings=ratings,
            methodology_version=settings.algorithm_version,
            policy_version=settings.policy_version,
        )
        serialized = payload.model_dump(mode="json")
        _write_json(companies_dir / f"{payload.slug}.json", serialized)

        index_entries.append(
            {
                "slug": payload.slug,
                "display_name": payload.display_name,
                "industry": payload.industry,
                "hq_department": payload.hq_department,
                "published_count": payload.published_count,
                "topics": [topic.topic for topic in payload.topics[:5]],
                "updated_at": payload.updated_at,
            }
        )
        industry_companies.setdefault(payload.industry, []).append(payload.slug)
        total_published += published_count
        total_records += record_count
        for row in active_rows:
            manifest_sources.add(str(row["source_key"]))

    index_entries.sort(key=lambda item: (str(item["display_name"]).casefold(), item["slug"]))
    _write_json(exports_dir / "companies.index.json", index_entries)

    industry_counts = {
        industry: len(slugs) for industry, slugs in sorted(industry_companies.items())
    }
    industries_payload = {
        "counts": industry_counts,
        "industries": [
            {
                "slug": industry,
                "name": industry,
                "count": len(slugs),
                "companies": sorted(slugs),
            }
            for industry, slugs in sorted(industry_companies.items())
        ],
    }
    _write_json(exports_dir / "industries.json", industries_payload)

    source_rows = conn.execute(
        """
        SELECT
            s.key AS key,
            s.name AS name,
            s.kind AS kind,
            p.status AS policy_status,
            p.collection_basis AS collection_basis,
            p.reuse_basis AS reuse_basis,
            p.robots_url AS robots_url,
            p.tos_url AS tos_url,
            (
                SELECT MAX(COALESCE(r.published_at, r.collected_at))
                FROM records r
                WHERE r.source_id = s.id
            ) AS latest_record_date
        FROM sources s
        LEFT JOIN source_policies p ON p.source_id = s.id
        ORDER BY s.key
        """
    ).fetchall()
    sources_payload = [
        {
            "key": str(row["key"]),
            "name": str(row["name"]),
            "kind": str(row["kind"]),
            "policy_status": str(row["policy_status"]) if row["policy_status"] else None,
            "collection_basis": row["collection_basis"],
            "reuse_basis": row["reuse_basis"],
            "robots_url": row["robots_url"],
            "tos_url": row["tos_url"],
            "latest_record_date": row["latest_record_date"],
        }
        for row in source_rows
    ]
    _write_json(exports_dir / "sources.json", sources_payload)

    manifest_content: dict[str, Any] = {
        "generated_at": now,
        "companies": len(index_entries),
        "published_records": total_published,
        "total_records": total_records,
        "sources": sorted(manifest_sources),
        "methodology_version": settings.algorithm_version,
        "policy_version": settings.policy_version,
    }
    canonical = json.dumps(
        manifest_content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    build_id = hashlib.sha256(canonical).hexdigest()
    manifest = {"build_id": build_id, **manifest_content}
    _write_json(exports_dir / "manifest.json", manifest)

    for record_id, company_id, public_payload, excerpt_text, excerpt_len, timestamp in (
        publication_updates
    ):
        conn.execute(
            """
            INSERT INTO publication_records (
                record_id, company_id, public_payload, excerpt_text, excerpt_len,
                policy_version, approved_by, approved_at, version
            ) VALUES (?, ?, ?, ?, ?, ?, 'export', ?, 1)
            ON CONFLICT(record_id) DO UPDATE SET
                company_id = excluded.company_id,
                public_payload = excluded.public_payload,
                excerpt_text = excluded.excerpt_text,
                excerpt_len = excluded.excerpt_len
            """,
            (
                record_id,
                company_id,
                public_payload,
                excerpt_text,
                excerpt_len,
                settings.policy_version,
                timestamp,
            ),
        )
    if publication_updates:
        conn.commit()

    return manifest
