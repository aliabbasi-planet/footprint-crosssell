"""Eval-lane tests: harness metrics + calibration gate (pure, no Snowflake)."""
from __future__ import annotations

import datetime as dt

import pytest

from footprint_intel import config
from footprint_intel.eval import calibration, harness

URL = "https://example.com/annual-report.pdf"


def _gold(brand, country, units, as_of="2025-12-31", url=URL):
    return {"brand": brand, "country": country, "external_units": units, "source_url": url, "as_of": as_of}


def _ext(brand, country, sites, tier="HIGH_AUTHORITY", band="HIGH", score=0.9):
    return {"BRAND": brand, "COUNTRY": country, "EXTERNAL_SITES": sites, "EXTERNAL_RELIABILITY": tier,
            "CONFIDENCE_BAND": band, "CONFIDENCE_SCORE": score}


def test_tolerance_rule():
    assert harness.within_tolerance(115, 100)            # exactly 15%
    assert not harness.within_tolerance(116, 100)
    assert harness.within_tolerance(2, 1)                # absolute floor of 1 site
    assert not harness.within_tolerance(3, 1)
    assert harness.within_tolerance(0, 0)


def test_wilson_interval():
    assert harness.wilson(0, 0) is None
    lo, hi = harness.wilson(30, 35)
    assert 0.0 <= lo < 30 / 35 < hi <= 1.0
    assert harness.wilson(5, 5)[1] == pytest.approx(1.0)


def test_validate_gold_rejects_inadmissible_labels():
    rows = [
        _gold("SCANDIC HOTELS", "SWEDEN", 88),
        _gold("NOT A BRAND", "SWEDEN", 1),
        _gold("SCANDIC HOTELS", "ATLANTIS", 1),
        _gold("SCANDIC HOTELS", "NORWAY", "8.5"),
        _gold("SCANDIC HOTELS", "DENMARK", 27, url="scandic.com/report"),
        _gold("SCANDIC HOTELS", "GERMANY", 9, as_of=None),
    ]
    labels, rejected, dupes = harness.validate_gold(rows)
    assert list(labels) == [("SCANDIC HOTELS", "SWEDEN")]
    assert len(rejected) == 5 and dupes == 0


def test_validate_gold_keeps_latest_duplicate():
    labels, _, dupes = harness.validate_gold([_gold("FNAC", "FRANCE", 200, "2024-12-31"),
                                              _gold("fnac ", "france", 205, "2025-12-31"),
                                              _gold("FNAC", "FRANCE", 190, "2023-12-31")])
    assert dupes == 2
    assert labels[("FNAC", "FRANCE")]["gold"] == 205
    assert labels[("FNAC", "FRANCE")]["as_of"] == dt.date(2025, 12, 31)


def test_evaluate_precision_recall_mae():
    gold = [_gold("FNAC", "FRANCE", 205), _gold("FNAC", "SPAIN", 36), _gold("FNAC", "BELGIUM", 14),
            _gold("FNAC", "PORTUGAL", 40)]
    ext = [_ext("FNAC", "FRANCE", 210),                                   # match
           _ext("FNAC", "SPAIN", 3, tier="CONFLICTED", band="LOW", score=0.4),   # wrong
           _ext("FNAC", "BELGIUM", 14, tier="SINGLE_SOURCE", band="MEDIUM", score=0.6),  # match
           _ext("FNAC", "ITALY", 511)]                                    # not labelled
    res = harness.evaluate(gold, ext, grid_cells=525)
    pv = res["pipeline_vs_gold"]
    assert (pv["n_gold"], pv["n_sized"], pv["n_match"]) == (4, 3, 2)
    assert pv["precision"] == pytest.approx(2 / 3)
    assert pv["recall"] == pytest.approx(2 / 4)
    assert pv["mae"] == pytest.approx((5 + 33 + 0) / 3)
    assert pv["breakdown"]["external_reliability"]["CONFLICTED"] == {"n": 1, "match": 0}
    assert pv["breakdown"]["confidence_band"]["HIGH"] == {"n": 1, "match": 1}
    cov = res["coverage"]
    assert cov["labelled_cells"] == 4 and cov["pipeline_cells"] == 4 and cov["pipeline_cells_labelled"] == 3
    assert cov["labelled_pct"] == pytest.approx(100 * 4 / 525)
    assert res["calibration"]["active"] is False


