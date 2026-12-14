"""Application configuration loading without storing credentials in source control.

Reads database URLs from process environment variables or a gitignored local `.env` file.
Masks sensitive credentials from all string representations and log outputs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlparse, urlunparse


def mask_dsn(dsn: str) -> str:
    """Return DSN with any password masked for safe logging."""
    try:
        parsed = urlparse(dsn)
        if parsed.password is None:
            return dsn
        netloc = f"{parsed.username or ''}:***@{parsed.hostname or ''}"
        if parsed.port:
            netloc += f":{parsed.port}"
        return urlunparse(parsed._replace(netloc=netloc))
    except Exception:
        return "<masked-dsn>"


def read_env_file(env_path: Optional[Path] = None) -> Dict[str, str]:
    """Parse key=value pairs from a local `.env` file if present."""
    path = env_path
    if path is None:
        # Resolve repo root `.env` relative to this file: backend/src/digital_twin/app/config.py -> root
        path = Path(__file__).resolve().parents[4] / ".env"

    values: Dict[str, str] = {}
    if not path.exists() or not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'")
        if clean_key:
            values[clean_key] = clean_val
    return values


@dataclass(frozen=True)
class DatabaseConfig:
    """Resolved PostgreSQL connection configuration."""

    database_url: str
    is_test: bool = False

    def __repr__(self) -> str:
        return f"DatabaseConfig(database_url='{mask_dsn(self.database_url)}', is_test={self.is_test})"


def load_database_config(
    use_test_db: bool = False,
    env_path: Optional[Path] = None,
) -> DatabaseConfig:
    """Load database DSN from environment or local gitignored `.env` file."""
    file_env = read_env_file(env_path)
    var_name = "DIGITAL_TWIN_TEST_DATABASE_URL" if use_test_db else "DIGITAL_TWIN_DATABASE_URL"
    dsn = os.environ.get(var_name) or file_env.get(var_name)
    if not dsn and not use_test_db:
        dsn = os.environ.get("DATABASE_URL") or file_env.get("DATABASE_URL")
    if not dsn:
        raise RuntimeError(
            f"Missing {var_name}. Configure environment variable or local gitignored .env file."
        )
    return DatabaseConfig(database_url=dsn, is_test=use_test_db)
