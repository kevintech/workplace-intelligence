"""Tests for the offline Reddit listing parser and client configuration gate."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from wpi.adapters.reddit_api import RedditClient, RedditNotConfigured, parse_listing
from wpi.models import NormalizedRecord

FIXTURE = Path(__file__).parent / "fixtures" / "reddit_listing.json"


def _load_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_parse_listing_fixture_produces_normalized_records() -> None:
    records = parse_listing(_load_fixture())
    assert len(records) == 3
    assert all(isinstance(record, NormalizedRecord) for record in records)
    assert [record.source_record_id for record in records] == ["abc123", "def456", "partial1"]

    first = records[0]
    assert first.source_key == "reddit_guatemala"
    assert first.title == "Ambiente laboral en Banco Industrial"
    assert "Trabajé dos años en Banco Industrial Guatemala" in first.body
    assert first.url == (
        "https://www.reddit.com/r/guatemala/comments/abc123/"
        "ambiente_laboral_banco_industrial/"
    )
    assert first.published_at == "2026-01-01T00:00:00Z"
    assert first.record_type_hint == "social_discussion"
    assert first.raw_meta == {
        "author_flair": "Guatemala",
        "score": 42,
        "num_comments": 8,
        "subreddit": "guatemala",
    }

    # Empty selftext falls back to the title; an absolute permalink is preserved.
    second = records[1]
    assert second.body == "¿Cómo es trabajar en Tigo Guatemala?"
    assert second.url == "https://www.reddit.com/r/guatemala/comments/def456/como_es_trabajar_tigo/"
    assert second.published_at == "2026-01-02T00:00:00Z"

    # [deleted] markers are stripped from mixed content and stickied posts are skipped.
    third = records[2]
    assert third.body == "Esta empresa paga a tiempo y respeta las prestaciones."
    assert "[deleted]" not in third.body
    assert "sticky1" not in {record.source_record_id for record in records}
    assert "removed1" not in {record.source_record_id for record in records}


def test_parse_listing_handles_non_listing_payloads() -> None:
    assert parse_listing({}) == []
    assert parse_listing({"data": {"children": []}}) == []
    assert parse_listing({"data": {"children": ["not-a-dict"]}}) == []


def test_reddit_client_requires_credentials() -> None:
    with pytest.raises(RedditNotConfigured):
        RedditClient(None, None, "test-agent")
    with pytest.raises(RedditNotConfigured):
        RedditClient("", "secret", "test-agent")
    with pytest.raises(RedditNotConfigured):
        RedditClient("client-id", None, "test-agent")


def test_reddit_client_constructs_without_network_when_configured() -> None:
    client = RedditClient("client-id", "client-secret", "test-agent")
    assert client.client_id == "client-id"
    assert client.user_agent == "test-agent"
