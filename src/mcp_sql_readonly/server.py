"""MCP server exposing a read-only view of a SQL database.

Run:  DATABASE_URL=sqlite:///examples/demo.sqlite mcp-sql-readonly
"""
from __future__ import annotations

import os
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .common import env_int, serve

from .db import Database, connect
from .guard import UnsafeQueryError, check_query

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000

# Closed world: the tools only touch the configured database.
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def build_server(db: Database, *, max_limit: int = MAX_LIMIT) -> MCPServer:
    server = MCPServer(
        name="sql-readonly",
        instructions=(
            "Read-only access to a SQL database. Call list_tables, then describe_table for the "
            "tables you need, then run_query with a single SELECT. Results are capped; ask for "
            "aggregates instead of raw rows when the table is large."
        ),
    )

    @server.tool(annotations=READ_ONLY)
    def list_tables() -> list[str]:
        """List the tables and views you can query."""
        return db.list_tables()

    @server.tool(annotations=READ_ONLY)
    def describe_table(table: str) -> list[dict[str, Any]]:
        """Columns of one table: name, type, nullable, primary_key."""
        try:
            return db.describe_table(table)
        except KeyError:
            raise ToolError(f"unknown table {table!r}. Call list_tables to see what exists.")

    @server.tool(annotations=READ_ONLY)
    def run_query(sql: str, limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
        """Run one read-only SELECT and return columns, rows and whether results were truncated.

        Args:
            sql: A single SELECT (CTEs and UNION are fine). Writes, DDL and multiple statements are rejected.
            limit: Max rows to return (1 to the server's cap).
        """
        limit = max(1, min(limit, max_limit))
        try:
            checked = check_query(sql, db.dialect, limit)
        except UnsafeQueryError as e:
            raise ToolError(f"query rejected: {e}")
        try:
            res = db.query(checked.limited_sql, limit)
        except TimeoutError as e:
            raise ToolError(f"query timed out: {e}. Add filters or aggregate.")
        except Exception as e:  # surface DB errors (bad column etc.) so the model can fix its SQL
            raise ToolError(f"database error: {e}")
        return {
            "columns": res.columns,
            "rows": res.rows,
            "row_count": len(res.rows),
            "truncated": res.truncated,
            "elapsed_ms": res.elapsed_ms,
        }

    @server.resource("schema://overview", mime_type="text/markdown")
    def schema_overview() -> str:
        """Every table with its columns, as markdown. Handy to attach as context."""
        lines = []
        for t in db.list_tables():
            cols = ", ".join(f"{c['name']} {c['type']}".strip() for c in db.describe_table(t))
            lines.append(f"- **{t}**: {cols}")
        return "\n".join(lines) or "_no tables_"

    return server


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL, e.g. sqlite:///examples/demo.sqlite")
    timeout = float(os.environ.get("QUERY_TIMEOUT_S", "5"))
    max_limit = env_int("MAX_ROWS", MAX_LIMIT)
    serve(build_server(connect(url, timeout), max_limit=max_limit))


if __name__ == "__main__":
    main()
