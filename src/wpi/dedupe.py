"""Near-duplicate detection using 64-bit SimHash and fuzzy matching."""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3

from rapidfuzz import fuzz

from wpi.db import utc_now_iso
from wpi.extract.dates_es import normalize_text

logger = logging.getLogger(__name__)

_MASK64 = (1 << 64) - 1


def _tokens(text: str) -> list[str]:
    return normalize_text(text).lower().split()


def simhash64(text: str) -> int:
    """Compute a 64-bit SimHash over 3-gram shingles of ``text``."""

    tokens = _tokens(text)
    if not tokens:
        return 0
    if len(tokens) >= 3:
        shingles = [" ".join(tokens[i : i + 3]) for i in range(len(tokens) - 2)]
    else:
        shingles = list(tokens)

    weights = [0] * 64
    for shingle in shingles:
        digest = hashlib.sha256(shingle.encode("utf-8")).digest()
        value = int.from_bytes(digest[:8], "big")
        for bit in range(64):
            if (value >> bit) & 1:
                weights[bit] += 1
            else:
                weights[bit] -= 1

    result = 0
    for bit in range(64):
        if weights[bit] > 0:
            result |= 1 << bit
    return result & _MASK64


def hamming(a: int, b: int) -> int:
    """Return the number of differing bits between two 64-bit integers."""

    return ((a ^ b) & _MASK64).bit_count()


def _parse_simhash(value: object, body: str) -> int:
    if value is not None:
        text = str(value).strip()
        if text:
            try:
                if text.lower().startswith("0x"):
                    return int(text, 16) & _MASK64
                if re.fullmatch(r"[0-9]+", text):
                    return int(text, 10) & _MASK64
                return int(text, 16) & _MASK64
            except ValueError:
                pass
    return simhash64(body)


def find_near_duplicates(
    conn: sqlite3.Connection,
    *,
    max_hamming: int = 3,
) -> list[tuple[int, int]]:
    """Return ``(keep_id, duplicate_id)`` pairs among records of the same company/type."""

    rows = conn.execute(
        """
        SELECT id, company_id, record_type, body, body_sha256, simhash
        FROM records
        WHERE company_id IS NOT NULL
          AND processing_status NOT IN ('rejected', 'removed', 'quarantined')
        ORDER BY company_id, record_type, id
        """
    ).fetchall()

    groups: dict[tuple[int, str], list[sqlite3.Row]] = {}
    for row in rows:
        key = (int(row["company_id"]), str(row["record_type"]))
        groups.setdefault(key, []).append(row)

    pairs: list[tuple[int, int]] = []
    for group_rows in groups.values():
        if len(group_rows) < 2:
            continue
        prepared: list[tuple[int, str, str, int, str]] = []
        for row in group_rows:
            rid = int(row["id"])
            body = str(row["body"] or "")
            body_sha = str(row["body_sha256"] or hashlib.sha256(body.encode("utf-8")).hexdigest())
            sim = _parse_simhash(row["simhash"], body)
            prepared.append((rid, body, body_sha, sim, normalize_text(body).lower()))

        kept: list[tuple[int, str, str, int, str]] = []
        for candidate in prepared:
            duplicate_of: int | None = None
            for representative in kept:
                if candidate[2] == representative[2]:
                    duplicate_of = representative[0]
                    break
                if hamming(candidate[3], representative[3]) <= max_hamming:
                    duplicate_of = representative[0]
                    break
                if (
                    len(candidate[1]) < 500
                    and len(representative[1]) < 500
                    and fuzz.token_set_ratio(candidate[4], representative[4]) >= 92.0
                ):
                    duplicate_of = representative[0]
                    break
            if duplicate_of is not None:
                pairs.append((duplicate_of, candidate[0]))
            else:
                kept.append(candidate)

    pairs.sort(key=lambda item: (item[0], item[1]))
    return pairs


def mark_duplicates(conn: sqlite3.Connection, pairs: list[tuple[int, int]]) -> int:
    """Mark duplicate records as rejected and record the reason in moderation_queue."""

    now = utc_now_iso()
    marked = 0
    for keep_id, duplicate_id in pairs:
        row = conn.execute(
            "SELECT processing_status FROM records WHERE id = ?",
            (duplicate_id,),
        ).fetchone()
        if row is None:
            continue
        cursor = conn.execute(
            """
            UPDATE records
            SET processing_status = 'rejected',
                publication_eligible = 0,
                updated_at = ?
            WHERE id = ?
              AND processing_status NOT IN ('rejected', 'removed')
            """,
            (now, duplicate_id),
        )
        if cursor.rowcount == 0:
            continue
        reason = f"duplicate of record {keep_id}"
        conn.execute(
            """
            INSERT INTO moderation_queue (
                record_id, reason, severity, status, created_at,
                decided_by, decided_at, decision_note
            ) VALUES (?, ?, 'normal', 'rejected', ?, 'dedupe', ?, ?)
            """,
            (duplicate_id, reason, now, now, reason),
        )
        logger.info("Marked record %s as %s", duplicate_id, reason)
        marked += 1
    conn.commit()
    return marked
