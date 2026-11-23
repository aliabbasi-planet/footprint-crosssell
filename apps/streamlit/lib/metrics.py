"""Streamlit-free calculations and formatting shared by the app and its tests.

Contract footprint-v2.0: never sum across scenario_id, snapshot_id or
policy_version; keep one row per economic opportunity; unknown values stay None
and render as an explicit status, never as zero.
"""
from __future__ import annotations

import io
import json
import math
import re
from typing import Any, Callable, Iterable, Mapping, Sequence

import pandas as pd

EUR = "\u20ac"
QUALIFIED_SCENARIO = "qualified_v1"
# Display label -> legacy scenario id. Illustrative only: not a forecast, floor or minimum.
ILLUSTRATIVE_SCENARIOS = {
    "10% capture": "legacy_v0_capture_10",
    "25% capture": "legacy_v0_capture_25",
    "100% capture (ceiling)": "legacy_v0_capture_100",
}
CAPTURE_FRACTIONS = {
    "legacy_v0_capture_10": 0.10,
    "legacy_v0_capture_25": 0.25,
    "legacy_v0_capture_100": 1.00,
}
SUMMARY_ILLUSTRATIVE_COLUMNS = {
    "legacy_v0_capture_10": "illustrative_legacy_value_10pct_eur",
    "legacy_v0_capture_25": "illustrative_legacy_value_25pct_eur",
    "legacy_v0_capture_100": "illustrative_legacy_value_100pct_eur",
}
NO_SUPPORTED_TOTAL = "No supported total yet"
NOT_AVAILABLE = "Not available"
FIGURE_WITHHELD = "[figure withheld]"
FORMULAS = {
    "APPROVED_POLICY": (
        "annual run-rate = eligible additional site-products x comparable annual net revenue "
        "per site-product x approved capture fraction; qualifies only when every mandatory gate passes"
    ),
    "LEGACY_ILLUSTRATIVE": (
        "illustrative value = (published external units - payment points) x legacy revenue per "
        "reporting UID x fixed capture fraction; not a forecast, floor or minimum"
    ),
}
_FIGURE_RE = re.compile(r"(?:[\u20ac$\u00a3]\s?)?\d[\d,.]*(?:\s?(?:%|bn\b|[kKmMbB]\b|EUR\b))?")
_QUANTITY_WORD_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
    r"trillion|dozen|half|quarter|percent|percentage|euros?|dollars?|pounds?)\b", re.I,
)


def is_missing(value: Any) -> bool:
    """True for None/NaN/NaT. A known zero is not missing."""
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def null_safe_sum(values: Iterable[Any]) -> float | None:
    """Sum that stays None when every input is unknown (pandas min_count=1)."""
    numbers = pd.to_numeric(pd.Series(list(values), dtype="object"), errors="coerce")
    total = numbers.sum(min_count=1)
    return None if pd.isna(total) else float(total)


def fmt_eur(value: Any, missing: str = NOT_AVAILABLE) -> str:
    if is_missing(value):
        return missing
    try:
        return f"{EUR}{float(value):,.0f}"
    except (TypeError, ValueError):
        return missing


def fmt_count(value: Any, missing: str = NOT_AVAILABLE) -> str:
    if is_missing(value):
        return missing
    try:
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return missing


def fmt_eur_compact(value: Any, missing: str = NOT_AVAILABLE) -> str:
    """Compact EUR for large headline figures: EUR7.19B, EUR838.58M, EUR12.3K."""
    if is_missing(value):
        return missing
    try:
        number = float(value)
    except (TypeError, ValueError):
        return missing
    sign = "-" if number < 0 else ""
    number = abs(number)
    for threshold, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if number >= threshold:
            return f"{sign}{EUR}{number / threshold:,.2f}{suffix}"
    return f"{sign}{EUR}{number:,.0f}"


def fmt_pct(value: Any, missing: str = NOT_AVAILABLE, digits: int = 3) -> str:
    if is_missing(value):
        return missing
    try:
        return f"{float(value):.{digits}f}%"
    except (TypeError, ValueError):
        return missing


def coverage_text(pct: Any, status: Any) -> str:
    """Only an explicitly supported reviewed set metric may render as coverage."""
    if is_missing(status):
        return NOT_AVAILABLE
    if is_missing(pct):
        return str(status)
    if str(status) != "SUPPORTED_COMPLETE_LIST_REVIEWED":
        return str(status)
    try:
        value = float(pct)
        return f"{value:.1f}% ({status})" if 0 <= value <= 100 else "Not comparable (invalid coverage)"
    except (TypeError, ValueError):
        return str(status)


