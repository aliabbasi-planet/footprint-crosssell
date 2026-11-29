"""Eval harness: score the external footprint against the hand-labelled gold set.

Ground truth = GOLD_EVAL_LABELS (sql/footprint_intel/14_gold_eval.sql), seeded from
``gold_labels.csv``: brand x country site counts read off brand filings / annual reports /
official IR documents, each row carrying source_url + as_of (Option-A: primary sources only).

A prediction p *matches* gold g when ``|p - g| <= max(ABS_TOL, REL_TOL * g)``.

* precision = matched / gold cells the system sized   (of what it asserted, how much is right)
* recall    = matched / all gold cells                 (of the labelled truth, how much it recovered)
* MAE / median AE / bias (mean p - g) over sized cells; WAPE = sum|p - g| / sum g.

The same scorer runs on BENCHMARK_OPT15 (the previous adjudicated footprint) so both systems
face identical truth. The pipeline-vs-benchmark diff is a REGRESSION signal only — the benchmark
is not ground truth (both lean on the same web answers). Coverage is always printed: a few dozen
labels out of 525 cells make every metric indicative, hence the Wilson 95% intervals.

Entrypoint: :func:`run_eval` (the CLI ``eval`` subcommand is wired by the orchestration step).
"""
from __future__ import annotations

import csv
import datetime as _dt
import math
import statistics
from pathlib import Path
from typing import Any, Callable, Iterable

from .. import config
from . import calibration

GOLD_TABLE = f"{config.CORE}.GOLD_EVAL_LABELS"
EXTERNAL_TABLE = f"{config.CORE}.INT_EXTERNAL_FOOTPRINT"
GRID_TABLE = f"{config.CORE}.BRAND_COUNTRY_GRID"
GOLD_CSV = Path(__file__).with_name("gold_labels.csv")

REL_TOL = 0.15   # same 15% agreement band as the reconcile corroboration rule
ABS_TOL = 1.0    # absolute floor: a 1-vs-2-site cell is not scored as a 50% miss
TOP_N = 5

GOLD_SQL = f"SELECT brand, country, external_units, source_url, as_of, note FROM {GOLD_TABLE}"
EXTERNAL_SQL = f"SELECT * FROM {EXTERNAL_TABLE}"   # * picks up confidence_* columns once 09 adds them
BENCHMARK_SQL = (f"SELECT UPPER(TRIM(brand)) AS brand, UPPER(TRIM(country)) AS country, "
                 f"adjudicated_store_count FROM {config.BENCHMARK}")
GRID_SQL = f"SELECT COUNT(*) AS n FROM {GRID_TABLE}"

Row = dict[str, Any]
Fetch = Callable[[str], list[Row]]
Key = tuple[str, str]


