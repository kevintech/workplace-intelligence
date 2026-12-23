"""Shared pytest fixtures. Temporary data stays inside the repository tree."""

from __future__ import annotations

import shutil
import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from wpi.config import Settings, load_settings
from wpi.db import connect

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "migrations"
TEST_TMP_ROOT = REPO_ROOT / "tests" / ".tmp"


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def migrations_dir() -> Path:
    return MIGRATIONS_DIR


@pytest.fixture()
def tmp_root() -> Iterator[Path]:
    path = TEST_TMP_ROOT / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)
        try:
            TEST_TMP_ROOT.rmdir()
        except OSError:
            pass


@pytest.fixture()
def db_path(tmp_root: Path) -> Path:
    return tmp_root / "data" / "test.sqlite3"


@pytest.fixture()
def settings(tmp_root: Path) -> Settings:
    return load_settings(root=tmp_root)


@pytest.fixture()
def conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        yield connection
    finally:
        connection.close()
