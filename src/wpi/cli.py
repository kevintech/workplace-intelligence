"""Command line interface for the workplace-intelligence pipeline."""

from __future__ import annotations

import csv
import json
import logging
import sqlite3
import tomllib
from pathlib import Path
from typing import Any, cast

import click

from wpi.adapters.curated_import import CuratedImportAdapter
from wpi.build import run_site_build
from wpi.compliance import SourceNotAllowed, decide, set_policy_status
from wpi.config import Settings, load_settings
from wpi.db import (
    apply_migrations,
    backup_db,
    connect,
    current_version,
    utc_now_iso,
)
from wpi.deploy import publish
from wpi.export import export_public
from wpi.logging import configure_logging
from wpi.pipeline import STAGES, promote_approved_records, run_pipeline
from wpi.resolve import normalize_company_name

logger = logging.getLogger(__name__)

VALID_COMPANY_STATUSES = frozenset({"approved", "pending_review", "rejected", "merged"})

DEMO_CSV_HEADER = [
    "body",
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
]

DEMO_CONSENT = "DATOS SINTÉTICOS DE DEMOSTRACIÓN: no corresponden a personas reales"
DEMO_PROVENANCE = "seed-demo local sintético"
DEMO_ROWS: list[dict[str, str]] = [
    {
        "body": (
            "[SINTÉTICO] Reseña de demostración: el ambiente laboral en Guatemala fue "
            "respetuoso, el salario llegó puntual y las prestaciones de ley se respetaron."
        ),
        "source_record_id": "demo-001",
        "url": "",
        "title": "Reseña sintética de ambiente laboral",
        "pros": "Ambiente respetuoso, salario puntual",
        "cons": "Ninguno",
        "rating": "4",
        "rating_scale": "1-5",
        "published_at": "2025-01-15",
        "department": "Guatemala",
        "job_title": "Analista",
        "employment_status": "current",
        "recommends": "si",
        "company_hint": "Banco Industrial",
        "record_type_hint": "employee_review",
        "consent_basis": DEMO_CONSENT,
        "provenance": DEMO_PROVENANCE,
    },
    {
        "body": (
            "[SINTÉTICO] Reseña de demostración: los turnos rotativos fueron claros y "
            "la capacitación en Guatemala fue útil, aunque las horas extras eran frecuentes."
        ),
        "source_record_id": "demo-002",
        "url": "",
        "title": "Reseña sintética sobre turnos",
        "pros": "Capacitación útil",
        "cons": "Horas extras frecuentes",
        "rating": "3.5",
        "rating_scale": "1-5",
        "published_at": "2025-02-20",
        "department": "Guatemala",
        "job_title": "Agente de servicio",
        "employment_status": "former",
        "recommends": "no",
        "company_hint": "Teleperformance Guatemala",
        "record_type_hint": "former_employee_review",
        "consent_basis": DEMO_CONSENT,
        "provenance": DEMO_PROVENANCE,
    },
    {
        "body": (
            "[SINTÉTICO] Reseña de demostración: el equipo fue colaborativo en Guatemala, "
            "el sueldo fue justo y los beneficios incluyeron seguro médico."
        ),
        "source_record_id": "demo-003",
        "url": "",
        "title": "Reseña sintética sobre beneficios",
        "pros": "Equipo colaborativo, beneficios",
        "cons": "Parqueo limitado",
        "rating": "4.5",
        "rating_scale": "1-5",
        "published_at": "15 ene 2025",
        "department": "Guatemala",
        "job_title": "Supervisora",
        "employment_status": "former",
        "recommends": "si",
        "company_hint": "Pollo Campero",
        "record_type_hint": "employee_review",
        "consent_basis": DEMO_CONSENT,
        "provenance": DEMO_PROVENANCE,
    },
]


def _settings_from(ctx: click.Context) -> Settings:
    return cast(Settings, ctx.obj["settings"])


def _json_output(ctx: click.Context) -> bool:
    return bool(ctx.obj.get("json", False))


def _migrations_dir(settings: Settings) -> Path:
    candidate = settings.root / "migrations"
    if candidate.is_dir():
        return candidate
    fallback = Path(__file__).resolve().parents[2] / "migrations"
    return fallback if fallback.is_dir() else candidate