# --- small pure helpers -------------------------------------------------------
def within_tolerance(pred: float, gold: float, rel_tol: float = REL_TOL,
                     abs_tol: float = ABS_TOL) -> bool:
    return abs(pred - gold) <= max(abs_tol, rel_tol * abs(gold))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for k successes out of n (None when n == 0)."""
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, mid - half), min(1.0, mid + half)


def _ratio(k: int, n: int) -> float | None:
    return k / n if n else None


def _as_float(v: Any) -> float | None:
    if v is None or (isinstance(v, str) and v.strip().upper() in ("", "NONE", "NULL")):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _as_int(v: Any) -> int | None:
    f = _as_float(v)
    return int(f) if f is not None and f.is_integer() else None


def _as_date(v: Any) -> _dt.date | None:
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    try:
        return _dt.date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        return None


def _key(r: Row) -> Key:
    return str(r.get("brand") or "").strip().upper(), str(r.get("country") or "").strip().upper()


def _in_scope(k: Key) -> bool:
    return k[0] in config.BRANDS and k[1] in config.COUNTRIES


def _lower_keys(rows: Iterable[Row] | None) -> list[Row]:
    return [{str(c).lower(): v for c, v in r.items()} for r in (rows or [])]


# --- gold labels --------------------------------------------------------------
def load_gold_csv(path: Path = GOLD_CSV) -> list[Row]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def validate_gold(rows: Iterable[Row]) -> tuple[dict[Key, Row], list[Row], int]:
    """Normalise + validate label rows -> ({(brand, country): label}, rejected, n_duplicates).

    A label is admissible only with an in-scope brand x country, a non-negative integer count,
    a resolvable http(s) source_url and an as_of date. Duplicates keep the latest as_of.
    """
    labels: dict[Key, Row] = {}
    rejected: list[Row] = []
    dupes = 0
    for r in rows:
        k = _key(r)
        units = _as_int(r.get("external_units"))
        url = str(r.get("source_url") or "").strip()
        as_of = _as_date(r.get("as_of"))
        reason = None
        if k[0] not in config.BRANDS:
            reason = "brand not in study scope"
        elif k[1] not in config.COUNTRIES:
            reason = "country not in study scope"
        elif units is None or units < 0:
            reason = "external_units missing, fractional or negative"
        elif not url.lower().startswith(("http://", "https://")):
            reason = "no resolvable source_url (Option-A requires one)"
        elif as_of is None:
            reason = "as_of missing"
        if reason:
            rejected.append({"brand": k[0], "country": k[1], "reason": reason})
            continue
        if k in labels:
            dupes += 1
            if as_of <= labels[k]["as_of"]:
                continue
        labels[k] = {"brand": k[0], "country": k[1], "gold": units, "source_url": url,
                     "as_of": as_of, "note": r.get("note")}
    return labels, rejected, dupes


# --- scoring ------------------------------------------------------------------
def _predictions(rows: Iterable[Row], value_col: str) -> dict[Key, Row]:
    out: dict[Key, Row] = {}
    for r in rows:
        k = _key(r)
        v = _as_float(r.get(value_col))
        if v is not None and _in_scope(k):
            out[k] = {**r, "pred": v}
    return out


def score(labels: dict[Key, Row], preds: dict[Key, Row], *, rel_tol: float = REL_TOL,
          abs_tol: float = ABS_TOL) -> dict[str, Any]:
    """Precision / recall / error metrics of `preds` against `labels` (per-cell detail kept)."""
    cells: list[Row] = []
    for k in sorted(labels):
        lab, p = labels[k], preds.get(k)
        cell = {"brand": k[0], "country": k[1], "gold": lab["gold"], "as_of": lab["as_of"].isoformat(),
                "source_url": lab["source_url"], "pred": None, "abs_err": None, "status": "MISSED"}
        if p is not None:
            cell.update(pred=p["pred"], abs_err=abs(p["pred"] - lab["gold"]),
                        status="MATCH" if within_tolerance(p["pred"], lab["gold"], rel_tol, abs_tol) else "WRONG",
                        external_reliability=p.get("external_reliability"),
                        source_tier=p.get("source_tier"),
                        confidence_score=_as_float(p.get("confidence_score")),
                        confidence_band=p.get("confidence_band"))
        cells.append(cell)
    sized = [c for c in cells if c["pred"] is not None]
    n_match = sum(c["status"] == "MATCH" for c in sized)
    errs = [c["pred"] - c["gold"] for c in sized]
    abs_errs = [abs(e) for e in errs]
    gold_sum = sum(c["gold"] for c in sized)
    precision, recall = _ratio(n_match, len(sized)), _ratio(n_match, len(cells))
    f1 = None if precision is None or recall is None else (
        0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall))
    breakdown: dict[str, dict[str, dict[str, int]]] = {}
    for fld in ("external_reliability", "confidence_band"):
        groups: dict[str, dict[str, int]] = {}
        for c in sized:
            if c.get(fld) is None:
                continue
            g = groups.setdefault(str(c[fld]), {"n": 0, "match": 0})
            g["n"] += 1
            g["match"] += c["status"] == "MATCH"
        if groups:
            breakdown[fld] = dict(sorted(groups.items()))
    return {
        "n_gold": len(cells), "n_sized": len(sized), "n_match": n_match,
        "precision": precision, "precision_ci95": wilson(n_match, len(sized)),
        "recall": recall, "recall_ci95": wilson(n_match, len(cells)), "f1": f1,
        "mae": statistics.fmean(abs_errs) if abs_errs else None,
        "median_ae": statistics.median(abs_errs) if abs_errs else None,
        "bias": statistics.fmean(errs) if errs else None,
        "wape": sum(abs_errs) / gold_sum if gold_sum else None,
        "breakdown": breakdown, "cells": cells,
    }


def regression_diff(pipeline: dict[Key, Row], benchmark: dict[Key, Row], *,
                    rel_tol: float = REL_TOL, abs_tol: float = ABS_TOL,
                    top_n: int = TOP_N) -> dict[str, Any]:
    """Pipeline vs BENCHMARK_OPT15 on overlapping cells (benchmark used as the reference)."""
    overlap = sorted(set(pipeline) & set(benchmark))
    diffs = []
    n_agree = 0
    for k in overlap:
        p, b = pipeline[k]["pred"], benchmark[k]["pred"]
        n_agree += within_tolerance(p, b, rel_tol, abs_tol)
        diffs.append((abs(p - b), k, p, b))
    diffs.sort(key=lambda d: (-d[0], d[1]))
    return {
        "n_pipeline": len(pipeline), "n_benchmark": len(benchmark), "n_overlap": len(overlap),
        "n_agree": n_agree, "agreement_rate": _ratio(n_agree, len(overlap)),
        "mae": statistics.fmean(d[0] for d in diffs) if diffs else None,
        "pipeline_only": len(set(pipeline) - set(benchmark)),
        "benchmark_only": len(set(benchmark) - set(pipeline)),
        "largest_divergences": [{"brand": k[0], "country": k[1], "pipeline": p, "benchmark": b,
                                 "abs_diff": d} for d, k, p, b in diffs[:top_n]],
    }


def evaluate(gold_rows: Iterable[Row], external_rows: Iterable[Row],
             benchmark_rows: Iterable[Row] | None = None, *, grid_cells: int | None = None,
             rel_tol: float = REL_TOL, abs_tol: float = ABS_TOL) -> dict[str, Any]:
    """Pure evaluation (no I/O): gold + INT_EXTERNAL_FOOTPRINT (+ benchmark) rows -> metrics."""
    labels, rejected, dupes = validate_gold(_lower_keys(gold_rows))
    ext_rows = _lower_keys(external_rows)
    pipe = _predictions(ext_rows, "external_sites")
    bench = None if benchmark_rows is None else _predictions(
        _lower_keys(benchmark_rows), "adjudicated_store_count")
    grid = grid_cells or len(config.BRANDS) * len(config.COUNTRIES)
    by_vertical: dict[str, int] = {}
    for b, _ in labels:
        by_vertical[config.BRANDS[b]] = by_vertical.get(config.BRANDS[b], 0) + 1
    pipe_vs_gold = score(labels, pipe, rel_tol=rel_tol, abs_tol=abs_tol)

    has_conf = any("confidence_score" in r for r in ext_rows)
    pairs = [(c["confidence_score"], c["status"] == "MATCH") for c in pipe_vs_gold["cells"]
             if c["pred"] is not None and c.get("confidence_score") is not None]
    cal = calibration.fit_calibrator([s for s, _ in pairs], [o for _, o in pairs]).summary()
    if not has_conf:
        cal["reason"] = "INT_EXTERNAL_FOOTPRINT has no confidence_score column yet - " + cal["reason"]

    return {
        "tolerance": {"rel_tol": rel_tol, "abs_tol": abs_tol},
        "coverage": {
            "grid_cells": grid, "labelled_cells": len(labels),
            "labelled_pct": 100.0 * len(labels) / grid if grid else None,
            "labelled_brands": len({b for b, _ in labels}), "brands_total": len(config.BRANDS),
            "by_vertical": dict(sorted(by_vertical.items())),
            "pipeline_cells": len(pipe), "pipeline_cells_labelled": len(set(pipe) & set(labels)),
            "rejected_labels": len(rejected), "duplicate_labels": dupes,
        },
        "pipeline_vs_gold": pipe_vs_gold,
        "benchmark_vs_gold": None if bench is None else score(labels, bench, rel_tol=rel_tol,
                                                              abs_tol=abs_tol),
        "pipeline_vs_benchmark": None if bench is None else regression_diff(
            pipe, bench, rel_tol=rel_tol, abs_tol=abs_tol),
        "calibration": cal,
        "rejected": rejected,
    }


# --- report -------------------------------------------------------------------
def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _num(x: float | None, nd: int = 1, sign: bool = False) -> str:
    return "n/a" if x is None else f"{x:{'+' if sign else ''},.{nd}f}"


def _ci(ci: tuple[float, float] | None) -> str:
    return "" if not ci else f" [95% CI {100 * ci[0]:.0f}-{100 * ci[1]:.0f}%]"


def _score_lines(title: str, sc: dict[str, Any]) -> list[str]:
    out = [title,
           f"  sized {sc['n_sized']} / {sc['n_gold']} gold cells, {sc['n_match']} within tolerance",
           f"  precision {_pct(sc['precision'])}{_ci(sc['precision_ci95'])} | "
           f"recall {_pct(sc['recall'])}{_ci(sc['recall_ci95'])} | F1 {_pct(sc['f1'])}",
           f"  MAE {_num(sc['mae'])} sites | median AE {_num(sc['median_ae'])} | "
           f"bias {_num(sc['bias'], sign=True)} (pred - gold) | WAPE {_pct(sc['wape'])}"]
    for fld, groups in sc["breakdown"].items():
        out.append(f"  by {fld} (match/sized): "
                   + ", ".join(f"{k} {v['match']}/{v['n']}" for k, v in groups.items()))
    wrong = sorted((c for c in sc["cells"] if c["status"] == "WRONG"), key=lambda c: -c["abs_err"])
    if wrong:
        out.append("  outside tolerance: " + "; ".join(
            f"{c['brand']}|{c['country']} gold {c['gold']} vs {_num(c['pred'], 0)}" for c in wrong[:TOP_N])
            + (f"; +{len(wrong) - TOP_N} more" if len(wrong) > TOP_N else ""))
    missed = [c for c in sc["cells"] if c["status"] == "MISSED"]
    if missed:
        out.append(f"  not sized ({len(missed)}): " + ", ".join(
            f"{c['brand']}|{c['country']}" for c in missed[:8]) + (" ..." if len(missed) > 8 else ""))
    return out


def format_report(res: dict[str, Any]) -> str:
    tol, cov, src = res["tolerance"], res["coverage"], res.get("gold_source") or {}
    lines = ["Footprint Intelligence - eval vs hand-labelled gold set (Option-A primary sources)"]
    origin = f"gold source : {src.get('origin', 'n/a')} ({src.get('rows', '?')} rows"
    if "seed_csv_rows" in src:
        origin += (f"; seed CSV {src['seed_csv_rows']}; {src['table_only']} table-only; "
                   f"{src['seed_missing_from_table']} seed rows missing from table")
    lines.append(origin + ")" + (f" - {src['reason']}" if src.get("reason") else ""))
    lines.append(f"tolerance   : |pred - gold| <= max({tol['abs_tol']:g}, {tol['rel_tol']:.0%} x gold)")
    lines.append(f"coverage    : {cov['labelled_cells']} / {cov['grid_cells']} grid cells labelled "
                 f"({_num(cov['labelled_pct'])}%) across {cov['labelled_brands']} / "
                 f"{cov['brands_total']} brands; {cov['pipeline_cells_labelled']} of "
                 f"{cov['pipeline_cells']} sized pipeline cells carry a label")
    lines.append("              by vertical: "
                 + (", ".join(f"{k} {v}" for k, v in cov["by_vertical"].items()) or "none"))
    if cov["rejected_labels"] or cov["duplicate_labels"]:
        lines.append(f"              rejected {cov['rejected_labels']} label(s), "
                     f"{cov['duplicate_labels']} duplicate(s) collapsed")
    lines += _score_lines("PIPELINE    INT_EXTERNAL_FOOTPRINT vs GOLD", res["pipeline_vs_gold"])
    if res.get("benchmark_vs_gold"):
        lines += _score_lines("BENCHMARK   BENCHMARK_OPT15 vs GOLD (same truth, regression reference)",
                              res["benchmark_vs_gold"])
    d = res.get("pipeline_vs_benchmark")
    if d:
        lines.append("REGRESSION  pipeline vs BENCHMARK_OPT15 (NOT ground truth - both lean on the same web answers)")
        lines.append(f"  overlap {d['n_overlap']} cells (pipeline {d['n_pipeline']}, benchmark "
                     f"{d['n_benchmark']}); agree within tolerance {d['n_agree']} "
                     f"({_pct(d['agreement_rate'])}); MAE {_num(d['mae'])}")
        lines.append(f"  pipeline-only {d['pipeline_only']} | benchmark-only {d['benchmark_only']}")
        if d["largest_divergences"]:
            lines.append("  largest divergences: " + "; ".join(
                f"{x['brand']}|{x['country']} {_num(x['pipeline'], 0)} vs {_num(x['benchmark'], 0)}"
                for x in d["largest_divergences"]))
    elif res.get("benchmark_error"):
        lines.append(f"REGRESSION  benchmark unavailable: {res['benchmark_error']}")
    cal = res["calibration"]
    lines.append(f"CALIBRATION : {'ACTIVE (' + cal['method'] + ')' if cal['active'] else 'INERT'} - "
                 f"{cal['reason']}")
    if cov["labelled_cells"] < calibration.MIN_LABELS:
        lines.append("caveat      : small, hotel-heavy gold set - metrics are indicative (see 95% CIs), "
                     "not statistically robust; add filing-backed labels to gold_labels.csv + 14")
    return "\n".join(lines)


# --- I/O + entrypoint -----------------------------------------------------------
def _cursor_fetch(conn) -> Fetch:
    def fetch(sql: str) -> list[Row]:
        cur = conn.cursor()
        try:
            cur.execute(sql)
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        finally:
            cur.close()
    return fetch


def _short_error(exc: Exception) -> str:
    """One-line error summary (Snowflake puts the useful part on the line after 'SQL compilation error:')."""
    return (" ".join(str(exc).split()) or type(exc).__name__)[:200]


def _load_gold(fetch: Fetch, gold_source: str) -> tuple[list[Row], dict[str, Any]]:
    seed = load_gold_csv()
    if gold_source == "csv":
        return seed, {"origin": f"seed CSV {GOLD_CSV.name}", "rows": len(seed)}
    try:
        rows = _lower_keys(fetch(GOLD_SQL))
    except Exception as exc:
        if gold_source == "table":
            raise
        return seed, {"origin": f"seed CSV {GOLD_CSV.name} (fallback)", "rows": len(seed),
                      "reason": f"{GOLD_TABLE} unreadable: {_short_error(exc)}"}
    if not rows and gold_source == "auto":
        return seed, {"origin": f"seed CSV {GOLD_CSV.name} (fallback)", "rows": len(seed),
                      "reason": f"{GOLD_TABLE} is empty"}
    table_keys, seed_keys = {_key(r) for r in rows}, {_key(r) for r in seed}
    return rows, {"origin": GOLD_TABLE, "rows": len(rows), "seed_csv_rows": len(seed),
                  "table_only": len(table_keys - seed_keys),
                  "seed_missing_from_table": len(seed_keys - table_keys)}


def run_eval(connection_name: str | None = None, *, rel_tol: float = REL_TOL,
             abs_tol: float = ABS_TOL, gold_source: str = "auto", fetch: Fetch | None = None,
             print_report: bool = True) -> dict[str, Any]:
    """Score INT_EXTERNAL_FOOTPRINT (and BENCHMARK_OPT15) against GOLD_EVAL_LABELS.

    connection_name : Snowflake connection (else SNOWFLAKE_DEFAULT_CONNECTION_NAME), as in build.
    gold_source     : "auto" (table, falling back to the seed CSV if missing/empty), "table", "csv".
    fetch           : optional ``sql -> list[dict]`` runner (lower-case keys) instead of opening a
                      connection — for tests or a session that already has one.
    Returns the JSON-serialisable result dict; prints the human-readable report when asked.
    """
    if gold_source not in ("auto", "table", "csv"):
        raise ValueError(f"gold_source must be auto|table|csv, got {gold_source!r}")
    conn = None
    if fetch is None:
        from ..io.snowflake_io import get_connection

        conn = get_connection(connection_name)
        fetch = _cursor_fetch(conn)
    try:
        gold_rows, origin = _load_gold(fetch, gold_source)
        external_rows = fetch(EXTERNAL_SQL)
        bench_rows, bench_error = None, None
        try:
            bench_rows = fetch(BENCHMARK_SQL)
        except Exception as exc:  # the benchmark is an optional, droppable snapshot (10)
            bench_error = _short_error(exc)
        grid = _as_int(_lower_keys(fetch(GRID_SQL))[0].get("n"))
    finally:
        if conn is not None:
            conn.close()
    result = evaluate(gold_rows, external_rows, bench_rows, grid_cells=grid,
                      rel_tol=rel_tol, abs_tol=abs_tol)
    result["gold_source"] = origin
    if bench_error:
        result["benchmark_error"] = bench_error
    if print_report:
        print(format_report(result))
    return result
