"""Search discovery interfaces and company query registry."""

from __future__ import annotations

from wpi.discover.base import SearchProvider, SearchResult
from wpi.discover.registry import QUERY_TEMPLATES, build_queries, extract_company_candidates

__all__ = [
    "QUERY_TEMPLATES",
    "SearchProvider",
    "SearchResult",
    "build_queries",
    "extract_company_candidates",
]
