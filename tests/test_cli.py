"""Tests for the click CLI commands (all offline, no real pnpm/wrangler)."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path

from click.testing import CliRunner

from wpi.cli import main
from wpi.db import connect

REPO_ROOT = Path(__file__).resolve().parents[1]

CSV_HEADER = [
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


def _prepare_config(tmp_root: Path) -> None:
    config_dir = tmp_root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        REPO_ROOT / "config" / "companies.seed.toml",
        config_dir / "companies.seed.toml",
    )
    shutil.copy(
        REPO_ROOT / "config" / "topics.es-gt.yaml",
        config_dir / "topics.es-gt.yaml",
    )


def _invoke(root: Path, *args: str):
    runner = CliRunner()
    return runner.invoke(main, ["--root", str(root), *args])


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_HEADER)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in CSV_HEADER})


def _base_row(**overrides: str) -> dict[str, str]:
    row = {
        "body": (
            "[SINTÉTICO] En Guatemala trabajé en Banco Industrial con buen ambiente "
            "laboral, salario puntual y prestaciones de ley."
        ),
        "source_record_id": "cli-001",
        "url": "https://example.test/cli/1",
        "title": "Reseña CLI",
        "pros": "Buen ambiente",
        "cons": "Ninguno",
        "rating": "4",
        "rating_scale": "1-5",
        "published_at": "2025-01-10",
        "department": "Guatemala",
        "job_title": "Analista",
        "employment_status": "current",
        "recommends": "si",
        "company_hint": "Banco Industrial",
        "record_type_hint": "employee_review",
        "consent_basis": "consentimiento escrito",
        "provenance": "cli fixture",
    }
    row.update(overrides)
    return row


def test_cli_db_migrate_status_and_backup(tmp_root: Path) -> None:
    result = _invoke(tmp_root, "db", "migrate")
    assert result.exit_code == 0, result.output
    assert "Migraciones aplicadas: [1]" in result.output
    db_path = tmp_root / "data" / "wpi.sqlite3"
    assert db_path.is_file()

    conn = connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 3
    finally:
        conn.close()

    status = _invoke(tmp_root, "db", "status")
    assert status.exit_code == 0, status.output
    assert "version: 1" in status.output
    assert str(db_path) in status.output

    backup = _invoke(tmp_root, "db", "backup")
    assert backup.exit_code == 0, backup.output
    backups = list((tmp_root / "backups").glob("wpi-*.sqlite3"))
    assert len(backups) == 1
    assert str(backups[0]) in backup.output

    again = _invoke(tmp_root, "db", "migrate")
    assert again.exit_code == 0
    assert "Migraciones aplicadas: []" in again.output


def test_cli_sources_list_approve_revoke_and_health(tmp_root: Path) -> None:
    listed = _invoke(tmp_root, "sources", "list")
    assert listed.exit_code == 0, listed.output
    for key in ("curated", "reddit_guatemala", "computrabajo_gt"):
        assert key in listed.output
    assert "approved" in listed.output
    assert "pending" in listed.output
    assert "prohibited" in listed.output

    approved = _invoke(
        tmp_root,
        "sources",
        "approve",
        "reddit_guatemala",
        "--reviewer",
        "Revisora",
        "--note",
        "Permiso de prueba",
    )
    assert approved.exit_code == 0, approved.output
    assert "approved" in approved.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        row = conn.execute(
            """
            SELECT s.enabled AS enabled, p.status AS status, p.reviewed_by AS reviewed_by
            FROM sources s JOIN source_policies p ON p.source_id = s.id
            WHERE s.key = 'reddit_guatemala'
            """
        ).fetchone()
        assert row is not None
        assert int(row["enabled"]) == 1
        assert row["status"] == "approved"
        assert row["reviewed_by"] == "Revisora"
    finally:
        conn.close()

    revoked = _invoke(
        tmp_root,
        "sources",
        "revoke",
        "reddit_guatemala",
        "--reviewer",
        "Revisora",
    )
    assert revoked.exit_code == 0, revoked.output
    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        row = conn.execute(
            """
            SELECT s.enabled AS enabled, p.status AS status
            FROM sources s JOIN source_policies p ON p.source_id = s.id
            WHERE s.key = 'reddit_guatemala'
            """
        ).fetchone()
        assert row is not None
        assert int(row["enabled"]) == 0
        assert row["status"] == "pending"
    finally:
        conn.close()

    health = _invoke(tmp_root, "sources", "health")
    assert health.exit_code == 0, health.output
    assert "curated" in health.output
    assert "computrabajo_gt" in health.output

    missing = _invoke(
        tmp_root,
        "sources",
        "approve",
        "no_existe",
        "--reviewer",
        "Revisora",
    )
    assert missing.exit_code == 1


def test_cli_companies_seed_list_and_approve(tmp_root: Path) -> None:
    _prepare_config(tmp_root)
    first = _invoke(tmp_root, "companies", "seed")
    assert first.exit_code == 0, first.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        companies_count = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        aliases_count = conn.execute("SELECT COUNT(*) FROM company_aliases").fetchone()[0]
    finally:
        conn.close()
    assert companies_count >= 30
    assert aliases_count > 0

    second = _invoke(tmp_root, "companies", "seed")
    assert second.exit_code == 0, second.output
    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == companies_count
        assert conn.execute("SELECT COUNT(*) FROM company_aliases").fetchone()[0] == aliases_count
    finally:
        conn.close()

    listed = _invoke(tmp_root, "companies", "list")
    assert listed.exit_code == 0, listed.output
    assert "banco-industrial" in listed.output
    assert "Banco Industrial" in listed.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        conn.execute(
            "UPDATE companies SET status = 'pending_review' WHERE slug = 'banco-industrial'"
        )
        conn.commit()
    finally:
        conn.close()

    approve = _invoke(tmp_root, "companies", "approve", "banco-industrial")
    assert approve.exit_code == 0, approve.output
    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        status = conn.execute(
            "SELECT status FROM companies WHERE slug = 'banco-industrial'"
        ).fetchone()[0]
        assert status == "approved"
    finally:
        conn.close()

    missing = _invoke(tmp_root, "companies", "approve", "no-existe")
    assert missing.exit_code == 1


def test_cli_import_refused_with_exit_code_2_when_policy_revoked(tmp_root: Path) -> None:
    _prepare_config(tmp_root)
    inbox = tmp_root / "inbox"
    inbox.mkdir()
    shutil.copy(REPO_ROOT / "tests" / "fixtures" / "curated_sample.csv", inbox / "sample.csv")

    imported = _invoke(tmp_root, "import", "--inbox", str(inbox))
    assert imported.exit_code == 0, imported.output
    assert "Importadas: 3" in imported.output

    revoked = _invoke(
        tmp_root,
        "sources",
        "revoke",
        "curated",
        "--reviewer",
        "Revisora",
    )
    assert revoked.exit_code == 0, revoked.output

    refused = _invoke(tmp_root, "import", "--inbox", str(inbox))
    assert refused.exit_code == 2, refused.output

    refused_run = _invoke(tmp_root, "run", "--stages", "import")
    assert refused_run.exit_code == 2, refused_run.output


def test_cli_run_records_review_export_and_health(tmp_root: Path) -> None:
    _prepare_config(tmp_root)
    inbox = tmp_root / "data" / "imports"
    _write_csv(
        inbox / "cli.csv",
        [
            _base_row(
                body=(
                    "[SINTÉTICO] En Guatemala trabajé en Banco Industrial con excelente "
                    "ambiente laboral; el salario y las prestaciones de ley fueron buenos."""
                ),
                source_record_id="cli-valid-1",
            ),
            _base_row(
                body=(
                    "[SINTÉTICO] En Banco Industrial Guatemala reporté acoso laboral y "
                    "maltrato por parte de mi jefe; MARCA_SENSIBLE_UNO."
                ),
                source_record_id="cli-sensitive-1",
            ),
            _base_row(
                body=(
                    "[SINTÉTICO] En Banco Industrial Guatemala también hubo discriminación "
                    "y favoritismo; MARCA_SENSIBLE_DOS."
                ),
                source_record_id="cli-sensitive-2",
            ),
        ],
    )

    seeded = _invoke(tmp_root, "companies", "seed")
    assert seeded.exit_code == 0, seeded.output

    run = _invoke(
        tmp_root,
        "run",
        "--stages",
        "import,normalize,resolve,classify,dedupe,validate,metrics,export",
    )
    assert run.exit_code == 0, run.output
    exports_dir = tmp_root / "site" / "src" / "content" / "generated"
    company_path = exports_dir / "companies" / "banco-industrial.json"
    assert company_path.is_file()
    exported_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in exports_dir.rglob("*")
        if path.is_file()
    )
    assert "ana.lopez@example.com" not in exported_text
    assert "MARCA_SENSIBLE_UNO" not in exported_text
    assert "MARCA_SENSIBLE_DOS" not in exported_text

    records = _invoke(
        tmp_root,
        "records",
        "list",
        "--company",
        "banco-industrial",
        "--status",
        "published",
    )
    assert records.exit_code == 0, records.output
    assert "employee_review" in records.output
    assert "published" in records.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        record_rows = conn.execute(
            """
            SELECT id, source_record_id, processing_status
            FROM records ORDER BY id
            """
        ).fetchall()
        by_source = {str(row["source_record_id"]): row for row in record_rows}
        assert by_source["cli-valid-1"]["processing_status"] == "published"
        assert by_source["cli-sensitive-1"]["processing_status"] == "quarantined"
        assert by_source["cli-sensitive-2"]["processing_status"] == "quarantined"
        record_id_one = int(by_source["cli-sensitive-1"]["id"])
        record_id_two = int(by_source["cli-sensitive-2"]["id"])
        queue_by_record = {
            int(row["record_id"]): int(row["id"])
            for row in conn.execute(
                "SELECT id, record_id FROM moderation_queue"
            ).fetchall()
        }
        approve_uid = queue_by_record[record_id_one]
        reject_uid = queue_by_record[record_id_two]
    finally:
        conn.close()

    queue_list = _invoke(tmp_root, "review", "--list")
    assert queue_list.exit_code == 0, queue_list.output
    assert "open" in queue_list.output

    approved = _invoke(tmp_root, "review", "--approve", str(approve_uid), "--note", "ok")
    assert approved.exit_code == 0, approved.output
    rejected = _invoke(tmp_root, "review", "--reject", str(reject_uid), "--note", "no")
    assert rejected.exit_code == 0, rejected.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        statuses = {
            int(row["id"]): str(row["processing_status"])
            for row in conn.execute("SELECT id, processing_status FROM records").fetchall()
        }
        assert statuses[record_id_one] == "approved"
        assert statuses[record_id_two] == "rejected"
        decisions = {
            str(row["status"]) for row in conn.execute("SELECT status FROM moderation_queue")
        }
        assert {"approved", "rejected"} <= decisions
    finally:
        conn.close()

    export = _invoke(tmp_root, "export")
    assert export.exit_code == 0, export.output
    payload = json.loads(company_path.read_text(encoding="utf-8"))
    assert payload["published_count"] == 2

    health = _invoke(tmp_root, "health")
    assert health.exit_code == 0, health.output
    assert "sources:" in health.output
    assert "last_runs:" in health.output
    assert "records:" in health.output
    assert "moderation_open:" in health.output


