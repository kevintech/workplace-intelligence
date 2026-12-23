"""Tests for compliance decisions, policy updates, and robots.txt parsing."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from wpi.compliance import (
    SourceNotAllowed,
    assert_allowed,
    decide,
    get_policy,
    mark_blocked,
    record_robots,
    set_policy_status,
)
from wpi.db import apply_migrations


@pytest.fixture()
def migrated_conn(conn: sqlite3.Connection, migrations_dir: Path) -> sqlite3.Connection:
    apply_migrations(conn, migrations_dir)
    return conn


def test_curated_is_allowed_out_of_the_box(migrated_conn: sqlite3.Connection) -> None:
    policy = get_policy(migrated_conn, "curated")
    assert policy is not None
    assert policy["status"] == "approved"
    assert policy["enabled"] == 1

    decision = decide(migrated_conn, "curated")
    assert decision.allowed is True
    assert decision.status == "approved"
    assert decision.source_key == "curated"
    assert_allowed(migrated_conn, "curated")


def test_reddit_pending_is_refused(migrated_conn: sqlite3.Connection) -> None:
    decision = decide(migrated_conn, "reddit_guatemala")
    assert decision.allowed is False
    assert decision.status == "pending"
    with pytest.raises(SourceNotAllowed):
        assert_allowed(migrated_conn, "reddit_guatemala")


def test_computrabajo_prohibited_is_refused(migrated_conn: sqlite3.Connection) -> None:
    decision = decide(migrated_conn, "computrabajo_gt")
    assert decision.allowed is False
    assert decision.status == "prohibited"
    with pytest.raises(SourceNotAllowed):
        assert_allowed(migrated_conn, "computrabajo_gt")


def test_approve_then_revoke_flips_decision(migrated_conn: sqlite3.Connection) -> None:
    set_policy_status(
        migrated_conn,
        "reddit_guatemala",
        "approved",
        reviewer="tester",
        note="reviewed ToS",
        now=datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc),
    )
    approved = decide(migrated_conn, "reddit_guatemala")
    assert approved.allowed is True
    assert approved.status == "approved"
    assert_allowed(migrated_conn, "reddit_guatemala")

    policy = get_policy(migrated_conn, "reddit_guatemala")
    assert policy is not None
    assert policy["enabled"] == 1
    assert policy["reviewed_by"] == "tester"
    assert policy["reviewed_at"] == "2026-12-23T18:00:00Z"
    assert policy["notes"] == "reviewed ToS"

    set_policy_status(
        migrated_conn,
        "reddit_guatemala",
        "pending",
        reviewer="tester",
        note="revoked",
    )
    revoked = decide(migrated_conn, "reddit_guatemala")
    assert revoked.allowed is False
    assert revoked.status == "pending"
    with pytest.raises(SourceNotAllowed):
        assert_allowed(migrated_conn, "reddit_guatemala")


def test_expired_policy_denies(migrated_conn: sqlite3.Connection) -> None:
    migrated_conn.execute(
        "UPDATE source_policies SET expires_at = ? "
        "WHERE source_id = (SELECT id FROM sources WHERE key = 'curated')",
        ("2020-01-01T00:00:00Z",),
    )
    decision = decide(migrated_conn, "curated")
    assert decision.allowed is False
    assert decision.status == "approved"
    assert "expired" in decision.reason
    with pytest.raises(SourceNotAllowed):
        assert_allowed(migrated_conn, "curated")


def test_future_expiration_still_allows(migrated_conn: sqlite3.Connection) -> None:
    migrated_conn.execute(
        "UPDATE source_policies SET expires_at = ? "
        "WHERE source_id = (SELECT id FROM sources WHERE key = 'curated')",
        ("2099-01-01T00:00:00Z",),
    )
    assert decide(migrated_conn, "curated").allowed is True


def test_mark_blocked_denies_until_reapproved(migrated_conn: sqlite3.Connection) -> None:
    mark_blocked(migrated_conn, "curated", reason="unexpected load", days=7)
    decision = decide(migrated_conn, "curated")
    assert decision.allowed is False
    assert decision.status == "blocked"
    assert "blocked until" in decision.reason

    policy = get_policy(migrated_conn, "curated")
    assert policy is not None
    assert policy["blocked_until"] is not None
    assert policy["blocked_until"].endswith("Z")
    assert policy["notes"] == "unexpected load"

    set_policy_status(migrated_conn, "curated", "approved", reviewer="tester")
    assert decide(migrated_conn, "curated").allowed is True
    policy = get_policy(migrated_conn, "curated")
    assert policy is not None
    assert policy["blocked_until"] is None


def test_unknown_source_is_refused(migrated_conn: sqlite3.Connection) -> None:
    decision = decide(migrated_conn, "does_not_exist")
    assert decision.allowed is False
    assert decision.status == "missing"
    with pytest.raises(SourceNotAllowed):
        assert_allowed(migrated_conn, "does_not_exist")
    with pytest.raises(KeyError):
        set_policy_status(migrated_conn, "does_not_exist", "approved", reviewer="tester")


def test_record_robots_allows_and_disallows(migrated_conn: sqlite3.Connection) -> None:
    robots_txt = (
        "User-agent: *\n"
        "Disallow: /privado/\n"
        "Allow: /publico/\n"
        "\n"
        "User-agent: BadBot\n"
        "Disallow: /\n"
    )

    assert record_robots(migrated_conn, "reddit_guatemala", robots_txt, "/privado/x") is False
    policy = get_policy(migrated_conn, "reddit_guatemala")
    assert policy is not None
    assert policy["robots_status"] == "disallowed"

    assert record_robots(migrated_conn, "reddit_guatemala", robots_txt, "/publico/x") is True
    policy = get_policy(migrated_conn, "reddit_guatemala")
    assert policy is not None
    assert policy["robots_status"] == "allowed"