def observed_list_coverage_text(pct: Any, count: Any, admissibility: Any) -> str:
    """Reliable observed-list coverage: a subset ratio over the countries a source
    names. The country count and admissibility travel with it so a sparse secondary
    list is never read as complete brand coverage."""
    if is_missing(count):
        return NOT_AVAILABLE
    try:
        listed = int(round(float(count)))
    except (TypeError, ValueError):
        return NOT_AVAILABLE
    if listed <= 0:
        return "No source country list"
    adm = "unknown basis" if is_missing(admissibility) else str(admissibility).lower().replace("_", " ")
    if is_missing(pct):
        return f"{listed} listed ({adm})"
    try:
        value = float(pct)
    except (TypeError, ValueError):
        return f"{listed} listed ({adm})"
    value = max(0.0, min(100.0, value))
    return f"{value:.1f}% of {listed} listed ({adm})"


def blended_rate(revenue: Iterable[Any], points: Iterable[Any]) -> float | None:
    """Portfolio realised revenue per active payment point = total revenue / total
    active points. None when either total is unknown or there are no points."""
    total_revenue = null_safe_sum(revenue)
    total_points = null_safe_sum(points)
    if total_revenue is None or total_points is None or total_points <= 0:
        return None
    return total_revenue / total_points


def expansion_band(
    rate_per_active_point: Any, rate_per_reporting_uid: Any, points: Any, capture: Any
) -> dict[str, float] | None:
    """Transparent planning band for adding comparable PAYMENT POINTS (never
    stores). Each bound is a realised per-point rate x an explicit point count x an
    explicit capture fraction - no fabricated denominator, no forecast interval.
    The low bound uses the per-active-point rate (every added point behaves like the
    average active point, dormant ones included); the high bound uses the
    per-reporting-UID rate (every added point generates revenue)."""
    try:
        pts = float(points)
        cap = float(capture)
    except (TypeError, ValueError):
        return None
    if pts < 0 or not 0.0 <= cap <= 1.0:
        return None
    values = [float(rate) * pts * cap for rate in (rate_per_active_point, rate_per_reporting_uid)
              if not is_missing(rate)]
    if not values:
        return None
    return {"low": min(values), "high": max(values), "points": pts, "capture": cap}


def _series(frame: pd.DataFrame, name: str) -> Iterable[Any]:
    """A column if present, else empty - keeps the economics helpers DataFrame-safe."""
    return frame[name] if name in getattr(frame, "columns", []) else []


def portfolio_economics(summary: pd.DataFrame) -> dict[str, Any]:
    """Observed portfolio totals from MART_STEERING_SUMMARY: processed volume (GMV)
    and Planet fee revenue (TTM and lifetime), transactions and active payment
    points, plus the blended take rate (total fee / total GMV - a real ratio, not
    an assumption). Any total stays None when every input is unknown; EUR figures
    remain unreconciled/assumed-EUR."""
    gmv_ttm = null_safe_sum(_series(summary, "observed_gmv_ttm_eur"))
    fee_ttm = null_safe_sum(_series(summary, "observed_revenue_ttm_eur"))
    gmv_life = null_safe_sum(_series(summary, "observed_gmv_lifetime_eur"))
    fee_life = null_safe_sum(_series(summary, "observed_fee_lifetime_eur"))
    take = (100.0 * fee_ttm / gmv_ttm) if (gmv_ttm not in (None, 0) and fee_ttm is not None) else None
    return {
        "gmv_ttm": gmv_ttm,
        "fee_ttm": fee_ttm,
        "gmv_lifetime": gmv_life,
        "fee_lifetime": fee_life,
        "transactions_ttm": null_safe_sum(_series(summary, "observed_transactions_ttm")),
        "active_payment_points": null_safe_sum(_series(summary, "active_payment_points")),
        "blended_take_rate_pct": take,
    }


def gmv_fee_plan(added_points: Any, gmv_per_point: Any, take_rate_pct: Any, capture: Any) -> dict[str, Any] | None:
    """Size adding comparable PAYMENT POINTS (never stores) in GMV -> fee terms.
    Every element is explicit: added points (user), observed GMV per active point,
    observed take rate, and a user capture fraction.
        added_gmv = added_points x gmv_per_point x capture
        added_fee = added_gmv x take_rate
    No fabricated denominator and no forecast interval. added_fee is None when the
    take rate is unknown, so fee is never implied without its ratio."""
    try:
        pts = float(added_points)
        cap = float(capture)
    except (TypeError, ValueError):
        return None
    if pts < 0 or not 0.0 <= cap <= 1.0 or is_missing(gmv_per_point):
        return None
    try:
        per_point = float(gmv_per_point)
    except (TypeError, ValueError):
        return None
    added_gmv = per_point * pts * cap
    added_fee = None
    if not is_missing(take_rate_pct):
        try:
            added_fee = added_gmv * float(take_rate_pct) / 100.0
        except (TypeError, ValueError):
            added_fee = None
    return {
        "added_points": pts,
        "capture": cap,
        "gmv_per_point": per_point,
        "added_gmv": added_gmv,
        "take_rate_pct": None if is_missing(take_rate_pct) else float(take_rate_pct),
        "added_fee": added_fee,
    }


