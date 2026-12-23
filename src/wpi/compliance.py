"""Compliance gate for source policies and robots.txt parsing."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.robotparser import RobotFileParser

from wpi.config import DEFAULT_USER_AGENT
from wpi.db import utc_now_iso

VALID_POLICY_STATUSES = frozenset({"approved", "pending", "prohibited", "blocked"})


class SourceNotAllowed(RuntimeError):
    """Raised when a source does not pass the compliance gate."""


@dataclass(frozen=True)
class PolicyDecision:
    source_key: str
    allowed: bool
    status: str
    reason: str


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _coerce_now(now: datetime | str | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    parsed = _parse_timestamp(now)
    if parsed is None:
        raise ValueError(f"invalid timestamp: {now!r}")
    return parsed


def _format_timestamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_policy(conn: sqlite3.Connection, source_key: str) -> sqlite3.Row | None:
    """Return the policy row joined with source state for ``source_key``."""

    return conn.execute(
        """
        SELECT
            s.id AS source_id,
            s.key AS source_key,
            s.enabled AS enabled,
            p.source_id AS policy_source_id,
            p.status AS status,
            p.robots_url AS robots_url,
            p.robots_status AS robots_status,
            p.tos_url AS tos_url,
            p.tos_verdict AS tos_verdict,
            p.collection_basis AS collection_basis,
            p.reuse_basis AS reuse_basis,
            p.max_rps AS max_rps,
            p.auto_approve_eligible AS auto_approve_eligible,
            p.reviewed_by AS reviewed_by,
            p.reviewed_at AS reviewed_at,
            p.expires_at AS expires_at,
            p.notes AS notes,
            p.blocked_until AS blocked_until,
            p.updated_at AS updated_at
        FROM sources s
        JOIN source_policies p ON p.source_id = s.id
        WHERE s.key = ?
        """,
        (source_key,),
    ).fetchone()


def decide(conn: sqlite3.Connection, source_key: str) -> PolicyDecision:
    """Evaluate the compliance gate for a source."""

    policy = get_policy(conn, source_key)
    if policy is None:
        return PolicyDecision(
            source_key=source_key,
            allowed=False,
            status="missing",
            reason=f"unknown source: {source_key}",
        )

    status = str(policy["status"])
    if not policy["enabled"]:
        return PolicyDecision(
            source_key=source_key,
            allowed=False,
            status=status,
            reason=f"source {source_key} is disabled",
        )

    now = datetime.now(timezone.utc)

    raw_blocked = policy["blocked_until"]
    if raw_blocked is not None:
        blocked_until = _parse_timestamp(raw_blocked)
        if blocked_until is None or blocked_until > now:
            return PolicyDecision(
                source_key=source_key,
                allowed=False,
                status=status,
                reason=f"source {source_key} blocked until {raw_blocked}",
            )

    if status != "approved":
        return PolicyDecision(
            source_key=source_key,
            allowed=False,
            status=status,
            reason=f"policy status for {source_key} is {status}",
        )

    raw_expires = policy["expires_at"]
    if raw_expires is not None:
        expires = _parse_timestamp(raw_expires)
        if expires is None or expires <= now:
            return PolicyDecision(
                source_key=source_key,
                allowed=False,
                status=status,
                reason=f"policy for {source_key} expired at {raw_expires}",
            )

    return PolicyDecision(
        source_key=source_key,
        allowed=True,
        status=status,
        reason="policy approved and source enabled",
    )


def assert_allowed(conn: sqlite3.Connection, source_key: str) -> None:
    """Raise :class:`SourceNotAllowed` unless the source passes the gate."""

    decision = decide(conn, source_key)
    if not decision.allowed:
        raise SourceNotAllowed(decision.reason)


def _source_id(conn: sqlite3.Connection, source_key: str) -> int:
    row = conn.execute("SELECT id FROM sources WHERE key = ?", (source_key,)).fetchone()
    if row is None:
        raise KeyError(f"unknown source: {source_key}")
    return int(row["id"])


def set_policy_status(
    conn: sqlite3.Connection,
    source_key: str,
    status: str,
    *,
    reviewer: str,
    note: str | None = None,
    now: datetime | str | None = None,
) -> None:
    """Update a source policy status and reviewer metadata.

    Approving a policy also enables its source so that the compliance gate can
    allow it; non-approved statuses disable the source.
    """

    if status not in VALID_POLICY_STATUSES:
        raise ValueError(f"invalid policy status: {status}")

    source_id = _source_id(conn, source_key)
    timestamp = _format_timestamp(_coerce_now(now))
    enabled = 1 if status == "approved" else 0

    conn.execute("UPDATE sources SET enabled = ? WHERE id = ?", (enabled, source_id))
    conn.execute(
        """
        UPDATE source_policies
        SET status = ?,
            reviewed_by = ?,
            reviewed_at = ?,
            notes = COALESCE(?, notes),
            blocked_until = CASE WHEN ? = 'approved' THEN NULL ELSE blocked_until END,
            updated_at = ?
        WHERE source_id = ?
        """,
        (status, reviewer, timestamp, note, status, timestamp, source_id),
    )
    conn.commit()


def record_robots(
    conn: sqlite3.Connection,
    source_key: str,
    robots_txt: str,
    path: str,
) -> bool:
    """Parse robots.txt text, store the verdict, and return whether ``path`` is allowed."""

    parser = RobotFileParser()
    parser.parse(robots_txt.splitlines())
    allowed = bool(parser.can_fetch(DEFAULT_USER_AGENT, path))
    robots_status = "allowed" if allowed else "disallowed"

    source_id = _source_id(conn, source_key)
    conn.execute(
        """
        UPDATE source_policies
        SET robots_status = ?,
            updated_at = ?
        WHERE source_id = ?
        """,
        (robots_status, utc_now_iso(), source_id),
    )
    conn.commit()
    return allowed


def mark_blocked(
    conn: sqlite3.Connection,
    source_key: str,
    *,
    reason: str,
    days: int = 7,
) -> None:
    """Block a source for ``days`` days and record the reason."""

    source_id = _source_id(conn, source_key)
    now = datetime.now(timezone.utc)
    blocked_until = _format_timestamp(now + timedelta(days=days))
    conn.execute(
        """
        UPDATE source_policies
        SET status = 'blocked',
            blocked_until = ?,
            notes = ?,
            updated_at = ?
        WHERE source_id = ?
        """,
        (blocked_until, reason, _format_timestamp(now), source_id),
    )
    conn.commit()