def _open(settings: Settings, *, ensure_schema: bool = True) -> sqlite3.Connection:
    conn = connect(settings.db_path)
    if ensure_schema:
        apply_migrations(conn, _migrations_dir(settings))
    return conn


def _emit(ctx: click.Context, data: Any, columns: list[str] | None = None) -> None:
    if _json_output(ctx):
        click.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    if columns is not None and isinstance(data, list):
        if not data:
            click.echo("(sin resultados)")
            return
        click.echo("\t".join(columns))
        for row in data:
            if isinstance(row, dict):
                click.echo(
                    "\t".join(
                        "" if row.get(column) is None else str(row.get(column))
                        for column in columns
                    )
                )
        return
    click.echo(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def seed_companies(conn: sqlite3.Connection, seed_path: Path) -> dict[str, int]:
    """Upsert companies and aliases from ``companies.seed.toml`` idempotently."""

    with seed_path.open("rb") as handle:
        data = tomllib.load(handle)
    raw_companies = data.get("companies", [])
    if not isinstance(raw_companies, list):
        raise ValueError("companies.seed.toml: [[companies]] must be an array of tables")

    now = utc_now_iso()
    aliases_seen: set[str] = set()
    company_count = 0
    for entry in raw_companies:
        if not isinstance(entry, dict):
            raise ValueError("companies.seed.toml: each company entry must be a table")
        slug = entry.get("slug")
        display_name = entry.get("display_name")
        if not isinstance(slug, str) or not slug.strip():
            raise ValueError("companies.seed.toml: company slug is required")
        if not isinstance(display_name, str) or not display_name.strip():
            raise ValueError(f"companies.seed.toml: display_name required for {slug!r}")
        slug = slug.strip()
        display_name = display_name.strip()

        legal_name_value = entry.get("legal_name")
        legal_name = legal_name_value.strip() if isinstance(legal_name_value, str) else None
        industry_value = entry.get("industry")
        industry = (
            industry_value.strip() if isinstance(industry_value, str) and industry_value.strip()
            else "otros"
        )
        hq_value = entry.get("hq_department")
        hq_department = hq_value.strip() if isinstance(hq_value, str) else None
        website_value = entry.get("website")
        website = website_value.strip() if isinstance(website_value, str) else None
        status_value = entry.get("status", "pending_review")
        if not isinstance(status_value, str) or status_value not in VALID_COMPANY_STATUSES:
            raise ValueError(f"companies.seed.toml: invalid status for {slug!r}")
        status = status_value

        conn.execute(
            """
            INSERT INTO companies (
                slug, display_name, legal_name, industry, hq_department, website,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                display_name = excluded.display_name,
                legal_name = excluded.legal_name,
                industry = excluded.industry,
                hq_department = excluded.hq_department,
                website = COALESCE(excluded.website, companies.website),
                status = excluded.status,
                updated_at = excluded.updated_at
            """,
            (
                slug,
                display_name,
                legal_name,
                industry,
                hq_department,
                website,
                status,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT id FROM companies WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            raise ValueError(f"could not upsert company {slug!r}")
        company_id = int(row["id"])
        company_count += 1

        raw_aliases = entry.get("aliases", [])
        alias_values: list[str] = []
        if isinstance(raw_aliases, list):
            alias_values.extend(
                str(alias).strip()
                for alias in raw_aliases
                if isinstance(alias, str) and str(alias).strip()
            )
        for candidate in (display_name, legal_name):
            if candidate and candidate not in alias_values:
                alias_values.append(candidate)

        for alias in alias_values:
            normalized = normalize_company_name(alias)
            if not normalized:
                continue
            alias_type = "legal" if legal_name and alias == legal_name else "commercial"
            conn.execute(
                """
                INSERT INTO company_aliases (
                    company_id, alias, normalized_alias, alias_type
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(normalized_alias) DO UPDATE SET
                    company_id = excluded.company_id,
                    alias = excluded.alias,
                    alias_type = excluded.alias_type
                """,
                (company_id, alias, normalized, alias_type),
            )
            aliases_seen.add(normalized)

    conn.commit()
    return {"companies": company_count, "aliases": len(aliases_seen)}


@click.group()
@click.option(
    "--root",
    type=click.Path(path_type=Path),
    default=None,
    help="Repository root directory.",
)
@click.option(
    "--config",
    "config_file",
    type=click.Path(path_type=Path),
    default=None,
    help="Explicit config TOML file.",
)
@click.option("--json", "json_output", is_flag=True, default=False, help="Emit JSON logs.")
@click.pass_context
def main(
    ctx: click.Context,
    root: Path | None,
    config_file: Path | None,
    json_output: bool,
) -> None:
    """Workplace Intelligence GT pipeline CLI."""

    try:
        settings = load_settings(root=root, config_file=config_file)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    configure_logging(json_output=json_output)
    ctx.ensure_object(dict)
    ctx.obj["settings"] = settings
    ctx.obj["json"] = json_output


# --- db ---------------------------------------------------------------------


@main.group()
def db() -> None:
    """Database maintenance commands."""


@db.command("migrate")
@click.pass_context
def db_migrate(ctx: click.Context) -> None:
    """Apply pending SQL migrations."""

    settings = _settings_from(ctx)
    conn = connect(settings.db_path)
    try:
        applied = apply_migrations(conn, _migrations_dir(settings))
        version = current_version(conn)
    finally:
        conn.close()
    payload = {"applied": applied, "version": version}
    if _json_output(ctx):
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        click.echo(f"Migraciones aplicadas: {applied} (versión {version})")


@db.command("backup")
@click.pass_context
def db_backup(ctx: click.Context) -> None:
    """Create a timestamped SQLite backup."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        destination = backup_db(conn, settings.backups_dir)
    finally:
        conn.close()
    if _json_output(ctx):
        click.echo(json.dumps({"backup": str(destination)}, ensure_ascii=False, indent=2))
    else:
        click.echo(str(destination))


@db.command("status")
@click.pass_context
def db_status(ctx: click.Context) -> None:
    """Show database path, version, size, and record counts."""

    settings = _settings_from(ctx)
    exists = settings.db_path.is_file()
    size = settings.db_path.stat().st_size if exists else 0
    version = 0
    counts: dict[str, int] = {}
    if exists:
        conn = connect(settings.db_path)
        try:
            version = current_version(conn)
            has_records = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'records'"
            ).fetchone()
            if has_records is not None:
                rows = conn.execute(
                    "SELECT processing_status, COUNT(*) AS c FROM records "
                    "GROUP BY processing_status ORDER BY processing_status"
                ).fetchall()
                counts = {str(row["processing_status"]): int(row["c"]) for row in rows}
        finally:
            conn.close()
    payload = {
        "db_path": str(settings.db_path),
        "exists": exists,
        "version": version,
        "size_bytes": size,
        "records": counts,
    }
    if _json_output(ctx):
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        click.echo(f"db_path: {payload['db_path']}")
        click.echo(f"version: {version}")
        click.echo(f"size_bytes: {size}")
        click.echo(f"records: {counts}")


# --- sources ----------------------------------------------------------------


@main.group()
def sources() -> None:
    """Source compliance and policy commands."""


@sources.command("list")
@click.pass_context
def sources_list(ctx: click.Context) -> None:
    """List sources with their policy status."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        rows = conn.execute(
            """
            SELECT
                s.key AS key,
                s.name AS name,
                s.kind AS kind,
                s.adapter AS adapter,
                s.enabled AS enabled,
                p.status AS policy_status,
                p.robots_status AS robots_status,
                p.reviewed_by AS reviewed_by,
                p.reviewed_at AS reviewed_at,
                p.expires_at AS expires_at,
                p.blocked_until AS blocked_until
            FROM sources s
            LEFT JOIN source_policies p ON p.source_id = s.id
            ORDER BY s.key
            """
        ).fetchall()
    finally:
        conn.close()
    data = [dict(row) for row in rows]
    _emit(
        ctx,
        data,
        [
            "key",
            "kind",
            "enabled",
            "policy_status",
            "robots_status",
            "reviewed_by",
        ],
    )


@sources.command("approve")
@click.argument("key")
@click.option("--reviewer", required=True, help="Name of the reviewer approving the source.")
@click.option("--note", default=None, help="Optional review note.")
@click.pass_context
def sources_approve(ctx: click.Context, key: str, reviewer: str, note: str | None) -> None:
    """Approve a source policy and enable the source."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        try:
            set_policy_status(conn, key, "approved", reviewer=reviewer, note=note)
        except KeyError as exc:
            raise click.ClickException(str(exc)) from exc
        decision = decide(conn, key)
    finally:
        conn.close()
    click.echo(f"Fuente {key}: política approved (reviewer={reviewer}); allowed={decision.allowed}")


@sources.command("revoke")
@click.argument("key")
@click.option("--reviewer", required=True, help="Name of the reviewer revoking the source.")
@click.option("--note", default=None, help="Optional review note.")
@click.pass_context
def sources_revoke(ctx: click.Context, key: str, reviewer: str, note: str | None) -> None:
    """Revoke a source policy, returning it to pending and disabling the source."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        try:
            set_policy_status(
                conn,
                key,
                "pending",
                reviewer=reviewer,
                note=note or "revoked",
            )
        except KeyError as exc:
            raise click.ClickException(str(exc)) from exc
    finally:
        conn.close()
    click.echo(f"Fuente {key}: política pending (reviewer={reviewer}); deshabilitada")


@sources.command("health")
@click.pass_context
def sources_health(ctx: click.Context) -> None:
    """Show compliance decisions and latest policy metadata per source."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        rows = conn.execute(
            """
            SELECT s.key AS key, p.status AS policy_status, s.enabled AS enabled,
                   p.robots_status AS robots_status, p.blocked_until AS blocked_until,
                   p.expires_at AS expires_at
            FROM sources s
            LEFT JOIN source_policies p ON p.source_id = s.id
            ORDER BY s.key
            """
        ).fetchall()
        data: list[dict[str, Any]] = []
        for row in rows:
            decision = decide(conn, str(row["key"]))
            data.append(
                {
                    "key": str(row["key"]),
                    "policy_status": row["policy_status"],
                    "enabled": row["enabled"],
                    "robots_status": row["robots_status"],
                    "blocked_until": row["blocked_until"],
                    "expires_at": row["expires_at"],
                    "allowed": decision.allowed,
                    "reason": decision.reason,
                }
            )
    finally:
        conn.close()
    _emit(ctx, data, ["key", "policy_status", "enabled", "allowed", "reason"])


# --- companies --------------------------------------------------------------


@main.group()
def companies() -> None:
    """Company registry commands."""


@companies.command("seed")
@click.pass_context
def companies_seed(ctx: click.Context) -> None:
    """Seed companies and aliases from config/companies.seed.toml."""

    settings = _settings_from(ctx)
    seed_path = settings.config_dir / "companies.seed.toml"
    if not seed_path.is_file():
        raise click.ClickException(f"seed file not found: {seed_path}")
    conn = _open(settings)
    try:
        try:
            stats = seed_companies(conn, seed_path)
        except (ValueError, tomllib.TOMLDecodeError) as exc:
            raise click.ClickException(str(exc)) from exc
    finally:
        conn.close()
    if _json_output(ctx):
        click.echo(json.dumps(stats, ensure_ascii=False, indent=2))
    else:
        click.echo(
            f"Empresas sembradas: {stats['companies']} (aliases: {stats['aliases']})"
        )


@companies.command("list")
@click.pass_context
def companies_list(ctx: click.Context) -> None:
    """List companies in the registry."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        rows = conn.execute(
            """
            SELECT id, slug, display_name, legal_name, industry, hq_department, status
            FROM companies
            ORDER BY display_name COLLATE NOCASE, slug
            """
        ).fetchall()
    finally:
        conn.close()
    data = [dict(row) for row in rows]
    _emit(ctx, data, ["id", "slug", "display_name", "industry", "status"])


@companies.command("approve")
@click.argument("slug")
@click.pass_context
def companies_approve(ctx: click.Context, slug: str) -> None:
    """Approve a company profile by slug."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        cursor = conn.execute(
            """
            UPDATE companies
            SET status = 'approved', updated_at = ?
            WHERE slug = ?
            """,
            (utc_now_iso(), slug),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise click.ClickException(f"empresa no encontrada: {slug}")
    finally:
        conn.close()
    click.echo(f"Empresa aprobada: {slug}")


# --- import / run / records / review / export -------------------------------


@main.command("import")
@click.option(
    "--inbox",
    type=click.Path(path_type=Path),
    default=None,
    help="Inbox directory with curated CSV/JSON files (default: data/imports).",
)
@click.pass_context
def import_cmd(ctx: click.Context, inbox: Path | None) -> None:
    """Import curated records from the inbox (compliance gate enforced)."""

    settings = _settings_from(ctx)
    target = inbox if inbox is not None else settings.data_dir / "imports"
    conn = _open(settings)
    try:
        try:
            result = CuratedImportAdapter().import_records(conn, target, settings)
        except SourceNotAllowed as exc:
            click.echo(f"Fuente rechazada por política: {exc}", err=True)
            ctx.exit(2)
        payload = {
            "source": result.source_key,
            "seen": result.seen,
            "imported": result.imported,
            "rejected": result.rejected,
            "errors": result.errors,
        }
        if _json_output(ctx):
            click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            click.echo(
                f"Importadas: {result.imported} (vistas: {result.seen}, "
                f"rechazadas: {result.rejected})"
            )
    finally:
        conn.close()


@main.command("run")
@click.option(
    "--stages",
    "stages_csv",
    default=None,
    help="Comma-separated stages (default: all: " + ",".join(STAGES) + ").",
)
@click.pass_context
def run_cmd(ctx: click.Context, stages_csv: str | None) -> None:
    """Run the processing pipeline stages."""

    settings = _settings_from(ctx)
    stages: list[str] | None = None
    if stages_csv is not None:
        stages = [stage.strip() for stage in stages_csv.split(",") if stage.strip()]
    ensure_conn = _open(settings)
    ensure_conn.close()
    try:
        results = run_pipeline(settings, stages=stages)
    except SourceNotAllowed as exc:
        click.echo(f"Fuente rechazada por política: {exc}", err=True)
        ctx.exit(2)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    _emit(ctx, results)


@main.group()
def records() -> None:
    """Inspect imported and processed records."""


@records.command("list")
@click.option("--company", "company_slug", default=None, help="Filter by company slug.")
@click.option("--status", "status_filter", default=None, help="Filter by processing status.")
@click.option("--limit", type=int, default=50, show_default=True, help="Max rows.")
@click.pass_context
def records_list(
    ctx: click.Context,
    company_slug: str | None,
    status_filter: str | None,
    limit: int,
) -> None:
    """List records with optional company and status filters."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        query = """
            SELECT
                r.id AS id,
                s.key AS source_key,
                r.record_type AS record_type,
                COALESCE(c.slug, '') AS company,
                r.processing_status AS processing_status,
                r.published_at AS published_at,
                r.source_rating AS source_rating,
                r.normalized_rating AS normalized_rating,
                r.title AS title,
                r.body AS body
            FROM records r
            JOIN sources s ON s.id = r.source_id
            LEFT JOIN companies c ON c.id = r.company_id
            WHERE 1 = 1
        """
        params: list[Any] = []
        if company_slug:
            query += " AND c.slug = ?"
            params.append(company_slug)
        if status_filter:
            query += " AND r.processing_status = ?"
            params.append(status_filter)
        query += " ORDER BY r.id DESC LIMIT ?"
        params.append(max(limit, 0))
        rows = conn.execute(query, params).fetchall()
    finally:
        conn.close()
    data: list[dict[str, Any]] = []
    for row in rows:
        body_text = str(row["body"] or "")
        data.append(
            {
                "id": int(row["id"]),
                "source": str(row["source_key"]),
                "record_type": str(row["record_type"]),
                "company": str(row["company"]),
                "status": str(row["processing_status"]),
                "published_at": row["published_at"],
                "rating": row["normalized_rating"]
                if row["normalized_rating"] is not None
                else row["source_rating"],
                "title": row["title"],
                "body_preview": body_text[:120],
            }
        )
    _emit(
        ctx,
        data,
        ["id", "source", "record_type", "company", "status", "rating", "published_at"],
    )


@main.command("review")
@click.option("--list", "list_items", is_flag=True, default=False, help="List queue items.")
@click.option("--approve", "approve_id", type=int, default=None, help="Approve queue/record ID.")
@click.option("--reject", "reject_id", type=int, default=None, help="Reject queue/record ID.")
@click.option("--note", default=None, help="Decision note.")
@click.pass_context
def review_cmd(
    ctx: click.Context,
    list_items: bool,
    approve_id: int | None,
    reject_id: int | None,
    note: str | None,
) -> None:
    """Review the moderation queue."""

    if approve_id is not None and reject_id is not None:
        raise click.ClickException("use solo uno de --approve o --reject")

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        if approve_id is not None or reject_id is not None:
            decision = "approved" if approve_id is not None else "rejected"
            target_id = approve_id if approve_id is not None else reject_id
            assert target_id is not None
            queue_row = conn.execute(
                "SELECT id, record_id FROM moderation_queue WHERE id = ?",
                (target_id,),
            ).fetchone()
            if queue_row is None:
                queue_row = conn.execute(
                    "SELECT id, record_id FROM moderation_queue WHERE record_id = ? "
                    "ORDER BY id DESC LIMIT 1",
                    (target_id,),
                ).fetchone()
            if queue_row is None:
                raise click.ClickException(
                    f"no se encontró elemento de moderación para {target_id}"
                )
            queue_id = int(queue_row["id"])
            record_id = int(queue_row["record_id"])
            now = utc_now_iso()
            conn.execute(
                """
                UPDATE moderation_queue
                SET status = ?, decided_by = 'cli', decided_at = ?, decision_note = ?
                WHERE id = ?
                """,
                (decision, now, note, queue_id),
            )
            if decision == "approved":
                conn.execute(
                    """
                    UPDATE records
                    SET processing_status = 'approved',
                        publication_eligible = 1,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, record_id),
                )
                conn.execute(
                    """
                    INSERT INTO publication_records (
                        record_id, company_id, public_payload, policy_version,
                        approved_by, approved_at, version
                    )
                    SELECT r.id, r.company_id, '{}', ?, 'review', ?, 1
                    FROM records r
                    WHERE r.id = ? AND r.company_id IS NOT NULL
                    ON CONFLICT(record_id) DO UPDATE SET
                        approved_by = excluded.approved_by,
                        approved_at = excluded.approved_at,
                        withdrawn_at = NULL,
                        withdrawal_reason = NULL
                    """,
                    (settings.policy_version, now, record_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE records
                    SET processing_status = 'rejected',
                        publication_eligible = 0,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, record_id),
                )
                conn.execute(
                    """
                    UPDATE publication_records
                    SET withdrawn_at = COALESCE(withdrawn_at, ?),
                        withdrawal_reason = COALESCE(withdrawal_reason, ?)
                    WHERE record_id = ?
                    """,
                    (now, note or "rejected in moderation", record_id),
                )
            conn.commit()
            payload = {
                "queue_id": queue_id,
                "record_id": record_id,
                "status": decision,
                "note": note,
            }
            if _json_output(ctx):
                click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                click.echo(f"Registro {record_id}: {decision} (queue {queue_id})")
            return

        rows = conn.execute(
            """
            SELECT
                id, record_id, reason, severity, status, created_at,
                decided_by, decided_at, decision_note
            FROM moderation_queue
            ORDER BY id DESC
            """
        ).fetchall()
        data = [dict(row) for row in rows]
        _emit(
            ctx,
            data,
            ["id", "record_id", "reason", "severity", "status", "created_at"],
        )
    finally:
        conn.close()