def withhold_figures(text: str | None) -> str:
    """Mask every quantity in unvalidated prose; figures come only from result rows."""
    if _QUANTITY_WORD_RE.search(text or ""):
        return "Unvalidated quantity-bearing narrative withheld. Use the checked result tables and evidence gates."
    return _FIGURE_RE.sub(FIGURE_WITHHELD, text or "")


def parse_json_dict(text: Any) -> dict[str, Any] | None:
    """Safely parse a JSON object string such as a candidate mart's explainability
    column. Returns None for a missing value or anything that is not a JSON object,
    and never raises - the caller falls back to the raw text."""
    if is_missing(text):
        return None
    if isinstance(text, Mapping):
        return dict(text)
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def apply_filters(
    frame: pd.DataFrame, filters: Mapping[str, Sequence[str]]
) -> tuple[pd.DataFrame, list[str]]:
    """Apply non-empty dimension filters; return the dimensions this frame cannot honour."""
    out, unapplied = frame, []
    for dimension, values in filters.items():
        if not values:
            continue
        if dimension not in out.columns:
            unapplied.append(dimension)
            continue
        out = out[out[dimension].isin(list(values))]
    return out.reset_index(drop=True), unapplied


def scenario_view(
    ledger: pd.DataFrame, scenario_id: str, filters: Mapping[str, Sequence[str]]
) -> tuple[pd.DataFrame, int]:
    """One scenario of one snapshot/policy, filtered, one row per economic opportunity."""
    rows = ledger[ledger["scenario_id"] == scenario_id]
    if len(rows[["snapshot_id", "policy_version"]].drop_duplicates()) > 1:
        raise ValueError("Ledger rows span several snapshots or policies; refusing to combine them.")
    rows, _ = apply_filters(rows, filters)
    duplicates = int(rows.duplicated("economic_opportunity_id").sum())
    if rows.drop_duplicates().duplicated("economic_opportunity_id").any():
        raise ValueError("Conflicting duplicate ledger opportunities; refusing an arbitrary total.")
    return rows.drop_duplicates("economic_opportunity_id").reset_index(drop=True), duplicates


def _scope(rows: pd.DataFrame) -> list[str]:
    return sorted(set(rows["merchant"].astype(str) + " \u00b7 " + rows["country"].astype(str)))


def scenario_headline(view: pd.DataFrame, scenario_id: str) -> dict[str, Any]:
    """Headline of a single-scenario view. Qualified sums only QUALIFIED rows."""
    if scenario_id == QUALIFIED_SCENARIO:
        counted = view[view["qualification_status"] == "QUALIFIED"]
        annual = null_safe_sum(counted["annual_run_rate_value_eur"])
        if annual is None:
            status = "NO_SUPPORTED_TOTAL_YET"
        elif len(counted) < len(view):
            status = "QUALIFIED_PARTIAL"
        else:
            status = "QUALIFIED_ALL_IN_VIEW"
    else:
        counted = view[view["annual_run_rate_value_eur"].notna()]
        annual = null_safe_sum(counted["annual_run_rate_value_eur"])
        status = "NOT_COMPUTABLE" if annual is None else "ILLUSTRATIVE_LEGACY_UNVALIDATED"
    return {
        "annual": annual,
        "first_year": null_safe_sum(counted["first_year_value_eur"]),
        "status": status,
        "counted": len(counted),
        "total": len(view),
        "included": _scope(counted),
        "excluded": _scope(view.drop(counted.index)),
    }


def summary_headline(summary: pd.DataFrame) -> dict[str, Any]:
    """Qualified merchant-level figures from MART_STEERING_SUMMARY (never a floor)."""
    qualified = summary["qualified_status"].isin({"QUALIFIED_PARTIAL", "QUALIFIED_ALL_LEDGER_OPPORTUNITIES"})
    has_value = qualified & summary["qualified_annual_value_eur"].notna()
    annual = null_safe_sum(summary.loc[qualified, "qualified_annual_value_eur"])
    if annual is None:
        status = "NO_SUPPORTED_TOTAL_YET"
    elif summary["qualified_status"].eq("QUALIFIED_ALL_LEDGER_OPPORTUNITIES").all():
        status = "QUALIFIED_ALL_MERCHANTS_IN_VIEW"
    else:
        status = "QUALIFIED_PARTIAL"
    return {
        "annual": annual,
        "first_year": null_safe_sum(summary.loc[qualified, "qualified_first_year_value_eur"]),
        "status": status,
        "included": sorted(summary.loc[has_value, "merchant"].astype(str)),
        "excluded": sorted(summary.loc[~has_value, "merchant"].astype(str)),
    }


