"""Record validation, PII scrubbing, and moderation quarantine."""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
import unicodedata

from wpi.db import utc_now_iso
from wpi.extract.dates_es import normalize_text
from wpi.models import ValidationResult
from wpi.nlp.pii import scrub_pii

logger = logging.getLogger(__name__)

SENSITIVE_PATTERNS: list[str] = [
    r"\bacoso(?:\s+(?:sexual|laboral))?\b",
    r"\bhostigamiento\b",
    r"\bdiscriminaci[oó]n\b",
    r"\bamenaza\w*\b",
    r"\bsoborno\w*\b",
    r"\bfraude\w*\b",
    r"\bagresi[oó]n\b",
    r"\bviolaci[oó]n\b",
    r"\bme despidieron por\b",
    r"\brobo\b",
    r"\bfalsific\w*\b",
    r"\blavado de dinero\b",
    r"\bmuerte\b",
    r"\bsuicidio\b",
]

_COMPILED_SENSITIVE = [re.compile(pattern, re.IGNORECASE) for pattern in SENSITIVE_PATTERNS]

NEGATIVE_RECORD_TYPES = {"customer_complaint", "job_ad", "unclear", "news_article"}

_MIN_BODY_CHARS = 40
_POLICY_VERSION = "policy-v1"


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def _sensitive_matches(text: str) -> list[str]:
    if not text:
        return []
    folded = _fold(text)
    matches: list[str] = []
    for pattern in _COMPILED_SENSITIVE:
        for found in pattern.finditer(folded):
            matches.append(found.group(0))
            break
    return matches


def _combined_text(row: sqlite3.Row) -> str:
    parts = [
        str(row["title"] or ""),
        str(row["body"] or ""),
        str(row["pros"] or ""),
        str(row["cons"] or ""),
    ]
    return " ".join(part for part in parts if part)


def _fetch_record(conn: sqlite3.Connection, record_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            r.*,
            s.key AS source_key,
            p.status AS policy_status,
            p.auto_approve_eligible AS auto_approve_eligible
        FROM records r
        JOIN sources s ON s.id = r.source_id
        LEFT JOIN source_policies p ON p.source_id = s.id
        WHERE r.id = ?
        """,
        (record_id,),
    ).fetchone()


def evaluate_record(conn: sqlite3.Connection, record_id: int) -> ValidationResult:
    """Evaluate whether a record is eligible for publication or needs quarantine."""

    row = _fetch_record(conn, record_id)
    if row is None:
        raise ValueError(f"record not found: {record_id}")

    quarantine_reasons = [f"sensitive:{match}" for match in _sensitive_matches(_combined_text(row))]

    reasons: list[str] = []
    if row["company_id"] is None:
        reasons.append("no_company")
    if str(row["record_type"]) in NEGATIVE_RECORD_TYPES:
        reasons.append("negative_record_type")
    if not str(row["guatemala_evidence"] or "").strip():
        reasons.append("no_guatemala_evidence")
    body = str(row["body"] or "")
    if len(body.strip()) < _MIN_BODY_CHARS:
        reasons.append("body_too_short")

    pii_found = False
    for field in ("body", "title", "pros", "cons"):
        value = row[field]
        if value:
            _, findings = scrub_pii(str(value))
            if findings:
                pii_found = True
                break
    if pii_found:
        reasons.append("pii_detected")

    if str(row["source_key"]) == "curated" and not str(row["consent_basis"] or "").strip():
        reasons.append("missing_consent_basis")

    if row["policy_status"] != "approved":
        reasons.append("policy_not_approved")
    if int(row["auto_approve_eligible"] or 0) != 1:
        reasons.append("auto_approve_disallowed")

    if quarantine_reasons:
        return ValidationResult(
            eligible=False,
            reasons=reasons,
            quarantine_reasons=quarantine_reasons,
        )
    if reasons:
        return ValidationResult(eligible=False, reasons=reasons, quarantine_reasons=[])
    return ValidationResult(eligible=True, reasons=[], quarantine_reasons=[])


def _scrub_record(conn: sqlite3.Connection, record_id: int) -> bool:
    row = conn.execute(
        "SELECT body, title, pros, cons, body_sha256, updated_at FROM records WHERE id = ?",
        (record_id,),
    ).fetchone()
    if row is None:
        return False

    updates: dict[str, str] = {}
    any_findings = False
    for field in ("body", "title", "pros", "cons"):
        value = row[field]
        if not value:
            continue
        scrubbed, findings = scrub_pii(str(value))
        if findings:
            updates[field] = scrubbed
            any_findings = True
    if not any_findings:
        return False

    new_body = updates.get("body", str(row["body"] or ""))
    new_title = updates.get("title", row["title"])
    new_pros = updates.get("pros", row["pros"])
    new_cons = updates.get("cons", row["cons"])
    body_sha = str(row["body_sha256"] or "")
    if "body" in updates:
        body_sha = hashlib.sha256(normalize_text(new_body).encode("utf-8")).hexdigest()
    conn.execute(
        """
        UPDATE records
        SET body = ?, title = ?, pros = ?, cons = ?, body_sha256 = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_body, new_title, new_pros, new_cons, body_sha, utc_now_iso(), record_id),
    )
    return True