@main.command("export")
@click.pass_context
def export_cmd(ctx: click.Context) -> None:
    """Export sanitized public JSON artifacts for the static site."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        promote_approved_records(conn)
        manifest = export_public(conn, settings)
    finally:
        conn.close()
    _emit(ctx, manifest)


# --- build / publish / health / seed-demo -----------------------------------


@main.command("build")
@click.pass_context
def build_cmd(ctx: click.Context) -> None:
    """Build the Astro site and validate dist output."""

    settings = _settings_from(ctx)
    result = run_site_build(settings)
    _emit(ctx, result)
    if result.get("status") != "ok":
        ctx.exit(1)


@main.command("publish")
@click.option("--dry-run/--no-dry-run", default=True, show_default=True)
@click.pass_context
def publish_cmd(ctx: click.Context, dry_run: bool) -> None:
    """Validate dist and record/perform deployment (real deploy gated by env)."""

    settings = _settings_from(ctx)
    ensure_conn = _open(settings)
    ensure_conn.close()
    result = publish(settings, dry_run=dry_run)
    _emit(ctx, result)
    if result.get("status") in {"failed", "disabled"}:
        ctx.exit(1)


@main.command("health")
@click.pass_context
def health_cmd(ctx: click.Context) -> None:
    """Show source policy health, last runs, record counts, and DB size."""

    settings = _settings_from(ctx)
    conn = _open(settings)
    try:
        source_rows = conn.execute(
            """
            SELECT s.key AS key, s.enabled AS enabled, p.status AS policy_status,
                   p.robots_status AS robots_status, p.blocked_until AS blocked_until,
                   p.expires_at AS expires_at
            FROM sources s
            LEFT JOIN source_policies p ON p.source_id = s.id
            ORDER BY s.key
            """
        ).fetchall()
        sources_health_data: list[dict[str, Any]] = []
        for row in source_rows:
            key = str(row["key"])
            decision = decide(conn, key)
            sources_health_data.append(
                {
                    "key": key,
                    "policy_status": row["policy_status"],
                    "enabled": row["enabled"],
                    "robots_status": row["robots_status"],
                    "blocked_until": row["blocked_until"],
                    "expires_at": row["expires_at"],
                    "allowed": decision.allowed,
                    "reason": decision.reason,
                }
            )

        run_rows = conn.execute(
            """
            SELECT stage, status, started_at, finished_at, stats, error
            FROM processing_runs
            WHERE id IN (SELECT MAX(id) FROM processing_runs GROUP BY stage)
            ORDER BY stage
            """
        ).fetchall()
        last_runs = [dict(row) for row in run_rows]

        record_rows = conn.execute(
            "SELECT processing_status, COUNT(*) AS c FROM records "
            "GROUP BY processing_status ORDER BY processing_status"
        ).fetchall()
        record_counts = {
            str(row["processing_status"]): int(row["c"]) for row in record_rows
        }

        moderation_row = conn.execute(
            "SELECT COUNT(*) AS c FROM moderation_queue WHERE status = 'open'"
        ).fetchone()
        moderation_open = int(moderation_row["c"]) if moderation_row is not None else 0
    finally:
        conn.close()

    db_size = settings.db_path.stat().st_size if settings.db_path.is_file() else 0
    payload = {
        "db_path": str(settings.db_path),
        "db_size_bytes": db_size,
        "sources": sources_health_data,
        "last_runs": last_runs,
        "records_by_status": record_counts,
        "moderation_open": moderation_open,
    }
    if _json_output(ctx):
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return
    click.echo(f"db: {payload['db_path']} ({db_size} bytes)")
    click.echo("sources:")
    for source in sources_health_data:
        click.echo(
            f"  {source['key']}: policy={source['policy_status']} "
            f"enabled={source['enabled']} allowed={source['allowed']}"
        )
    click.echo("last_runs:")
    if not last_runs:
        click.echo("  (ninguna ejecución)")
    for run in last_runs:
        click.echo(
            f"  {run['stage']}: {run['status']} started={run['started_at']} "
            f"finished={run['finished_at']}"
        )
    click.echo(f"records: {record_counts}")
    click.echo(f"moderation_open: {moderation_open}")


@main.command("seed-demo")
@click.pass_context
def seed_demo(ctx: click.Context) -> None:
    """Write synthetic demo CSV rows to data/imports/demo.csv."""

    settings = _settings_from(ctx)
    target = settings.data_dir / "imports" / "demo.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=DEMO_CSV_HEADER)
        writer.writeheader()
        for row in DEMO_ROWS:
            writer.writerow({column: row.get(column, "") for column in DEMO_CSV_HEADER})
    if _json_output(ctx):
        click.echo(json.dumps({"demo_csv": str(target)}, ensure_ascii=False, indent=2))
    else:
        click.echo(f"CSV sintético de demostración escrito en: {target}")
