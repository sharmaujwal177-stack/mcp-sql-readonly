"""Small helpers: env parsing and the stdio/HTTP runner."""
from __future__ import annotations

import os
from typing import Any


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw else default


def serve(server: Any) -> None:
    """stdio by default; MCP_TRANSPORT=http serves Streamable HTTP at http://MCP_HOST:MCP_PORT/mcp."""
    transport = os.environ.get("MCP_TRANSPORT", "stdio").lower()
    if transport == "stdio":
        server.run()
    elif transport in ("http", "streamable-http"):
        server.run("streamable-http", host=os.environ.get("MCP_HOST", "127.0.0.1"), port=env_int("MCP_PORT", 8000))
    else:
        raise SystemExit(f"MCP_TRANSPORT must be stdio or http, got {transport!r}")