def test_cli_seed_demo_writes_synthetic_csv(tmp_root: Path) -> None:
    no_companies = _invoke(tmp_root, "seed-demo")
    assert no_companies.exit_code == 1
    assert "companies seed" in no_companies.output

    _prepare_config(tmp_root)
    seeded = _invoke(tmp_root, "companies", "seed")
    assert seeded.exit_code == 0, seeded.output

    result = _invoke(tmp_root, "seed-demo")
    assert result.exit_code == 0, result.output
    demo_path = tmp_root / "data" / "imports" / "demo.csv"
    assert demo_path.is_file()
    with demo_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 12 * 8 + 6
    for row in rows:
        assert row["body"].startswith("[SINTÉTICO]")
        assert row["consent_basis"]
        assert row["provenance"]
        assert row["record_type_hint"] == "employee_review"
        assert row["rating_scale"] == "1-5"

    custom = _invoke(
        tmp_root,
        "seed-demo",
        "--companies",
        "2",
        "--per-company",
        "3",
    )
    assert custom.exit_code == 0, custom.output
    with demo_path.open("r", encoding="utf-8", newline="") as handle:
        custom_rows = list(csv.DictReader(handle))
    assert len(custom_rows) == 2 * 3 + 6

    reseeded = _invoke(tmp_root, "seed-demo")
    assert reseeded.exit_code == 0, reseeded.output
    with demo_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))

    imported = _invoke(tmp_root, "import")
    assert imported.exit_code == 0, imported.output
    assert f"Importadas: {len(rows)}" in imported.output


