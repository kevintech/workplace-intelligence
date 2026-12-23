"""Offline-testable Reddit Data API client and listing parser.

The network methods are only used when explicitly called by a caller whose
source policy has been approved.  Tests exercise :func:`parse_listing` against
local fixtures and verify that constructing a client without credentials fails.
"""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from wpi.config import DEFAULT_USER_AGENT
from wpi.extract.dates_es import normalize_text
from wpi.models import NormalizedRecord

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
OAUTH_BASE_URL = "https://oauth.reddit.com"
REDDIT_BASE_URL = "https://www.reddit.com"
MIN_REQUEST_INTERVAL_S = 1.0

key = "reddit_guatemala"
subreddit = "guatemala"

_MARKER_RE = re.compile(r"\[(?:removed|deleted)\]", re.IGNORECASE)


class RedditNotConfigured(RuntimeError):
    """Raised when Reddit API credentials or configuration are missing."""


class RedditClient:
    """Minimal OAuth client for the official Reddit Data API."""

    key = "reddit_guatemala"

    def __init__(
        self,
        client_id: str | None,
        client_secret: str | None,
        user_agent: str = DEFAULT_USER_AGENT,
        *,
        timeout_s: int = 30,
        min_interval_s: float = MIN_REQUEST_INTERVAL_S,
    ) -> None:
        if not client_id or not client_secret or not user_agent:
            raise RedditNotConfigured("Reddit API credentials are not configured")
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.min_interval_s = min_interval_s
        self._token: str | None = None
        self._last_request_at: float | None = None

    def get_token(self) -> str:
        """Fetch an application-only OAuth token using HTTP Basic auth."""

        credentials = f"{self.client_id}:{self.client_secret}".encode()
        basic = base64.b64encode(credentials).decode("ascii")
        body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")
        payload = self._request(
            "POST",
            TOKEN_URL,
            data=body,
            headers={
                "Authorization": f"Basic {basic}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise RedditNotConfigured("Reddit token response did not include access_token")
        self._token = token
        return token

    def search(self, subreddit: str, query: str, limit: int = 25) -> dict[str, Any]:
        """Search a subreddit through the OAuth API and return the raw listing."""

        if self._token is None:
            self.get_token()
        params = urllib.parse.urlencode(
            {
                "q": query,
                "restrict_sr": "1",
                "sort": "new",
                "limit": str(limit),
            }
        )
        url = f"{OAUTH_BASE_URL}/r/{urllib.parse.quote(subreddit)}/search?{params}"
        return self._request(
            "GET",
            url,
            headers={"Authorization": f"bearer {self._token}"},
        )

    def _request(
        self,
        method: str,
        url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if not self.client_id or not self.client_secret:
            raise RedditNotConfigured("Reddit API credentials are not configured")

        now = time.monotonic()
        if self._last_request_at is not None:
            elapsed = now - self._last_request_at
            wait = self.min_interval_s - elapsed
            if wait > 0:
                time.sleep(wait)

        request_headers = {"User-Agent": self.user_agent}
        if headers:
            request_headers.update(headers)
        request = urllib.request.Request(
            url,
            data=data,
            headers=request_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read()
        finally:
            self._last_request_at = time.monotonic()

        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("Reddit API returned a non-object payload")
        return {str(key): value for key, value in parsed.items()}


def _epoch_to_iso(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        timestamp = float(value)
    except (TypeError, ValueError):
        return None
    try:
        dt = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _permalink_url(permalink: Any) -> str | None:
    if not isinstance(permalink, str):
        return None
    value = permalink.strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if not value.startswith("/"):
        value = "/" + value
    return f"{REDDIT_BASE_URL}{value}"


def _strip_markers(text: str) -> str:
    return normalize_text(_MARKER_RE.sub(" ", text))


def parse_listing(payload: dict[str, Any]) -> list[NormalizedRecord]:
    """Map a Reddit listing payload to normalized records without network access."""

    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    children = data.get("children")
    if not isinstance(children, list):
        return []

    records: list[NormalizedRecord] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        item = child.get("data")
        if not isinstance(item, dict):
            continue
        if item.get("stickied"):
            continue

        raw_id = item.get("id")
        if raw_id is None:
            continue
        record_id = str(raw_id).strip()
        if not record_id:
            continue

        raw_title = item.get("title")
        title = normalize_text(str(raw_title)) if isinstance(raw_title, str) and raw_title else None
        raw_selftext = item.get("selftext")
        selftext = raw_selftext if isinstance(raw_selftext, str) else ""
        stripped_selftext = selftext.strip().lower()
        if stripped_selftext in {"[removed]", "[deleted]"}:
            continue

        body_source = selftext if selftext.strip() else (title or "")
        body = _strip_markers(body_source)
        if not body and title:
            body = _strip_markers(title)
        if not body:
            continue

        raw_meta: dict[str, Any] = {
            "author_flair": item.get("author_flair_text"),
            "score": item.get("score"),
            "num_comments": item.get("num_comments"),
            "subreddit": item.get("subreddit"),
        }
        records.append(
            NormalizedRecord(
                source_key=RedditApiAdapter.key,
                source_record_id=record_id,
                url=_permalink_url(item.get("permalink")),
                title=title,
                body=body,
                published_at=_epoch_to_iso(item.get("created_utc")),
                record_type_hint="social_discussion",
                raw_meta=raw_meta,
            )
        )
    return records


class RedditApiAdapter:
    """Adapter metadata for the Reddit r/guatemala source."""

    key = key
    subreddit = subreddit
