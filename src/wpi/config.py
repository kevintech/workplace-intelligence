"""Application settings loaded from TOML and environment variables."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_USER_AGENT = (
    "workplace-intelligence-gt/0.1 "
    "(+https://github.com/kevintech/workplace-intelligence; polite crawler)"
)


@dataclass(frozen=True)
class Thresholds:
    min_n_rating: int = 5
    min_n_topic: int = 3
    min_n_ranking: int = 10
    max_excerpt_words: int = 25


@dataclass(frozen=True)
class LlmConfig:
    provider: str = "null"  # "null" | "opencode"
    model: str = "opencode/deepseek-v4.1-flash-free"
    timeout_s: int = 120


@dataclass(frozen=True)
class Settings:
    root: Path
    db_path: Path
    data_dir: Path
    backups_dir: Path
    exports_dir: Path
    config_dir: Path
    thresholds: Thresholds
    llm: LlmConfig
    user_agent: str = DEFAULT_USER_AGENT
    timezone: str = "America/Guatemala"
    algorithm_version: str = "topics-v1"
    policy_version: str = "policy-v1"
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return data


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"config key {key!r} must be a table")
    return {str(k): v for k, v in value.items()}


def _string_option(data: dict[str, Any], key: str, default: str) -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"config key {key!r} must be a string")
    return value


def _optional_string_option(data: dict[str, Any], key: str) -> str | None:
    if key not in data:
        return None
    value = data[key]
    if not isinstance(value, str):
        raise ValueError(f"config key {key!r} must be a string")
    return value


def _int_option(data: dict[str, Any], key: str, default: int) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"config key {key!r} must be an integer")
    return value


def _resolve_path(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def load_settings(root: Path | None = None, config_file: Path | None = None) -> Settings:
    """Load settings for ``root`` from ``config/config.toml`` if present."""

    if root is not None:
        root_path = Path(root)
    elif os.environ.get("WPI_ROOT"):
        root_path = Path(os.environ["WPI_ROOT"])
    else:
        root_path = Path.cwd()
    root_path = root_path.expanduser().resolve()

    if config_file is None:
        candidate = root_path / "config" / "config.toml"
        data = _read_toml(candidate) if candidate.is_file() else {}
    else:
        candidate = Path(config_file).expanduser()
        if not candidate.is_file():
            raise FileNotFoundError(f"config file not found: {candidate}")
        data = _read_toml(candidate)

    data_dir_value = _optional_string_option(data, "data_dir")
    data_dir = _resolve_path(root_path, data_dir_value) if data_dir_value else root_path / "data"

    configured_db_path = _optional_string_option(data, "db_path")
    env_db_path = os.environ.get("WPI_DB_PATH") or None
    db_path_value = env_db_path or configured_db_path or "data/wpi.sqlite3"
    db_path = _resolve_path(root_path, db_path_value)

    backups_value = _optional_string_option(data, "backups_dir")
    backups_dir = (
        _resolve_path(root_path, backups_value) if backups_value else root_path / "backups"
    )

    exports_value = _optional_string_option(data, "exports_dir")
    exports_dir = (
        _resolve_path(root_path, exports_value)
        if exports_value
        else root_path / "site" / "src" / "content" / "generated"
    )

    thresholds_data = _table(data, "thresholds")
    thresholds = Thresholds(
        min_n_rating=_int_option(thresholds_data, "min_n_rating", 5),
        min_n_topic=_int_option(thresholds_data, "min_n_topic", 3),
        min_n_ranking=_int_option(thresholds_data, "min_n_ranking", 10),
        max_excerpt_words=_int_option(thresholds_data, "max_excerpt_words", 25),
    )

    llm_data = _table(data, "llm")
    llm = LlmConfig(
        provider=_string_option(llm_data, "provider", "null"),
        model=_string_option(llm_data, "model", "opencode/deepseek-v4.1-flash-free"),
        timeout_s=_int_option(llm_data, "timeout_s", 120),
    )

    reddit_client_id = os.environ.get("WPI_REDDIT_CLIENT_ID") or None
    reddit_client_secret = os.environ.get("WPI_REDDIT_CLIENT_SECRET") or None

    return Settings(
        root=root_path,
        db_path=db_path,
        data_dir=data_dir.resolve(),
        backups_dir=backups_dir.resolve(),
        exports_dir=exports_dir.resolve(),
        config_dir=root_path / "config",
        thresholds=thresholds,
        llm=llm,
        user_agent=_string_option(data, "user_agent", DEFAULT_USER_AGENT),
        timezone=_string_option(data, "timezone", "America/Guatemala"),
        algorithm_version=_string_option(data, "algorithm_version", "topics-v1"),
        policy_version=_string_option(data, "policy_version", "policy-v1"),
        reddit_client_id=reddit_client_id,
        reddit_client_secret=reddit_client_secret,
    )
