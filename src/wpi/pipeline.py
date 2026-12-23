"""End-to-end processing pipeline with per-stage ``processing_runs`` tracking."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from collections.abc import Callable
from typing import Any

from wpi.adapters.curated_import import CuratedImportAdapter
from wpi.config import Settings
from wpi.db import connect, utc_now_iso
from wpi.dedupe import find_near_duplicates, mark_duplicates, simhash64
from wpi.export import export_public
from wpi.extract.dates_es import normalize_text, parse_spanish_date
from wpi.metrics import compute_company_metrics
from wpi.nlp.record_type import classify_record_type
from wpi.nlp.sentiment import score_sentiment, sentence_sentiment
from wpi.nlp.topics import classify_topics, load_topic_config
from wpi.resolve import resolve_company
from wpi.validate import apply_validation

logger = logging.getLogger(__name__)

STAGES: tuple[str, ...] = (
    "import",
    "normalize",
    "resolve",
    "classify",
    "dedupe",
    "validate",
    "metrics",
    "export",
)

_TYPE_WEIGHTS: dict[str, float] = {
    "employee_review": 1.0,
    "former_employee_review": 1.0,
    "interview_experience": 0.9,
    "salary_report": 0.9,
    "social_discussion": 0.7,
    "customer_complaint": 0.5,
    "news_article": 0.4,
    "other": 0.4,
    "job_ad": 0.3,
    "unclear": 0.2,
}


def _parse_rating_max(scale: str | None) -> float:
    if not scale:
        return 5.0
    text = scale.strip().lower().replace(",", ".")
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–/a]\s*(\d+(?:\.\d+)?)", text)
    if range_match is not None:
        maximum = float(range_match.group(2))
        return maximum if maximum > 0 else 5.0
    single_match = re.search(r"(\d+(?:\.\d+)?)", text)
    if single_match is not None:
        maximum = float(single_match.group(1))
        return maximum if maximum > 0 else 5.0
    return 5.0


def _normalize_rating(value: float, scale: str | None) -> float:
    maximum = _parse_rating_max(scale)
    normalized = value * 5.0 / maximum if maximum != 5.0 else value
    return min(5.0, max(0.0, normalized))


def _stage_import(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    inbox_dir = settings.data_dir / "imports"
    result = CuratedImportAdapter().import_records(conn, inbox_dir, settings)
    return {
        "source": result.source_key,
        "seen": result.seen,
        "imported": result.imported,
        "rejected": result.rejected,
        "errors": result.errors,
    }


def _stage_normalize(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT
            id, body, title, pros, cons,
            source_rating, rating_scale, published_at
        FROM records
        WHERE processing_status = 'extracted'
        ORDER BY id
        """
    ).fetchall()
    now = utc_now_iso()
    processed = 0
    for row in rows:
        record_id = int(row["id"])
        body = normalize_text(str(row["body"] or ""))
        title = normalize_text(str(row["title"])) if row["title"] is not None else None
        pros = normalize_text(str(row["pros"])) if row["pros"] is not None else None
        cons = normalize_text(str(row["cons"])) if row["cons"] is not None else None

        raw_published = row["published_at"]
        published_at: str | None = None
        if raw_published is not None and str(raw_published).strip():
            published_at = parse_spanish_date(str(raw_published))

        normalized_rating: float | None = None
        if row["source_rating"] is not None:
            normalized_rating = _normalize_rating(
                float(row["source_rating"]),
                str(row["rating_scale"]) if row["rating_scale"] is not None else None,
            )

        simhash_value = "0x" + format(simhash64(body), "016x")
        body_sha256 = hashlib.sha256(body.encode("utf-8")).hexdigest()
        conn.execute(
            """
            UPDATE records
            SET body = ?,
                title = ?,
                pros = ?,
                cons = ?,
                published_at = ?,
                normalized_rating = ?,
                simhash = ?,
                body_sha256 = ?,
                processing_status = 'normalized',
                updated_at = ?
            WHERE id = ?
            """,
            (
                body,
                title,
                pros,
                cons,
                published_at,
                normalized_rating,
                simhash_value,
                body_sha256,
                now,
                record_id,
            ),
        )
        processed += 1
    conn.commit()
    return {"processed": processed}


