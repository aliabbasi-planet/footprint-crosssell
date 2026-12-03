"""Dual-runtime Snowflake access.

The same three helpers work in both places the app runs:

  * Inside Snowflake (Streamlit-in-Snowflake): the active Snowpark session.
  * Locally: st.connection("snowflake"), which authenticates through your
    ~/.snowflake/connections.toml (or .streamlit/secrets.toml).

HOSTED tells the app which world it is in, in case a feature needs to adapt.
Callers get a plain pandas DataFrame back either way, with upper-case columns.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st


@st.cache_resource(show_spinner=False)
def _active_session():
    """The Snowpark session when hosted in Snowflake, else None (running locally)."""
    try:
        from snowflake.snowpark.context import get_active_session

        return get_active_session()
    except Exception:
        return None


HOSTED: bool = _active_session() is not None


def query(sql: str) -> pd.DataFrame:
    """Run a read query and return a DataFrame. Caching is the caller's choice."""
    session = _active_session()
    if session is not None:
        return session.sql(sql).to_pandas()
    return st.connection("snowflake").query(sql)


def fetch_uncached(sql: str) -> pd.DataFrame:
    """Read bypassing any cache -- used where a just-written row must show immediately."""
    session = _active_session()
    if session is not None:
        return session.sql(sql).to_pandas()
    cur = st.connection("snowflake").cursor()
    try:
        cur.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[c[0].upper() for c in cur.description])
    finally:
        cur.close()


def execute_write(sql: str, params: tuple) -> None:
    """Parameterized write (qmark placeholders), bypassing all caches."""
    session = _active_session()
    if session is not None:
        session.sql(sql, params=list(params)).collect()
        return
    cur = st.connection("snowflake").cursor()
    try:
        cur.execute(sql, params)
    finally:
        cur.close()
