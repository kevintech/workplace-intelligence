"""Source adapter interfaces."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from wpi.config import Settings


@dataclass
class ImportResult:
    """Outcome of an adapter import run."""

    source_key: str
    seen: int = 0
    imported: int = 0
    rejected: int = 0
    errors: list[str] = field(default_factory=list)


class SourceAdapter(Protocol):
    """Protocol implemented by all source adapters."""

    key: str

    def import_records(
        self,
        conn: sqlite3.Connection,
        inbox_dir: Path,
        settings: Settings,
    ) -> ImportResult: ...
