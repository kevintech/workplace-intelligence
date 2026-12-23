"""Source adapters."""

from __future__ import annotations

from wpi.adapters.base import ImportResult, SourceAdapter
from wpi.adapters.curated_import import CuratedImportAdapter

__all__ = ["CuratedImportAdapter", "ImportResult", "SourceAdapter"]
