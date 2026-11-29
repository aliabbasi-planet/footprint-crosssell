"""Command-center analytics tests (pure pandas, no Snowflake / Streamlit).

apps/footprint_command/analytics.py is the glass-box engine behind the command
center and its PDF. These pin the C-5 / C-10 rules: CONFLICTED is a first-class
tier, the reliability buckets always sum to the actionable total, NBA joins never
fan out, and the in-app gold scorer agrees with the eval harness.
"""
from __future__ import annotations

import re
import sys

import pandas as pd
import pytest

from footprint_intel import config
from footprint_intel.eval import harness

APPS = config.REPO_ROOT / "apps"
sys.path.insert(0, str(APPS / "footprint_command"))
import analytics as A  # noqa: E402

STRICT_TIERS = ["HIGH_AUTHORITY", "CORROBORATED", "CONFLICTED", "SINGLE_SOURCE", "LOW_SOURCE_REVIEW"]


def _gap() -> pd.DataFrame:
    rows = [
        # brand, country, state, gap_sites, eur, strict, legacy, band, score
        ("FNAC", "FRANCE", "PARTIAL", 10, 1000.0, "HIGH_AUTHORITY", "CORROBORATED", "HIGH", 0.9),
        ("FNAC", "SPAIN", "WHITESPACE", 5, 500.0, "CONFLICTED", "CORROBORATED", "LOW", 0.4),
        ("FNAC", "ITALY", "WHITESPACE", 4, 400.0, "SINGLE_SOURCE", "CORROBORATED", "MEDIUM", 0.6),
        ("SSP", "SPAIN", "PARTIAL", 3, 300.0, "LOW_SOURCE_REVIEW", "LOW_SOURCE_REVIEW", "LOW", 0.3),
        ("SSP", "FRANCE", "PARTIAL", 2, 200.0, "CORROBORATED", "CORROBORATED", "HIGH", 0.95),
        ("SSP", "ITALY", "PARTIAL", 1, 100.0, "SOMETHING_NEW", "SINGLE_SOURCE", "MEDIUM", 0.5),
        ("SSP", "GREECE", "SATURATED", 0, 0.0, "HIGH_AUTHORITY", "HIGH_AUTHORITY", "HIGH", 0.8),
        ("SSP", "MONACO", "NO_EXTERNAL", None, None, None, None, None, None),
    ]
    cols = ["BRAND", "COUNTRY", "COVERAGE_STATE", "GAP_SITES", "GAP_VALUE_ILLUSTRATIVE_EUR",
            "EXTERNAL_RELIABILITY", "LEGACY_TIER", "CONFIDENCE_BAND", "CONFIDENCE_SCORE"]
    g = pd.DataFrame(rows, columns=cols)
    g["EXTERNAL_SITES"] = g["GAP_SITES"].fillna(0) + 5
    g.loc[g["COVERAGE_STATE"] == "NO_EXTERNAL", "EXTERNAL_SITES"] = None
    g["SERVED_STORES"], g["REV_PER_STORE_EUR"], g["VERTICAL"] = 5, 100.0, "Hotels"
    return g


def test_tier_vocabulary_matches_reconcile():
    assert A.REL_TIERS == STRICT_TIERS
    assert set(A.TIER_BUCKET) == set(STRICT_TIERS)
    assert A.TIER_BUCKET["CONFLICTED"] == "review"


def test_analytics_app_lists_every_strict_tier():
    src = (APPS / "footprint_intel" / "app.py").read_text(encoding="utf-8")
    m = re.search(r"^REL_TIERS = \[(.*?)\]", src, flags=re.M | re.S)
    assert m and re.findall(r'"([A-Z_]+)"', m.group(1)) == STRICT_TIERS
    color = re.search(r"^REL_COLOR = \{(.*?)\}", src, flags=re.M | re.S).group(1)
    assert all(f'"{t}"' in color for t in STRICT_TIERS)


@pytest.mark.parametrize("tier_col", ["EXTERNAL_RELIABILITY", "LEGACY_TIER"])
def test_trusted_value_split_buckets_sum_to_total(tier_col):
    s = A.trusted_value_split(_gap(), tier_col)
    assert s["total"] == 2500.0                      # actionable only: no SATURATED / NO_EXTERNAL / 0-gap
    assert s["trusted"] + s["single"] + s["review"] == pytest.approx(s["total"])
    assert s["conflicted"] + s["low_source"] == pytest.approx(s["review"])
    assert s["actionable_cells"] == 6


def test_trusted_value_split_strict_vs_legacy():
    strict, legacy = A.trusted_value_split(_gap()), A.trusted_value_split(_gap(), "LEGACY_TIER")
    assert (strict["trusted"], strict["single"], strict["review"]) == (1200.0, 400.0, 900.0)
    assert strict["conflicted"] == 500.0 and strict["conflicted_cells"] == 1
    assert strict["trusted_pct"] == pytest.approx(48.0)
    assert (legacy["trusted"], legacy["single"], legacy["review"]) == (2100.0, 100.0, 300.0)
    assert legacy["conflicted_cells"] == 0


