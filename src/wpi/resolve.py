"""Company entity resolution against the approved company registry."""

from __future__ import annotations

import re
import sqlite3
import unicodedata

from rapidfuzz import fuzz

GUATEMALA_DEPARTMENTS: tuple[str, ...] = (
    "alta verapaz",
    "baja verapaz",
    "chimaltenango",
    "chiquimula",
    "el progreso",
    "escuintla",
    "guatemala",
    "huehuetenango",
    "izabal",
    "jalapa",
    "jutiapa",
    "peten",
    "quetzaltenango",
    "quiche",
    "retalhuleu",
    "sacatepequez",
    "san marcos",
    "santa rosa",
    "solola",
    "suchitepequez",
    "totonicapan",
    "zacapa",
)

_LEGAL_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("sociedad", "anonima"),
    ("s", "a", "de", "c", "v"),
    ("s", "a", "de", "cv"),
    ("s", "de", "r", "l"),
    ("de", "c", "v"),
    ("s", "a"),
    ("sa",),
    ("limitada",),
    ("ltda",),
    ("corp",),
    ("inc",),
    ("llc",),
    ("guatemala",),
)


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


def _tokens(value: str) -> list[str]:
    folded = _fold(value)
    cleaned = re.sub(r"[^a-z0-9]+", " ", folded)
    return cleaned.split()


def normalize_company_name(name: str) -> str:
    """Normalize a company name: fold accents, strip punctuation and legal suffixes."""

    if not name:
        return ""
    tokens = _tokens(name)
    changed = True
    while tokens and changed:
        changed = False
        for suffix in _LEGAL_SUFFIXES:
            length = len(suffix)
            index = 0
            while index <= len(tokens) - length:
                if tuple(tokens[index : index + length]) == suffix:
                    remaining = tokens[:index] + tokens[index + length :]
                    if remaining:
                        tokens = remaining
                        changed = True
                        continue
                index += 1
    return " ".join(tokens).strip()


def _has_guatemala_evidence(hint: str | None, text: str | None) -> bool:
    combined = _fold(f"{hint or ''} {text or ''}")
    if not combined.strip():
        return False
    if ".gt" in combined or "+502" in combined:
        return True
    if re.search(r"\b(?:guatemala|gt)\b", combined):
        return True
    if re.search(r"\bq(?:\s*[\d.,]+|\b)", combined):
        return True
    for department in GUATEMALA_DEPARTMENTS:
        if re.search(rf"\b{re.escape(department)}\b", combined):
            return True
    return False


def resolve_company(
    conn: sqlite3.Connection,
    hint: str | None,
    text: str,
    *,
    threshold: float = 90.0,
) -> tuple[int | None, float, str | None]:
    """Resolve a record to an approved company id.

    Returns ``(company_id, confidence, reason)``.
    """

    if not _has_guatemala_evidence(hint, text):
        return (None, 0.0, "no_guatemala_evidence")

    raw_target = hint if hint and hint.strip() else text
    target = normalize_company_name(raw_target or "")

    if target:
        alias_row = conn.execute(
            """
            SELECT c.id AS id
            FROM company_aliases a
            JOIN companies c ON c.id = a.company_id
            WHERE a.normalized_alias = ?
              AND c.status = 'approved'
            ORDER BY c.id
            LIMIT 1
            """,
            (target,),
        ).fetchone()
        if alias_row is not None:
            return (int(alias_row["id"]), 1.0, "exact_alias")

        alias_rows = conn.execute(
            """
            SELECT a.company_id AS company_id, a.alias AS alias,
                   a.normalized_alias AS normalized_alias
            FROM company_aliases a
            JOIN companies c ON c.id = a.company_id
            WHERE c.status = 'approved'
            ORDER BY a.company_id, a.id
            """
        ).fetchall()
        for alias in alias_rows:
            for raw_alias in (alias["normalized_alias"], alias["alias"]):
                if normalize_company_name(str(raw_alias or "")) == target:
                    return (int(alias["company_id"]), 1.0, "exact_alias")

        company_rows = conn.execute(
            """
            SELECT id, display_name, legal_name
            FROM companies
            WHERE status = 'approved'
            ORDER BY id
            """
        ).fetchall()

        exact_ids: list[int] = []
        for company in company_rows:
            exact_names = {
                normalize_company_name(str(company["display_name"] or "")),
                normalize_company_name(str(company["legal_name"] or "")),
            }
            exact_names.discard("")
            if target in exact_names and int(company["id"]) not in exact_ids:
                exact_ids.append(int(company["id"]))
        if len(exact_ids) == 1:
            return (exact_ids[0], 1.0, "exact_name")
        if len(exact_ids) > 1:
            return (None, 1.0, "ambiguous")

        names_by_company: dict[int, list[str]] = {}
        for company in company_rows:
            cid = int(company["id"])
            candidates = names_by_company.setdefault(cid, [])
            for raw_name in (company["display_name"], company["legal_name"]):
                normalized = normalize_company_name(str(raw_name or ""))
                if normalized:
                    candidates.append(normalized)
        for alias in alias_rows:
            cid = int(alias["company_id"])
            candidates = names_by_company.setdefault(cid, [])
            for raw_alias in (alias["normalized_alias"], alias["alias"]):
                normalized = normalize_company_name(str(raw_alias or ""))
                if normalized:
                    candidates.append(normalized)

        scores: dict[int, float] = {}
        for cid, company_names in names_by_company.items():
            best_for_company = 0.0
            for name in company_names:
                score = float(fuzz.token_sort_ratio(target, name))
                if score > best_for_company:
                    best_for_company = score
            scores[cid] = best_for_company

        if not scores:
            return (None, 0.0, "no_match")
        best_score = max(scores.values())
        if best_score < threshold:
            return (None, best_score / 100.0, "no_match")

        close = [cid for cid, score in scores.items() if score >= best_score - 5.0]
        if len(close) > 1:
            return (None, best_score / 100.0, "ambiguous")

        best_id = max(scores.items(), key=lambda item: (item[1], -item[0]))[0]
        return (best_id, best_score / 100.0, "fuzzy_match")

    return (None, 0.0, "no_match")
