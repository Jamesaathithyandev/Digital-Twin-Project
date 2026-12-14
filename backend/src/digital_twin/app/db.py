"""PostgreSQL database connection and ambient transaction coordinator.

Supports nested transaction blocks via PostgreSQL SAVEPOINTs so cross-feature
operations (e.g., telemetry write + twin projection, source binding + credential,
baseline retirement + activation, worker job claiming) execute atomically.
Reuses one connection per worker thread for fast local/server throughput while
keeping independent PostgreSQL connections per concurrent thread.
"""

from __future__ import annotations

import contextvars
import threading
from contextlib import contextmanager
from typing import Iterator, List, Optional

import psycopg
from psycopg.rows import tuple_row


class PostgresDatabase:
    """Thread/context-safe PostgreSQL connection & atomic transaction manager."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._active_conn: contextvars.ContextVar[Optional[psycopg.Connection]] = (
            contextvars.ContextVar("digital_twin_pg_active_conn", default=None)
        )
        self._local = threading.local()
        self._all_conns: List[psycopg.Connection] = []
        self._lock = threading.Lock()

    @property
    def dsn(self) -> str:
        return self._dsn

    def _get_thread_connection(self) -> psycopg.Connection:
        conn: Optional[psycopg.Connection] = getattr(self._local, "conn", None)
        if conn is not None and not conn.closed:
            return conn
        new_conn = psycopg.connect(self._dsn, autocommit=False, row_factory=tuple_row)
        self._local.conn = new_conn
        with self._lock:
            self._all_conns.append(new_conn)
        return new_conn

    def close(self) -> None:
        """Close all open PostgreSQL connections owned by this database instance."""
        with self._lock:
            conns = list(self._all_conns)
            self._all_conns.clear()
        for c in conns:
            try:
                if not c.closed:
                    c.close()
            except Exception:
                pass
        if hasattr(self._local, "conn"):
            self._local.conn = None

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection]:
        """Yield an active PostgreSQL Connection inside an atomic transaction.

        If called inside an existing transaction on the same execution context,
        uses a SAVEPOINT and joins the outer atomic commit/rollback boundary.
        """
        existing = self._active_conn.get()
        if existing is not None:
            with existing.transaction():
                yield existing
            return

        conn = self._get_thread_connection()
        token = self._active_conn.set(conn)
        try:
            with conn.transaction():
                yield conn
        finally:
            self._active_conn.reset(token)

    def connection_for_read(self):
        """Return ambient transaction context for consistent read queries."""
        return self.transaction()
