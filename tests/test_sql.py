"""The SQL templating engine: placeholder substitution + statement splitting."""
from __future__ import annotations

from footprint import sql


def test_render_substitutes_known_placeholders():
    out = sql.render("USE ${FOOTPRINT_CORE_DB}.${FOOTPRINT_SCHEMA};", {
        "FOOTPRINT_CORE_DB": "DB", "FOOTPRINT_SCHEMA": "S"})
    assert out == "USE DB.S;"


def test_render_leaves_unknown_placeholders_untouched():
    assert sql.render("${UNKNOWN}", {}) == "${UNKNOWN}"


def test_split_keeps_dollar_quoted_bodies_intact():
    text = """
    CREATE OR REPLACE FUNCTION f() RETURNS STRING AS $$
      SELECT 'a; still inside -- not a comment';
    $$;
    SELECT 1;
    """
    stmts = sql.split_statements(text)
    assert len(stmts) == 2
    assert "$$" in stmts[0] and "a; still inside" in stmts[0]
    assert stmts[1] == "SELECT 1"


def test_split_ignores_semicolons_in_strings_and_comments():
    stmts = sql.split_statements("SELECT ';' AS a;  -- trailing; comment\nSELECT 2;")
    assert stmts == ["SELECT ';' AS a", "SELECT 2"]


def test_split_handles_escaped_quotes():
    stmts = sql.split_statements("SELECT 'it''s fine; really';")
    assert stmts == ["SELECT 'it''s fine; really'"]
