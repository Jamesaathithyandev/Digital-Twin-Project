"""PostgreSQL database connection and ambient transaction coordinator.

Supports nested transaction blocks via PostgreSQL SAVEPOINTs so cross-feature
operations (e.g., telemetry write + twin projection, source binding + credential,
baseline retirement + activation, worker job claiming) execute atomically.
Maintains a bounded reusable connection pool so short-lived WSGI worker threads
never exhaust PostgreSQL connection slots.
"""

from __future__ import annotations

import contextvars
import threading
from contextlib import contextmanager
from typing import Iterator, List, Optional, Set

import psycopg
from psycopg import pq
from psycopg.rows import tuple_row


class PostgresDatabase:
    """Thread/context-safe PostgreSQL connection pool & atomic transaction manager."""

    def __init__(self, dsn: str, *, max_pool_size: int = 12) -> None:
        self._dsn = dsn
        self._max_pool_size = max(1, int(max_pool_size))
        self._active_conn: contextvars.ContextVar[Optional[psycopg.Connection]] = (
            contextvars.ContextVar("digital_twin_pg_active_conn", default=None)
        )
        self._pool: List[psycopg.Connection] = []
        self._in_use: Set[psycopg.Connection] = set()
        self._closed = False
        self._lock = threading.Lock()

    @property
    def dsn(self) -> str:
        return self._dsn

    def _acquire_connection(self) -> psycopg.Connection:
        with self._lock:
            while self._pool:
                conn = self._pool.pop()
                if (
                    not conn.closed
                    and not getattr(conn, "broken", False)
                    and conn.info.transaction_status == pq.TransactionStatus.IDLE
                ):
                    self._in_use.add(conn)
                    return conn
                try:
                    conn.close()
                except Exception:
                    pass
        new_conn = psycopg.connect(self._dsn, autocommit=False, row_factory=tuple_row)
        with self._lock:
            self._in_use.add(new_conn)
        return new_conn

    def _release_connection(self, conn: psycopg.Connection) -> None:
        should_close = False
        with self._lock:
            self._in_use.discard(conn)
            reusable = (
                not self._closed
                and not conn.closed
                and not getattr(conn, "broken", False)
                and conn.info.transaction_status == pq.TransactionStatus.IDLE
                and len(self._pool) < self._max_pool_size
            )
            if reusable:
                self._pool.append(conn)
            else:
                should_close = True
        if should_close:
            try:
                if not conn.closed:
                    conn.close()
            except Exception:
                pass

    def close(self) -> None:
        """Close all open PostgreSQL connections owned by this database instance."""
        with self._lock:
            self._closed = True
            conns = list(self._pool) + list(self._in_use)
            self._pool.clear()
            self._in_use.clear()
        for c in conns:
            try:
                if not c.closed:
                    c.close()
            except Exception:
                pass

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

        conn = self._acquire_connection()
        token = self._active_conn.set(conn)
        try:
            with conn.transaction():
                yield conn
        finally:
            self._active_conn.reset(token)
            self._release_connection(conn)

    def connection_for_read(self):
        """Return ambient transaction context for consistent read queries."""
        return self.transaction()
