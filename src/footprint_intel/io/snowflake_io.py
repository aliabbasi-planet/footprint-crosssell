"""Thin Snowflake connection + execution helpers.

Uses a named connection from the Snowflake config (connections.toml), selected via
the `connection_name` argument or the SNOWFLAKE_DEFAULT_CONNECTION_NAME env var —
the same mechanism the opt15 dashboard uses. No credentials are ever hard-coded.
"""
from __future__ import annotations

import os
from typing import Any


def get_connection(connection_name: str | None = None):
    """Open a Snowflake connection using a named connection from connections.toml."""
    import snowflake.connector

    name = connection_name or os.environ.get("SNOWFLAKE_DEFAULT_CONNECTION_NAME")
    if name:
        return snowflake.connector.connect(connection_name=name)
    return snowflake.connector.connect()  # falls back to the default connection


def run(conn, sql: str) -> list[tuple[Any, ...]]:
    """Execute one statement; return fetched rows (empty for DDL)."""
    cur = conn.cursor()
    try:
        cur.execute(sql)
        try:
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()
