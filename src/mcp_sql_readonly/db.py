"""Thin read-only database adapters (SQLite built in, Postgres optional)."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
    elapsed_ms: int


class Database(Protocol):
    dialect: str
    def list_tables(self) -> list[str]: ...
    def describe_table(self, table: str) -> list[dict[str, Any]]: ...
    def query(self, sql: str, limit: int) -> QueryResult: ...


def _jsonable(v: Any) -> Any:
    if v is None or isinstance(v, (int, float, str, bool)):
        return v
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"<{len(bytes(v))} bytes>"
    return str(v)


class SQLiteDatabase:
    dialect = "sqlite"

    def __init__(self, path: str | Path, timeout_s: float = 5.0):
        p = Path(path).resolve()
        if not p.exists():
            raise FileNotFoundError(p)
        # mode=ro: SQLite itself refuses writes, independent of the SQL guard.
        self._conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=timeout_s, check_same_thread=False)
        self._timeout_s = timeout_s

    def list_tables(self) -> list[str]:
        cur = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [r[0] for r in cur.fetchall()]

    def describe_table(self, table: str) -> list[dict[str, Any]]:
        if table not in self.list_tables():
            raise KeyError(table)
        cur = self._conn.execute("SELECT name, type, \"notnull\", pk FROM pragma_table_info(?)", (table,))
        return [{"name": n, "type": t, "nullable": not nn, "primary_key": bool(pk)} for n, t, nn, pk in cur.fetchall()]

    def query(self, sql: str, limit: int) -> QueryResult:
        start = time.monotonic()
        deadline = start + self._timeout_s
        # Abort long-running queries: the handler is polled every 10k VM steps.
        self._conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        try:
            cur = self._conn.execute(sql)
            rows = cur.fetchmany(limit + 1)
        except sqlite3.OperationalError as e:
            if "interrupted" in str(e):
                raise TimeoutError(f"query exceeded {self._timeout_s}s") from e
            raise
        finally:
            self._conn.set_progress_handler(None, 0)
        cols = [d[0] for d in cur.description or []]
        return QueryResult(
            columns=cols,
            rows=[[_jsonable(v) for v in r] for r in rows[:limit]],
            truncated=len(rows) > limit,
            elapsed_ms=int((time.monotonic() - start) * 1000),
        )


class PostgresDatabase:
    dialect = "postgres"

    def __init__(self, url: str, timeout_s: float = 5.0, schema: str = "public"):
        import psycopg  # optional dependency: pip install "mcp-sql-readonly[postgres]"

        self._conn = psycopg.connect(url, autocommit=True)
        self._schema = schema
        with self._conn.cursor() as cur:
            # Second line of defence: the session cannot write even if the guard is bypassed.
            cur.execute("SET default_transaction_read_only = on")
            cur.execute(f"SET statement_timeout = {int(timeout_s * 1000)}")

    def list_tables(self) -> list[str]:
        with self._conn.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = %s ORDER BY table_name",
                (self._schema,),
            )
            return [r[0] for r in cur.fetchall()]

    def describe_table(self, table: str) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.column_name, c.data_type, c.is_nullable = 'YES',
                       EXISTS (
                         SELECT 1 FROM information_schema.table_constraints tc
                         JOIN information_schema.key_column_usage k
                           ON tc.constraint_name = k.constraint_name AND tc.table_schema = k.table_schema
                         WHERE tc.constraint_type = 'PRIMARY KEY' AND tc.table_schema = c.table_schema
                           AND tc.table_name = c.table_name AND k.column_name = c.column_name)
                FROM information_schema.columns c
                WHERE c.table_schema = %s AND c.table_name = %s ORDER BY c.ordinal_position
                """,
                (self._schema, table),
            )
            rows = cur.fetchall()
        if not rows:
            raise KeyError(table)
        return [{"name": n, "type": t, "nullable": nl, "primary_key": pk} for n, t, nl, pk in rows]

    def query(self, sql: str, limit: int) -> QueryResult:
        import psycopg

        start = time.monotonic()
        try:
            with self._conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchmany(limit + 1)
                cols = [d.name for d in cur.description or []]
        except psycopg.errors.QueryCanceled as e:
            raise TimeoutError(str(e)) from e
        return QueryResult(
            columns=cols,
            rows=[[_jsonable(v) for v in r] for r in rows[:limit]],
            truncated=len(rows) > limit,
            elapsed_ms=int((time.monotonic() - start) * 1000),
        )


def connect(url: str, timeout_s: float = 5.0) -> Database:
    """`sqlite:///path/to.db` or `postgresql://user:pass@host/db`."""
    parsed = urlparse(url)
    if parsed.scheme == "sqlite":
        return SQLiteDatabase(url.removeprefix("sqlite:///"), timeout_s)
    if parsed.scheme in ("postgres", "postgresql"):
        return PostgresDatabase(url, timeout_s)
    raise ValueError(f"unsupported database URL scheme: {parsed.scheme!r}")