def _stage_resolve(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT id, company_hint, body
        FROM records
        WHERE processing_status = 'normalized'
        ORDER BY id
        """
    ).fetchall()
    now = utc_now_iso()
    matched = 0
    unresolved = 0
    for row in rows:
        record_id = int(row["id"])
        hint = str(row["company_hint"]) if row["company_hint"] is not None else None
        body = str(row["body"] or "")
        company_id, confidence, reason = resolve_company(conn, hint, body)
        evidence = None if reason == "no_guatemala_evidence" else reason
        conn.execute(
            """
            UPDATE records
            SET company_id = ?,
                company_match_confidence = ?,
                guatemala_evidence = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (company_id, confidence, evidence, now, record_id),
        )
        if company_id is not None:
            matched += 1
        else:
            unresolved += 1
    conn.commit()
    return {"processed": len(rows), "matched": matched, "unresolved": unresolved}


def _stage_classify(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    topic_config = load_topic_config(settings.config_dir / "topics.es-gt.yaml")
    rows = conn.execute(
        """
        SELECT
            r.id AS id,
            r.title AS title,
            r.body AS body,
            r.pros AS pros,
            r.cons AS cons,
            r.record_type AS record_type,
            r.job_title AS job_title,
            r.employment_status AS employment_status,
            r.guatemala_evidence AS guatemala_evidence,
            s.kind AS source_kind
        FROM records r
        JOIN sources s ON s.id = r.source_id
        WHERE r.processing_status = 'normalized'
        ORDER BY r.id
        """
    ).fetchall()
    now = utc_now_iso()
    processed = 0
    topic_count = 0
    for row in rows:
        record_id = int(row["id"])
        parts = [
            str(row["title"] or ""),
            str(row["body"] or ""),
            str(row["pros"] or ""),
            str(row["cons"] or ""),
        ]
        combined = "\n".join(part for part in parts if part)

        existing_type = str(row["record_type"] or "").strip()
        hint = existing_type if existing_type and existing_type != "unclear" else None
        record_type = classify_record_type(
            combined,
            hint=hint,
            source_kind=str(row["source_kind"]),
            job_title=str(row["job_title"]) if row["job_title"] is not None else None,
            employment_status=(
                str(row["employment_status"])
                if row["employment_status"] is not None
                else None
            ),
        )

        hits = classify_topics(combined, topic_config)
        conn.execute("DELETE FROM record_topics WHERE record_id = ?", (record_id,))
        topic_payload: list[dict[str, Any]] = []
        for hit in hits:
            if hit.matched_terms:
                term_sentiments = [
                    sentence_sentiment(combined, term) for term in hit.matched_terms
                ]
                topic_sentiment = sum(term_sentiments) / len(term_sentiments)
            else:
                topic_sentiment = score_sentiment(combined)
            conn.execute(
                """
                INSERT INTO record_topics (
                    record_id, topic, sentiment, confidence, matched_terms
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(record_id, topic) DO UPDATE SET
                    sentiment = excluded.sentiment,
                    confidence = excluded.confidence,
                    matched_terms = excluded.matched_terms
                """,
                (
                    record_id,
                    hit.topic,
                    topic_sentiment,
                    hit.confidence,
                    json.dumps(hit.matched_terms, ensure_ascii=False),
                ),
            )
            topic_payload.append(
                {
                    "topic": hit.topic,
                    "matched_terms": hit.matched_terms,
                    "confidence": hit.confidence,
                    "sentiment": topic_sentiment,
                }
            )
            topic_count += 1

        overall_sentiment = score_sentiment(combined)
        type_weight = _TYPE_WEIGHTS.get(record_type, 0.2)
        has_evidence = 1.0 if str(row["guatemala_evidence"] or "").strip() else 0.0
        relevance = (
            0.4 * type_weight
            + 0.3 * min(1.0, len(hits) / 3.0)
            + 0.3 * has_evidence
        )
        relevance = max(0.0, min(1.0, relevance))
        conn.execute(
            """
            UPDATE records
            SET record_type = ?,
                sentiment = ?,
                topics_json = ?,
                relevance_score = ?,
                processing_status = 'classified',
                updated_at = ?
            WHERE id = ?
            """,
            (
                record_type,
                overall_sentiment,
                json.dumps(topic_payload, ensure_ascii=False),
                relevance,
                now,
                record_id,
            ),
        )
        processed += 1
    conn.commit()
    return {"processed": processed, "topics": topic_count}


def _stage_dedupe(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    pairs = find_near_duplicates(conn)
    marked = mark_duplicates(conn, pairs)
    return {"pairs": len(pairs), "marked": marked}


def _stage_validate(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    return dict(apply_validation(conn))


def promote_approved_records(conn: sqlite3.Connection) -> int:
    """Promote eligible approved records to ``published`` before export."""

    cursor = conn.execute(
        """
        UPDATE records
        SET processing_status = 'published', updated_at = ?
        WHERE processing_status = 'approved'
          AND publication_eligible = 1
        """,
        (utc_now_iso(),),
    )
    conn.commit()
    return int(cursor.rowcount) if cursor.rowcount and cursor.rowcount > 0 else 0


def _stage_metrics(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    company_rows = conn.execute("SELECT id FROM companies ORDER BY id").fetchall()
    for company_row in company_rows:
        compute_company_metrics(
            conn,
            int(company_row["id"]),
            algorithm_version=settings.algorithm_version,
            thresholds=settings.thresholds,
        )
    return {"companies": len(company_rows)}


def _stage_export(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    promoted = promote_approved_records(conn)
    manifest = export_public(conn, settings)
    return {**manifest, "promoted": promoted}


_STAGE_HANDLERS: dict[
    str, Callable[[sqlite3.Connection, Settings], dict[str, Any]]
] = {
    "import": _stage_import,
    "normalize": _stage_normalize,
    "resolve": _stage_resolve,
    "classify": _stage_classify,
    "dedupe": _stage_dedupe,
    "validate": _stage_validate,
    "metrics": _stage_metrics,
    "export": _stage_export,
}


def _run_stage(
    conn: sqlite3.Connection,
    stage: str,
    settings: Settings,
) -> dict[str, Any]:
    started_at = utc_now_iso()
    cursor = conn.execute(
        "INSERT INTO processing_runs (stage, started_at, status) VALUES (?, ?, 'running')",
        (stage, started_at),
    )
    run_id = int(cursor.lastrowid or 0)
    conn.commit()
    try:
        stats = _STAGE_HANDLERS[stage](conn, settings)
    except Exception as exc:
        conn.execute(
            """
            UPDATE processing_runs
            SET finished_at = ?, status = 'failed', error = ?
            WHERE id = ?
            """,
            (utc_now_iso(), f"{type(exc).__name__}: {exc}", run_id),
        )
        conn.commit()
        logger.exception("Pipeline stage %s failed", stage)
        raise
    conn.execute(
        """
        UPDATE processing_runs
        SET finished_at = ?, status = 'succeeded', stats = ?
        WHERE id = ?
        """,
        (
            utc_now_iso(),
            json.dumps(stats, ensure_ascii=False, sort_keys=True, default=str),
            run_id,
        ),
    )
    conn.commit()
    logger.info("Pipeline stage %s finished", stage)
    return stats


def run_pipeline(
    settings: Settings,
    stages: list[str] | None = None,
) -> dict[str, Any]:
    """Run selected pipeline stages (default: all) each wrapped in ``processing_runs``."""

    selected = list(STAGES) if stages is None else [stage.strip() for stage in stages]
    selected = [stage for stage in selected if stage]
    unknown = [stage for stage in selected if stage not in _STAGE_HANDLERS]
    if unknown:
        raise ValueError(f"unknown pipeline stage(s): {', '.join(unknown)}")

    conn = connect(settings.db_path)
    try:
        results: dict[str, Any] = {}
        for stage in selected:
            results[stage] = _run_stage(conn, stage, settings)
        return results
    finally:
        conn.close()