def test_cli_build_and_publish_gate_with_fake_dist(
    tmp_root: Path,
    monkeypatch,
) -> None:
    site_dir = tmp_root / "site"
    dist_dir = site_dir / "dist"
    (dist_dir / "pagefind").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
    (dist_dir / "sitemap.xml").write_text("<urlset></urlset>", encoding="utf-8")
    (dist_dir / "pagefind" / "pagefind.js").write_text("", encoding="utf-8")
    manifest_dir = tmp_root / "site" / "src" / "content" / "generated"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.json").write_text(
        json.dumps({"build_id": "abc123"}),
        encoding="utf-8",
    )

    build_calls: list[list[str]] = []

    def fake_build_run(args, **kwargs):
        build_calls.append(list(args))
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr("wpi.build.subprocess.run", fake_build_run)
    built = _invoke(tmp_root, "build")
    assert built.exit_code == 0, built.output
    assert "ok" in built.output
    assert build_calls[0] == ["pnpm", "--dir", "site", "install"]
    assert build_calls[1] == ["pnpm", "--dir", "site", "build"]

    def fail_if_called(*args, **kwargs):
        raise AssertionError("subprocess must not be called during dry run")

    monkeypatch.setattr("wpi.deploy.subprocess.run", fail_if_called)
    dry = _invoke(tmp_root, "publish", "--dry-run")
    assert dry.exit_code == 0, dry.output
    assert "dry_run" in dry.output

    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        row = conn.execute(
            "SELECT build_id, status FROM deployments ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["build_id"] == "abc123"
        assert row["status"] == "dry_run"
    finally:
        conn.close()

    monkeypatch.delenv("WPI_DEPLOY_ENABLED", raising=False)
    disabled = _invoke(tmp_root, "publish", "--no-dry-run")
    assert disabled.exit_code == 1, disabled.output
    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        row = conn.execute(
            "SELECT status FROM deployments ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["status"] == "disabled"
    finally:
        conn.close()

    deploy_calls: list[list[str]] = []

    def fake_deploy_run(args, **kwargs):
        deploy_calls.append(list(args))
        return subprocess.CompletedProcess(
            args,
            0,
            "Deployed https://abc123.workplace-intelligence.pages.dev",
            "",
        )

    monkeypatch.setenv("WPI_DEPLOY_ENABLED", "1")
    monkeypatch.setattr("wpi.deploy.subprocess.run", fake_deploy_run)
    deployed = _invoke(tmp_root, "publish", "--no-dry-run")
    assert deployed.exit_code == 0, deployed.output
    assert "deployed" in deployed.output
    assert deploy_calls and deploy_calls[0][0:3] == ["npx", "wrangler", "pages"]
    assert "--project-name" in deploy_calls[0]
    assert "workplace-intelligence" in deploy_calls[0]
    conn = connect(tmp_root / "data" / "wpi.sqlite3")
    try:
        row = conn.execute(
            "SELECT status, deployment_url FROM deployments ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["status"] == "deployed"
        assert "pages.dev" in str(row["deployment_url"])
    finally:
        conn.close()
