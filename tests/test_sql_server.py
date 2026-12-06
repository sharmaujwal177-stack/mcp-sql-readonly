import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client

from mcp_sql_readonly.db import SQLiteDatabase
from mcp_sql_readonly.server import build_server

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.anyio



@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("db") / "demo.sqlite"
    subprocess.run([sys.executable, str(ROOT / "examples" / "seed_demo.py"), str(p)], check=True)
    return p


@pytest.fixture
async def client(db_path):
    async with Client(build_server(SQLiteDatabase(db_path), max_limit=50)) as c:
        yield c


async def test_lists_tools_with_read_only_hint(client):
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"list_tables", "describe_table", "run_query"}
    assert all(t.annotations.read_only_hint for t in tools.values())


async def test_list_and_describe(client):
    res = await client.call_tool("list_tables", {})
    assert res.structured_content["result"] == ["customers", "orders", "products"]
    res = await client.call_tool("describe_table", {"table": "products"})
    cols = [c["name"] for c in res.structured_content["result"]]
    assert cols == ["id", "name", "category", "price_inr"]


async def test_unknown_table_is_a_tool_error(client):
    res = await client.call_tool("describe_table", {"table": "nope"})
    assert res.is_error and "list_tables" in res.content[0].text


async def test_query_and_cap(client):
    res = await client.call_tool("run_query", {"sql": "SELECT * FROM orders", "limit": 500})
    out = res.structured_content
    assert out["row_count"] == 50 and out["truncated"] is True

    res = await client.call_tool("run_query", {
        "sql": "SELECT p.category, SUM(o.qty * p.price_inr) AS revenue FROM orders o "
               "JOIN products p ON p.id = o.product_id GROUP BY 1 ORDER BY 2 DESC"})
    out = res.structured_content
    assert out["columns"] == ["category", "revenue"] and out["truncated"] is False


async def test_write_is_rejected(client, db_path):
    res = await client.call_tool("run_query", {"sql": "DELETE FROM orders"})
    assert res.is_error and "rejected" in res.content[0].text
    res = await client.call_tool("run_query", {"sql": "SELECT count(*) AS n FROM orders"})
    assert res.structured_content["rows"] == [[1500]]


def test_connection_is_read_only_even_without_guard(db_path):
    import sqlite3
    db = SQLiteDatabase(db_path)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.query("DELETE FROM orders", 10)


async def test_schema_resource(client):
    res = await client.read_resource("schema://overview")
    assert "**orders**" in res.contents[0].text