def explain_row(row: Mapping[str, Any]) -> pd.DataFrame:
    """Deterministic 'How calculated' lines for one ledger row (no LLM, no recall)."""

    def text(key: str, kind: str = "text") -> str:
        value = row.get(key)
        if kind == "eur":
            return fmt_eur(value)
        if kind == "count":
            return fmt_count(value)
        return NOT_AVAILABLE if is_missing(value) else str(value)

    lines = [
        ("Formula", FORMULAS.get(text("scenario_kind"), "Unknown scenario kind")),
        ("Additional units", f"{text('additional_units', 'count')} ({text('units_basis')})"),
        ("Benchmark per unit", f"{text('benchmark_per_unit_eur', 'eur')} ({text('benchmark_basis')})"),
        ("Capture fraction", f"{text('capture_fraction')} ({text('capture_basis')})"),
        ("Annual value", f"{text('annual_run_rate_value_eur', 'eur')} ({text('value_status')})"),
        ("First-year value", f"{text('first_year_value_eur', 'eur')} ({text('first_year_status')})"),
        ("Qualification", f"{text('qualification_status')}; withheld: {text('withheld_reasons')}"),
        ("Currency", text("currency_status")),
        ("Source", f"{text('source_url')} as of {text('source_as_of_period')} ({text('source_admissibility')})"),
    ]
    lines += [
        (f"Gate {key.removeprefix('gate_')}", text(key))
        for key in sorted(str(k) for k in row)
        if key.startswith("gate_")
    ]
    lines += [
        ("Snapshot / policy / scenario", f"{text('snapshot_id')} / {text('policy_version')} / {text('scenario_id')}"),
        ("Ledger row ID", text("ledger_row_id")),
    ]
    return pd.DataFrame(lines, columns=["Component", "Value"])


def export_csv(frame: pd.DataFrame, context: Mapping[str, Any]) -> bytes:
    """CSV led by '# key: value' lines so an export never loses its snapshot/scenario/filter scope."""
    buffer = io.StringIO()
    for key, value in context.items():
        buffer.write(f"# {key}: {' '.join(str(value).split())}\n")
    def safe_cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    frame.map(safe_cell).to_csv(buffer, index=False)
    return buffer.getvalue().encode("utf-8")


def _same_value(left: Any, right: Any) -> bool:
    if is_missing(left) or is_missing(right):
        return is_missing(left) and is_missing(right)
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    try:
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=0.005)
    except (TypeError, ValueError):
        pass
    try:
        return pd.Timestamp(left) == pd.Timestamp(right)
    except (TypeError, ValueError):
        return str(left) == str(right)


def card_validator(sources: Sequence[pd.DataFrame]) -> Callable[[Any, Any], bool]:
    """Re-derive agent result cards from the dashboard's own pinned frames.

    A card is confirmed only when its entire row multiset equals the selected
    source-frame projection. Subsets, duplicate rows, aggregates, renamed columns
    and empty results are not proof of a complete result and are never confirmed.
    """

    def validate(card: Any, context: Any) -> bool:
        names = [str(name).lower() for name in card.columns]
        rows = list(card.rows)
        if getattr(card, "truncated", False) or getattr(card, "row_count", len(rows)) != len(rows):
            return False
        if not rows or len(set(names)) != len(names) or any(len(row) != len(names) for row in rows):
            return False
        for frame in sources:
            if frame.empty or not set(names) <= set(frame.columns):
                continue
            scoped = frame
            if "scenario_id" in scoped.columns:
                scoped = scoped[scoped["scenario_id"] == context.scenario_id]
            scoped, unapplied = apply_filters(scoped, {key: list(values) for key, values in context.filters.items()})
            if unapplied:
                continue
            candidates = scoped[names].to_numpy(dtype=object).tolist()
            if len(rows) != len(candidates):
                continue
            unmatched = list(candidates)
            for row in rows:
                match = next((index for index, candidate in enumerate(unmatched)
                              if all(_same_value(a, b) for a, b in zip(row, candidate))), None)
                if match is None:
                    break
                unmatched.pop(match)
            else:
                return True
        return False

    return validate
