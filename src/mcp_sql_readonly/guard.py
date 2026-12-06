"""SQL guard: only a single read-only SELECT gets through.

Defence in depth: the database connection is also opened read-only, so the guard
is the first line, not the only one.
"""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

# Any of these anywhere in the tree means the statement can change state.
_FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
    exp.Alter, exp.TruncateTable, exp.Command, exp.Grant, exp.Into,
    exp.Copy, exp.Pragma, exp.Set, exp.Transaction, exp.Commit, exp.Rollback,
)
_ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)


class UnsafeQueryError(ValueError):
    """Raised when a query is not a single read-only SELECT."""


@dataclass(frozen=True)
class CheckedQuery:
    sql: str          # the original statement, normalised for the dialect
    limited_sql: str  # wrapped to return at most limit + 1 rows (the extra row signals truncation)


def check_query(sql: str, dialect: str, limit: int) -> CheckedQuery:
    if limit < 1:
        raise UnsafeQueryError("limit must be at least 1")
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except ParseError as e:
        raise UnsafeQueryError(f"could not parse SQL: {e.errors[0]['description'] if e.errors else e}") from e

    if len(statements) != 1:
        raise UnsafeQueryError("send exactly one statement")
    tree = statements[0]

    if not isinstance(tree, _ALLOWED_ROOTS):
        raise UnsafeQueryError(f"only SELECT queries are allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise UnsafeQueryError(f"{node.key.upper()} is not allowed in a read-only query")

    normalised = tree.sql(dialect=dialect)
    # Wrap rather than rewrite: keeps the user's own LIMIT/ORDER BY semantics intact.
    limited = f"SELECT * FROM ({normalised}) AS _q LIMIT {int(limit) + 1}"
    return CheckedQuery(sql=normalised, limited_sql=limited)
