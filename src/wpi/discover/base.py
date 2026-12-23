"""Protocols and data types for web search discovery providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SearchResult:
    url: str
    title: str
    snippet: str
    provider: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, limit: int = 10) -> list[SearchResult]: ...