def apply_validation(
    conn: sqlite3.Connection,
    *,
    source_key: str | None = None,
) -> dict[str, int]:
    """Scrub PII and validate pending records, updating statuses and moderation queue."""

    if source_key is None:
        rows = conn.execute(
            """
            SELECT id FROM records
            WHERE processing_status IN ('extracted', 'normalized', 'classified')
            ORDER BY id
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT r.id AS id
            FROM records r
            JOIN sources s ON s.id = r.source_id
            WHERE s.key = ?
              AND r.processing_status IN ('extracted', 'normalized', 'classified')
            ORDER BY r.id
            """,
            (source_key,),
        ).fetchall()

    stats = {
        "processed": 0,
        "approved": 0,
        "validated": 0,
        "quarantined": 0,
        "scrubbed": 0,
    }
    now = utc_now_iso()

    for row in rows:
        record_id = int(row["id"])
        # Evaluate BEFORE scrubbing: scrubbing replaces PII with placeholders, so a
        # post-scrub evaluation would never see the PII and would auto-approve the
        # record, leaking "[EMAIL]"/"[TELÉFONO]"/"[USUARIO]" into published excerpts.
        result = evaluate_record(conn, record_id)
        if _scrub_record(conn, record_id):
            stats["scrubbed"] += 1
        if result.quarantine_reasons:
            conn.execute(
                """
                UPDATE records
                SET processing_status = 'quarantined',
                    publication_eligible = 0,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, record_id),
            )
            existing = conn.execute(
                "SELECT 1 FROM moderation_queue WHERE record_id = ? AND status = 'open'",
                (record_id,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO moderation_queue (record_id, reason, severity, status, created_at)
                    VALUES (?, ?, 'high', 'open', ?)
                    """,
                    (record_id, "; ".join(result.quarantine_reasons), now),
                )
            stats["quarantined"] += 1
        elif result.eligible:
            record_row = conn.execute(
                "SELECT company_id FROM records WHERE id = ?",
                (record_id,),
            ).fetchone()
            company_id = int(record_row["company_id"]) if record_row is not None else 0
            conn.execute(
                """
                UPDATE records
                SET processing_status = 'approved',
                    publication_eligible = 1,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, record_id),
            )
            conn.execute(
                """
                INSERT INTO publication_records (
                    record_id, company_id, public_payload, policy_version,
                    approved_by, approved_at, version
                ) VALUES (?, ?, '{}', ?, 'auto', ?, 1)
                ON CONFLICT(record_id) DO NOTHING
                """,
                (record_id, company_id, _POLICY_VERSION, now),
            )
            stats["approved"] += 1
        else:
            conn.execute(
                """
                UPDATE records
                SET processing_status = 'validated',
                    publication_eligible = 0,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, record_id),
            )
            stats["validated"] += 1
        stats["processed"] += 1

    conn.commit()
    logger.info("Validation finished: %s", stats)
    return stats
