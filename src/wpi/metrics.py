"""Per-company aggregate metrics stored in ``company_metrics``."""

from __future__ import annotations

import re
import sqlite3

from wpi.config import Thresholds
from wpi.db import utc_now_iso


def _parse_scale_max(scale: str | None) -> float:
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
    maximum = _parse_scale_max(scale)
    normalized = value * 5.0 / maximum if maximum != 5.0 else value
    if normalized < 0.0:
        return 0.0
    if normalized > 5.0:
        return 5.0
    return normalized


def compute_company_metrics(
    conn: sqlite3.Connection,
    company_id: int,
    *,
    algorithm_version: str,
    thresholds: Thresholds,
) -> dict[str, float]:
    """Compute and persist metrics for one company under ``algorithm_version``."""

    rows = conn.execute(
        """
        SELECT
            r.id AS id,
            r.processing_status AS processing_status,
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

    metrics: dict[str, float] = {}
    metric_rows: list[tuple[str, float, int]] = []

    def add_metric(key: str, value: float, n: int) -> None:
        metrics[key] = value
        metric_rows.append((key, value, n))

    record_count = len(rows)
    published_count = sum(1 for row in rows if str(row["processing_status"]) == "published")
    add_metric("record_count", float(record_count), record_count)
    add_metric("published_count", float(published_count), published_count)

    record_ids = [int(row["id"]) for row in rows]
    topic_counts: dict[str, int] = {}
    topic_sentiments: dict[str, list[float]] = {}
    if record_ids:
        placeholders = ",".join("?" for _ in record_ids)
        topic_rows = conn.execute(
            f"""
            SELECT topic, sentiment
            FROM record_topics
            WHERE record_id IN ({placeholders})
            ORDER BY topic
            """,
            record_ids,
        ).fetchall()
        for topic_row in topic_rows:
            topic = str(topic_row["topic"])
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
            if topic_row["sentiment"] is not None:
                topic_sentiments.setdefault(topic, []).append(float(topic_row["sentiment"]))

    for topic in sorted(topic_counts):
        count = topic_counts[topic]
        if count < thresholds.min_n_topic:
            continue
        add_metric(f"topic.{topic}", float(count), count)
        sentiments = topic_sentiments.get(topic, [])
        if len(sentiments) >= thresholds.min_n_topic and sentiments:
            mean = sum(sentiments) / len(sentiments)
            add_metric(f"sentiment.{topic}", mean, len(sentiments))

    ratings: list[float] = []
    for row in rows:
        if row["normalized_rating"] is not None:
            value = float(row["normalized_rating"])
            ratings.append(min(5.0, max(0.0, value)))
        elif row["source_rating"] is not None:
            value = float(row["source_rating"])
            ratings.append(_normalize_rating(value, row["rating_scale"]))
    if ratings and len(ratings) >= thresholds.min_n_rating:
        add_metric("rating.mean", sum(ratings) / len(ratings), len(ratings))

    source_counts: dict[str, int] = {}
    for row in rows:
        key = str(row["source_key"])
        source_counts[key] = source_counts.get(key, 0) + 1
    for key in sorted(source_counts):
        count = source_counts[key]
        add_metric(f"source.{key}.count", float(count), count)

    conn.execute(
        "DELETE FROM company_metrics WHERE company_id = ? AND algorithm_version = ?",
        (company_id, algorithm_version),
    )
    now = utc_now_iso()
    for key, value, n in metric_rows:
        conn.execute(
            """
            INSERT INTO company_metrics (
                company_id, metric_key, value, n, source_breakdown,
                computed_at, algorithm_version
            ) VALUES (?, ?, ?, ?, NULL, ?, ?)
            """,
            (company_id, key, value, n, now, algorithm_version),
        )
    conn.commit()
    return metrics
