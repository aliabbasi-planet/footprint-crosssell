"""Cross-source reconciliation: Google Places count vs the Option-A authoritative
total per brand x country. Places never overrides a filing; missing Option-A means
WITHHELD (not zero, not Google-filled)."""
from __future__ import annotations

from .. import config


def reconcile(places_count, option_a_total, tolerance: float = config.RECONCILE_TOLERANCE) -> dict:
    """Return {status, ratio, note}.

    status:
      OPTION_A_MISSING        -> withhold (no authoritative denominator)
      SOURCE_AGREE            -> Places within tolerance of Option A
      SOURCE_DISAGREEMENT_HIGH-> Places >> Option A (likely concessions / over-tiling)
      SOURCE_DISAGREEMENT_LOW -> Places << Option A (under-coverage / cap hit)
    """
    if option_a_total is None or option_a_total <= 0:
        return {
            "status": "OPTION_A_MISSING",
            "ratio": None,
            "note": "No Option-A total; cell WITHHELD (Places is not a sizing source).",
        }
    ratio = (places_count or 0) / option_a_total
    if ratio > 1 + tolerance:
        status = "SOURCE_DISAGREEMENT_HIGH"
        note = "Places exceeds the filing; check concessions/airport double-counting or over-tiling."
    elif ratio < 1 - tolerance:
        status = "SOURCE_DISAGREEMENT_LOW"
        note = "Places below the filing; expected (presence sample / ~60-result cap), used as a lower bound."
    else:
        status = "SOURCE_AGREE"
        note = "Places corroborates the Option-A total within tolerance."
    return {"status": status, "ratio": round(ratio, 4), "note": note}
