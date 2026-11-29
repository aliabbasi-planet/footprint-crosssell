"""Live D1 checks: both dashboards headless (Streamlit AppTest) against the built marts.

Opt-in — needs Snowflake: FI_LIVE=1 plus SNOWFLAKE_DEFAULT_CONNECTION_NAME (both apps resolve
st.connection("snowflake") through it). Run with the interpreter that has the app deps
(streamlit, plotly, scipy, reportlab), e.g.

    FI_LIVE=1 SNOWFLAKE_DEFAULT_CONNECTION_NAME=<conn> python -m pytest \
        src/footprint_intel/tests/test_live_apps.py

The feedback-write test submits the real form, then deletes its own row (marked by ae_owner)
before anything can refresh the marts, so no brand is re-ranked.
"""
from __future__ import annotations

import os
import sys
import uuid

import pytest

from footprint_intel import config

pytestmark = pytest.mark.skipif(os.environ.get("FI_LIVE") != "1", reason="live Snowflake check: set FI_LIVE=1")

APPS = config.REPO_ROOT / "apps"
INTEL_APP = APPS / "footprint_intel" / "app.py"
COMMAND_APP = APPS / "footprint_command" / "app.py"
FEEDBACK = f"{config.CORE}.AE_FEEDBACK"

INTEL_ORIGINAL_TABS = ["Executive summary", "Gap & whitespace", "Country map", "Brand deep-dive",
                       "Share of wallet", "Commercial coverage", "Operator portfolio", "Next best action",
                       "Method & reliability", "Data quality", "Report generator"]
INTEL_NEW_TABS = ["Corroboration & confidence", "Research funnel", "Operating model & plays", "Evaluation"]
COMMAND_TABS = ["Command center", "Segmentation", "Targeting & warm-intro", "Opportunity sizing",
                "Coverage & reliability", "Report studio"]


@pytest.fixture(scope="module")
def sf():
    import snowflake.connector

    # Explicit pyformat: st.connection flips the module-wide default to qmark once an app has run.
    conn = snowflake.connector.connect(connection_name=os.environ["SNOWFLAKE_DEFAULT_CONNECTION_NAME"],
                                       paramstyle="pyformat")
    yield conn
    conn.close()


def _scalar(conn, sql: str, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        return cur.fetchone()[0]
    finally:
        cur.close()


def _run(app_path, timeout: int = 600):
    from streamlit.testing.v1 import AppTest

    app_dir = str(app_path.parent)
    if app_dir not in sys.path:   # the command center imports its sibling analytics/pdf_report modules
        sys.path.insert(0, app_dir)
    at = AppTest.from_file(str(app_path), default_timeout=timeout)
    return at.run()


def _labels(at) -> list[str]:
    return [t.label.split(": ", 1)[-1] for t in at.tabs]


def _errors(at) -> list[str]:
    return [e.value for e in at.error]


@pytest.mark.parametrize("app_path, expected", [
    (INTEL_APP, INTEL_ORIGINAL_TABS + INTEL_NEW_TABS),
    (COMMAND_APP, COMMAND_TABS),
], ids=["footprint_intel", "footprint_command"])
def test_app_renders_all_tabs_without_exceptions(sf, app_path, expected):
    before = _scalar(sf, f"SELECT COUNT(*) FROM {FEEDBACK}")
    at = _run(app_path)
    assert not at.exception, [e.value for e in at.exception]
    assert not _errors(at), _errors(at)
    assert _labels(at) == expected          # existing tabs unchanged, in order; new ones appended
    assert len(at.metric) >= 8
    assert _scalar(sf, f"SELECT COUNT(*) FROM {FEEDBACK}") == before   # rendering never writes


@pytest.mark.parametrize("app_path, form_id", [
    (INTEL_APP, "ae_feedback"),
    (COMMAND_APP, "cmd_ae_feedback"),
], ids=["footprint_intel", "footprint_command"])
def test_feedback_form_writes_with_bound_parameters(sf, app_path, form_id):
    marker = f"D1-VERIFIER-{uuid.uuid4().hex[:8]}"
    note = "D1 test row - it's deleted by the test; quotes ' and ; must bind safely"
    at = _run(app_path)
    try:
        form = [w for w in at.selectbox if w.form_id == form_id]
        brand = form[0].options[-1]
        form[0].set_value(brand)
        form[1].set_value("BAD")
        next(w for w in at.text_input if w.form_id == form_id).set_value(marker)
        next(w for w in at.text_area if w.form_id == form_id).set_value(note)
        next(b for b in at.button if b.form_id == form_id).click()
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert any(f"Saved BAD for {brand}" in s.value for s in at.success), _errors(at)
        cur = sf.cursor()
        try:
            cur.execute(f"SELECT brand, country, verdict, note, nba_ref FROM {FEEDBACK} WHERE ae_owner = %s",
                        (marker,))
            rows = cur.fetchall()
        finally:
            cur.close()
        assert len(rows) == 1
        row = rows[0]
        assert row[0] == brand and row[1] is None and row[2] == "BAD" and row[3] == note
        assert row[4]                                    # recommendation snapshot captured at submit
        latest = _scalar(sf, f"SELECT COUNT(*) FROM {config.CORE}.V_AE_FEEDBACK_LATEST "
                             "WHERE brand = %s AND country IS NULL AND verdict = 'BAD'", (brand,))
        assert latest == 1                               # visible to 09's brand-level feedback join
    finally:
        cur = sf.cursor()
        try:
            cur.execute(f"DELETE FROM {FEEDBACK} WHERE ae_owner = %s", (marker,))
        finally:
            cur.close()
    assert _scalar(sf, f"SELECT COUNT(*) FROM {FEEDBACK} WHERE ae_owner = %s", (marker,)) == 0


@pytest.mark.parametrize("protection", ["Digital signature (PAdES)", "None"])
def test_command_center_generates_report(protection):
    # The PDF path swallows failures into st.error, so a render-only AppTest would not catch them.
    at = _run(COMMAND_APP)
    next(r for r in at.radio if r.label == "Protection").set_value(protection)
    next(b for b in at.button if "Generate report" in b.label).click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert not _errors(at), _errors(at)
    ok = [s.value for s in at.success if s.value.startswith("Report generated")]
    assert ok, "no 'Report generated' message"
    if protection.startswith("Digital"):
        assert "Digitally signed" in ok[0] and "1 signature" in ok[0], ok[0]
    assert any("Download signed report" in d.label for d in at.download_button)