def test_brand_master_never_fans_out():
    sow = pd.DataFrame({"BRAND": ["FNAC", "SSP"], "PENETRATION_PCT": [40.0, None]})
    nba = pd.DataFrame({"BRAND": ["FNAC", "FNAC", "SSP"], "RELIABILITY_SCORE": [70, 70, 50],
                        "TOP_CROSS_BRAND_OPERATOR": ["OP A", "OP A", None],
                        "PLAY_TYPE": ["UNKNOWN", "UNKNOWN", "OPERATOR_PLAY"], "FEEDBACK_RANK": [1, 1, 2]})
    m = A.brand_master(sow, nba)
    assert len(m) == 2 and m["BRAND"].is_unique
    assert m.set_index("BRAND")["WARM_INTRO"].to_dict() == {"FNAC": True, "SSP": False}
    assert "PLAY_TYPE" in m.columns and "FEEDBACK_RANK" in m.columns


def test_confidence_sizing_reconciles_to_actionable_total():
    g = _gap()
    cs, tot = A.confidence_sizing(g), A.confidence_band_totals(g)
    assert list(tot["CONFIDENCE_BAND"]) == ["HIGH", "MEDIUM", "LOW"]
    assert tot["GAP_EUR"].sum() == pytest.approx(2500.0) and tot["SHARE_PCT"].sum() == pytest.approx(100.0)
    assert cs["GAP_TOTAL_EUR"].sum() == pytest.approx(2500.0)
    bands = cs[["GAP_HIGH_CONF_EUR", "GAP_MEDIUM_CONF_EUR", "GAP_LOW_CONF_EUR"]].sum(axis=1)
    assert (bands - cs["GAP_TOTAL_EUR"]).abs().max() < 1e-9
    expected_weighted = 1000 * 0.9 + 500 * 0.4 + 400 * 0.6 + 300 * 0.3 + 200 * 0.95 + 100 * 0.5
    assert cs["CONF_WEIGHTED_EUR"].sum() == pytest.approx(expected_weighted)


def test_new_sections_degrade_before_build():
    pre = _gap().drop(columns=["CONFIDENCE_BAND", "CONFIDENCE_SCORE", "LEGACY_TIER"])
    assert A.confidence_sizing(pre).empty and A.confidence_band_totals(pre).empty
    assert A.play_split(pd.DataFrame({"BRAND": ["FNAC"]})).empty
    assert A.feedback_summary(pd.DataFrame({"BRAND": ["FNAC"]}))["available"] is False


def test_play_split_and_feedback_summary():
    nba = pd.DataFrame({
        "BRAND": ["FNAC", "SSP", "NH HOTEL GROUP"], "PLAY_TYPE": ["UNKNOWN", "OPERATOR_PLAY", "UNKNOWN"],
        "GAP_VALUE_ILLUSTRATIVE_EUR": [100.0, 50.0, 25.0],
        "TOP_CROSS_BRAND_OPERATOR": ["OP A", None, "OP B"], "TOP_PARENT_GROUP": [None, "GROUP X", "GROUP Y"],
        "FEEDBACK_VERDICT": ["BAD", None, None], "PRIORITY_RANK": [1, 2, 3], "FEEDBACK_RANK": [2, 1, 3]})
    ps = A.play_split(nba).set_index("PLAY_TYPE")
    assert list(ps.index) == ["OPERATOR_PLAY", "UNKNOWN"]       # PLAY_TYPES order, absent types dropped
    assert ps.loc["UNKNOWN", "BRANDS"] == 2 and ps.loc["UNKNOWN", "GAP_EUR"] == 125.0
    assert ps.loc["UNKNOWN", "WITH_WARM_INTRO"] == 2 and ps.loc["OPERATOR_PLAY", "WITH_PARENT_GROUP"] == 1
    fs = A.feedback_summary(nba)
    assert fs == {"available": True, "with_feedback": 1, "moved": 2, "verdicts": {"BAD": 1}}


def test_coverage_roadmap_keeps_conflicted_cells_out():
    road = A.coverage_roadmap(_gap())
    assert set(zip(road["BRAND"], road["COUNTRY"])) == {("SSP", "MONACO")}


def test_app_gold_scorer_matches_harness():
    gold = pd.DataFrame({"BRAND": ["FNAC", "FNAC", "FNAC", "SSP"], "COUNTRY": ["FRANCE", "SPAIN", "ITALY", "GREECE"],
                         "EXTERNAL_UNITS": [205, 36, 0, 1]})
    pred = pd.DataFrame({"BRAND": ["FNAC", "FNAC", "FNAC"], "COUNTRY": ["FRANCE", "SPAIN", "ITALY"],
                         "EXTERNAL_SITES": [230, 3, 1]})
    app = A.score_vs_gold(gold, pred)
    ref = harness.evaluate(
        [{"brand": b, "country": c, "external_units": u, "source_url": "https://x.example/f.pdf",
          "as_of": "2025-12-31"} for b, c, u in gold.itertuples(index=False)],
        pred.to_dict("records"))["pipeline_vs_gold"]
    assert (app["n_gold"], app["n_sized"], app["n_match"]) == (ref["n_gold"], ref["n_sized"], ref["n_match"]) == (4, 3, 2)
    assert app["precision"] == pytest.approx(ref["precision"])
    assert app["recall"] == pytest.approx(ref["recall"])
    assert app["mae"] == pytest.approx(ref["mae"])
