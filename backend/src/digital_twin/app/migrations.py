"""Repeatable ordered SQL migration runner tracking applied versions in PostgreSQL."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Union

from digital_twin.app.db import PostgresDatabase


def default_migrations_dir() -> Path:
    """Resolve the repository's top-level `migrations/` directory."""
    return Path(__file__).resolve().parents[4] / "migrations"


def apply_migrations(
    target: Union[PostgresDatabase, str],
    migrations_dir: Optional[Path] = None,
) -> List[str]:
    """Apply all pending `.sql` migrations in ascending filename order.

    Idempotent: already-applied migration filenames are skipped safely.
    Returns list of newly applied migration filenames.
    """
    db = target if isinstance(target, PostgresDatabase) else PostgresDatabase(target)
    mdir = migrations_dir or default_migrations_dir()
    if not mdir.exists():
        raise FileNotFoundError(f"Migrations directory not found: {mdir}")

    sql_files = sorted(p for p in mdir.iterdir() if p.is_file() and p.suffix.lower() == ".sql")
    applied_now: List[str] = []

    with db.transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        rows = conn.execute("SELECT filename FROM schema_migrations").fetchall()
        already_applied = {r[0] for r in rows}

        for path in sql_files:
            if path.name in already_applied:
                continue
            sql_text = path.read_text(encoding="utf-8")
            with conn.transaction():
                conn.execute(sql_text)
                conn.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            applied_now.append(path.name)

    return applied_now


def list_applied_migrations(target: Union[PostgresDatabase, str]) -> List[str]:
    """Return sorted list of migration filenames applied to the target database."""
    db = target if isinstance(target, PostgresDatabase) else PostgresDatabase(target)
    with db.transaction() as conn:
        exists = conn.execute(
            "SELECT to_regclass('public.schema_migrations')"
        ).fetchone()[0]
        if exists is None:
            return []
        rows = conn.execute(
            "SELECT filename FROM schema_migrations ORDER BY filename ASC"
        ).fetchall()
        return [r[0] for r in rows]
