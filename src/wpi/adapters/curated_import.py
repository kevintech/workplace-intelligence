"""Adapter for importing consented curated review records from CSV and JSON files."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from wpi.adapters.base import ImportResult
from wpi.compliance import SourceNotAllowed, assert_allowed
from wpi.config import Settings
from wpi.db import utc_now_iso
from wpi.extract.dates_es import normalize_text
from wpi.models import NormalizedRecord

logger = logging.getLogger(__name__)

ALLOWED_RECORD_TYPES = frozenset(
    {
        "employee_review",
        "former_employee_review",
        "social_discussion",
        "news_article",
        "job_ad",
        "customer_complaint",
        "interview_experience",
        "salary_report",
        "other",
        "unclear",
    }
)

_OPTIONAL_FIELDS = (
    "source_record_id",
    "url",
    "title",
    "pros",
    "cons",
    "rating",
    "rating_scale",
    "published_at",
    "department",
    "job_title",
    "employment_status",
    "recommends",
    "company_hint",
    "record_type_hint",
    "consent_basis",
    "provenance",
)


def _clean_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


def _parse_rating(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("rating must be numeric")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    return float(text.replace(",", "."))


def _parse_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    lowered = normalize_text(str(value)).lower()
    if lowered in {"true", "1", "si", "sí", "yes", "y"}:
        return True
    if lowered in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"invalid boolean value: {value!r}")


class CuratedImportAdapter:
    """Import curated rows from ``<inbox_dir>/*.csv`` and ``*.json``."""

    key = "curated"

    def import_records(
        self,
        conn: sqlite3.Connection,
        inbox_dir: Path,
        settings: Settings,
    ) -> ImportResult:
        assert_allowed(conn, self.key)

        result = ImportResult(source_key=self.key)
        inbox = Path(inbox_dir)
        if not inbox.is_dir():
            return result

        source_row = conn.execute("SELECT id FROM sources WHERE key = ?", (self.key,)).fetchone()
        if source_row is None:
            raise SourceNotAllowed(f"unknown source: {self.key}")
        source_id = int(source_row["id"])

        paths = sorted(
            [*inbox.glob("*.csv"), *inbox.glob("*.json")],
            key=lambda item: item.name,
        )
        for path in paths:
            if not path.is_file():
                continue
            if path.suffix.lower() == ".csv":
                self._import_csv(path, conn, source_id, result)
            elif path.suffix.lower() == ".json":
                self._import_json(path, conn, source_id, result)

        conn.commit()
        logger.info(
            "Curated import finished: seen=%d imported=%d rejected=%d",
            result.seen,
            result.imported,
            result.rejected,
        )
        return result

    def _import_csv(
        self,
        path: Path,
        conn: sqlite3.Connection,
        source_id: int,
        result: ImportResult,
    ) -> None:
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle, skipinitialspace=True)
                if reader.fieldnames is None or "body" not in reader.fieldnames:
                    result.errors.append(f"{path.name}: missing required 'body' column")
                    return
                for row_number, row in enumerate(reader, start=2):
                    result.seen += 1
                    if not self._handle_row(
                        row,
                        conn,
                        source_id,
                        result,
                        error_prefix=f"{path.name}:{row_number}",
                    ):
                        continue
        except (OSError, csv.Error, UnicodeDecodeError) as exc:
            result.errors.append(f"{path.name}: could not read CSV: {exc}")
            result.rejected += 1

    def _import_json(
        self,
        path: Path,
        conn: sqlite3.Connection,
        source_id: int,
        result: ImportResult,
    ) -> None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            result.errors.append(f"{path.name}: could not read JSON: {exc}")
            result.rejected += 1
            return

        if not isinstance(payload, list):
            result.errors.append(f"{path.name}: JSON root must be a list of objects")
            result.rejected += 1
            return

        for index, item in enumerate(payload, start=1):
            result.seen += 1
            if not isinstance(item, Mapping):
                result.rejected += 1
                result.errors.append(f"{path.name}:{index}: row must be an object")
                continue
            self._handle_row(
                item,
                conn,
                source_id,
                result,
                error_prefix=f"{path.name}:{index}",
            )

    def _handle_row(
        self,
        raw_row: Mapping[str, Any],
        conn: sqlite3.Connection,
        source_id: int,
        result: ImportResult,
        *,
        error_prefix: str,
    ) -> bool:
        cleaned = {key: _clean_value(raw_row.get(key)) for key in ("body", *_OPTIONAL_FIELDS)}

        consent_basis = cleaned.get("consent_basis")
        provenance = cleaned.get("provenance")
        if not consent_basis or not provenance:
            result.rejected += 1
            result.errors.append("missing consent_basis/provenance")
            return False

        body = cleaned.get("body")
        if not isinstance(body, str) or not body.strip():
            result.rejected += 1
            result.errors.append(f"{error_prefix}: missing body")
            return False
        body = body.strip()

        try:
            rating = _parse_rating(cleaned.get("rating"))
            recommends = _parse_bool(cleaned.get("recommends"))
            source_record_id = cleaned.get("source_record_id")
            if not isinstance(source_record_id, str) or not source_record_id:
                source_record_id = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
            collected_at = cleaned.get("collected_at")
            if not isinstance(collected_at, str):
                collected_at = utc_now_iso()

            record = NormalizedRecord(
                source_key=self.key,
                source_record_id=source_record_id,
                url=_optional_str(cleaned.get("url")),
                title=_optional_str(cleaned.get("title")),
                body=body,
                pros=_optional_str(cleaned.get("pros")),
                cons=_optional_str(cleaned.get("cons")),
                rating=rating,
                rating_scale=_optional_str(cleaned.get("rating_scale")),
                published_at=_optional_str(cleaned.get("published_at")),
                department=_optional_str(cleaned.get("department")),
                job_title=_optional_str(cleaned.get("job_title")),
                employment_status=_optional_str(cleaned.get("employment_status")),
                recommends=recommends,
                company_hint=_optional_str(cleaned.get("company_hint")),
                record_type_hint=_optional_str(cleaned.get("record_type_hint")),
                consent_basis=str(consent_basis),
                provenance=str(provenance),
                collected_at=collected_at,
            )
        except (ValidationError, ValueError) as exc:
            result.rejected += 1
            result.errors.append(f"{error_prefix}: {exc}")
            return False

        body_sha256 = hashlib.sha256(normalize_text(record.body).encode("utf-8")).hexdigest()
        record_type = (
            record.record_type_hint
            if record.record_type_hint in ALLOWED_RECORD_TYPES
            else "unclear"
        )
        now = utc_now_iso()
        cursor = conn.execute(
            """
            INSERT INTO records (
                source_id,
                source_record_id,
                url,
                record_type,
                company_hint,
                country_code,
                department,
                employment_status,
                job_title,
                source_rating,
                rating_scale,
                published_at,
                collected_at,
                title,
                body,
                pros,
                cons,
                recommends,
                body_sha256,
                language,
                processing_status,
                publication_eligible,
                consent_basis,
                provenance,
                created_at,
                updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            ON CONFLICT(source_id, source_record_id) DO NOTHING
            """,
            (
                source_id,
                record.source_record_id,
                record.url,
                record_type,
                record.company_hint,
                record.country_code,
                record.department,
                record.employment_status,
                record.job_title,
                record.rating,
                record.rating_scale,
                record.published_at,
                record.collected_at,
                record.title,
                record.body,
                record.pros,
                record.cons,
                None if record.recommends is None else int(record.recommends),
                body_sha256,
                record.language,
                "extracted",
                0,
                record.consent_basis,
                record.provenance,
                now,
                now,
            ),
        )
        if cursor.rowcount > 0:
            result.imported += 1
        return True


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)
