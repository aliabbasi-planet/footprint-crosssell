"""Eval-lane tests: harness metrics + calibration gate (pure, no Snowflake).

These use brands that are in the enterprise universe (the 191 in the seeds), so
the harness's universe filter keeps them. The seed gold set includes a few
brands from the earlier limited study (e.g. FNAC) that are out of the enterprise
universe; the harness correctly drops those, which the admissibility test asserts.
"""
from __future__ import annotations

import datetime as dt

import pytest

from footprint.eval import calibration, harness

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


def test_validate_gold_keeps_latest_duplicate():
    labels, _, dupes = harness.validate_gold([_gold("SSP", "FRANCE", 200, "2024-12-31"),
                                              _gold("ssp ", "france", 205, "2025-12-31"),
                                              _gold("SSP", "FRANCE", 190, "2023-12-31")])
    assert dupes == 2
    assert labels[("SSP", "FRANCE")]["gold"] == 205
    assert labels[("SSP", "FRANCE")]["as_of"] == dt.date(2025, 12, 31)


def test_evaluate_precision_recall_mae():
    gold = [_gold("SCANDIC HOTELS", "SWEDEN", 205), _gold("SCANDIC HOTELS", "SPAIN", 36),
            _gold("SCANDIC HOTELS", "BELGIUM", 14), _gold("SCANDIC HOTELS", "PORTUGAL", 40)]
    ext = [_ext("SCANDIC HOTELS", "SWEDEN", 210),                                   # match
           _ext("SCANDIC HOTELS", "SPAIN", 3, tier="CONFLICTED", band="LOW", score=0.4),   # wrong
           _ext("SCANDIC HOTELS", "BELGIUM", 14, tier="SINGLE_SOURCE", band="MEDIUM", score=0.6),  # match
           _ext("SCANDIC HOTELS", "ITALY", 511)]                                    # not labelled
    res = harness.evaluate(gold, ext, grid_cells=4011)
    pv = res["pipeline_vs_gold"]
    assert (pv["n_gold"], pv["n_sized"], pv["n_match"]) == (4, 3, 2)
    assert pv["precision"] == pytest.approx(2 / 3)
    assert pv["recall"] == pytest.approx(2 / 4)
    assert pv["mae"] == pytest.approx((5 + 33 + 0) / 3)
    assert pv["breakdown"]["external_reliability"]["CONFLICTED"] == {"n": 1, "match": 0}
    assert pv["breakdown"]["confidence_band"]["HIGH"] == {"n": 1, "match": 1}


def test_seed_gold_csv_admissible_rows_are_in_universe():
    # The seed gold set carries a few out-of-universe brands from the earlier limited
    # study; the harness drops them. Every row it KEEPS must be a clean primary source.
    labels, rejected, dupes = harness.validate_gold(harness.load_gold_csv())
    assert dupes == 0
    assert len(labels) >= 30            # the in-universe majority survives
    assert len(labels) + len(rejected) == 39
    for lab in labels.values():
        assert lab["source_url"].startswith("https://")
        assert "google." not in lab["source_url"]   # never circular (our own AI answers)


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
    fetch = _fetch({"GOLD_EVAL_LABELS": [_gold("SCANDIC HOTELS", "SWEDEN", 205)],
                    "INT_EXTERNAL_FOOTPRINT": [_ext("SCANDIC HOTELS", "SWEDEN", 205)],
                    "BENCHMARK_OPT15": [],
                    "BRAND_COUNTRY_GRID": [{"N": 4011}]})
    res = harness.run_eval(fetch=fetch, print_report=False)
    assert res["gold_source"]["origin"] == harness.GOLD_TABLE
    assert res["pipeline_vs_gold"]["precision"] == 1.0
    assert "precision" in harness.format_report(res)


def test_calibrator_is_inert_below_gate():
    cal = calibration.fit_calibrator([0.9] * 35, [True] * 30 + [False] * 5)
    assert cal.active is False and cal.method == "identity"
    assert cal.predict(0.42) == 0.42
