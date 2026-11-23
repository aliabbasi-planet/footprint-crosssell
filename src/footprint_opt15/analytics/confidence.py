"""Composite CONFIDENCE score — the EVIDENCE-quality number, kept deliberately
separate from capture (win likelihood). Decomposable and renormalised over the
components we actually have; HIGH / MEDIUM / LOW bucketed. Pure (no network/DB).
"""
from __future__ import annotations

from .. import config


def confidence_score(components: dict) -> dict:
    """components: {name: 0..1 or None}. Missing components lower weight_covered,
    never fabricate a value. Returns score + tier + decomposable breakdown."""
    weights = config.CONFIDENCE_WEIGHTS
    present = {k: v for k, v in (components or {}).items() if k in weights and v is not None}
    if not present:
        return {"score": None, "tier": "LOW", "weight_covered": 0.0,
                "components_used": [], "breakdown": {}}
    weight_covered = sum(weights[k] for k in present)
    score = round(sum(weights[k] * present[k] for k in present) / weight_covered, 4)
    if score >= 0.7 and weight_covered >= 0.6:
        tier = "HIGH"
    elif score >= 0.4:
        tier = "MEDIUM"
    else:
        tier = "LOW"
    return {"score": score, "tier": tier, "weight_covered": round(weight_covered, 3),
            "components_used": sorted(present), "breakdown": present}