def test_regression_diff_vs_benchmark():
    gold = [_gold("FNAC", "FRANCE", 205)]
    ext = [_ext("FNAC", "FRANCE", 205), _ext("FNAC", "SPAIN", 36)]
    bench = [{"BRAND": "FNAC", "COUNTRY": "FRANCE", "ADJUDICATED_STORE_COUNT": 300},
             {"BRAND": "FNAC", "COUNTRY": "ITALY", "ADJUDICATED_STORE_COUNT": 9}]
    d = harness.evaluate(gold, ext, bench)["pipeline_vs_benchmark"]
    assert (d["n_overlap"], d["n_agree"], d["pipeline_only"], d["benchmark_only"]) == (1, 0, 1, 1)
    assert d["largest_divergences"][0]["abs_diff"] == 95


def test_seed_gold_csv_is_admissible():
    labels, rejected, dupes = harness.validate_gold(harness.load_gold_csv())
    assert len(labels) == 39 and not rejected and not dupes
    for (brand, country), lab in labels.items():
        assert brand in config.BRANDS and country in config.COUNTRIES
        assert lab["source_url"].startswith("https://")
        # never derived from the pipeline's own AI-Mode answers (circular ground truth)
        assert "google." not in lab["source_url"]


def _fetch(tables: dict):
    def fetch(sql: str):
        for key, rows in tables.items():
            if key in sql:
                if isinstance(rows, Exception):
                    raise rows
                return rows
        raise AssertionError(f"unexpected SQL: {sql}")
    return fetch


def test_run_eval_with_injected_fetch():
    fetch = _fetch({"GOLD_EVAL_LABELS": [_gold("FNAC", "FRANCE", 205)],
                    "INT_EXTERNAL_FOOTPRINT": [_ext("FNAC", "FRANCE", 205)],
                    "BENCHMARK_OPT15": [],
                    "BRAND_COUNTRY_GRID": [{"N": 525}]})
    res = harness.run_eval(fetch=fetch, print_report=False)
    assert res["gold_source"]["origin"] == harness.GOLD_TABLE
    assert res["pipeline_vs_gold"]["precision"] == 1.0
    assert "precision" in harness.format_report(res)


def test_run_eval_falls_back_to_seed_csv_only_in_auto():
    broken = _fetch({"GOLD_EVAL_LABELS": RuntimeError("does not exist"),
                     "INT_EXTERNAL_FOOTPRINT": [], "BENCHMARK_OPT15": RuntimeError("dropped"),
                     "BRAND_COUNTRY_GRID": [{"n": 525}]})
    res = harness.run_eval(fetch=broken, print_report=False)
    assert "fallback" in res["gold_source"]["origin"] and res["gold_source"]["rows"] == 39
    assert res["benchmark_vs_gold"] is None and "dropped" in res["benchmark_error"]
    with pytest.raises(RuntimeError):
        harness.run_eval(fetch=broken, gold_source="table", print_report=False)
    with pytest.raises(ValueError):
        harness.run_eval(fetch=broken, gold_source="bogus", print_report=False)


def test_calibrator_is_inert_below_gate():
    cal = calibration.fit_calibrator([0.9] * 35, [True] * 30 + [False] * 5)
    assert cal.active is False and cal.method == "identity"
    assert cal.predict(0.42) == 0.42
    assert "100" in cal.reason
    ok, why = calibration.gate(200, 195, 5)
    assert not ok and "15" in why


def test_calibrator_activates_platt_when_enough_labels():
    pytest.importorskip("scipy")
    scores = [i / 119 for i in range(120)]
    outcomes = [s > 0.4 for s in scores]
    cal = calibration.fit_calibrator(scores, outcomes)
    assert cal.active and cal.method == "platt"
    assert cal.predict(0.95) > cal.predict(0.05)          # monotone in the raw score
    assert cal.brier_calibrated <= cal.brier_raw + 1e-9
