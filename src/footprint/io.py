"""Thin Snowflake connection + execution helpers.

Authentication is always a named connection from the Snowflake config
(~/.snowflake/connections.toml), chosen by name -- no credentials are ever read
from this repo. The name comes from the resolved config
(SNOWFLAKE_CONNECTION_NAME) or an explicit argument.
"""
from __future__ import annotations

import os
from typing import Any


def get_connection(connection_name: str | None = None):
    """Open a Snowflake connection using a named connection from connections.toml."""
    import snowflake.connector

    name = connection_name or os.environ.get("SNOWFLAKE_CONNECTION_NAME")
    if name:
        return snowflake.connector.connect(connection_name=name)
    return snowflake.connector.connect()  # the default connection


def run(conn, sql: str) -> list[tuple[Any, ...]]:
    """Execute one statement; return fetched rows (empty for DDL/DML without a result set)."""
    cur = conn.cursor()
    try:
        cur.execute(sql)
        try:
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()
