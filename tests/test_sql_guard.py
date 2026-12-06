import pytest

from mcp_sql_readonly.guard import UnsafeQueryError, check_query


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "select * from orders where qty > 2 order by id limit 5",
    "WITH t AS (SELECT * FROM orders) SELECT count(*) FROM t",
    "SELECT id FROM customers UNION SELECT id FROM products",
])
def test_allows_reads(sql):
    q = check_query(sql, "sqlite", 10)
    assert q.limited_sql.endswith("LIMIT 11")


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "UPDATE products SET price_inr = 0",
    "INSERT INTO orders VALUES (1,1,1,1,'2026-01-01')",
    "DROP TABLE orders",
    "SELECT 1; DROP TABLE orders",
    "CREATE TABLE x AS SELECT * FROM orders",
    "PRAGMA writable_schema = 1",
    "ATTACH DATABASE '/tmp/x.db' AS x",
    "WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d",
    "SELECT * INTO backup FROM orders",
    "",
    "not sql at all ((",
])
def test_rejects_writes_and_garbage(sql):
    dialect = "postgres" if "RETURNING" in sql or "INTO backup" in sql else "sqlite"
    with pytest.raises(UnsafeQueryError):
        check_query(sql, dialect, 10)


def test_rejects_bad_limit():
    with pytest.raises(UnsafeQueryError):
        check_query("SELECT 1", "sqlite", 0)
