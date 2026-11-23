"""Accuracy harness for lead-gen enrichment.

Compares grounded field values against a small hand-labeled seed to measure:
  * precision — of the fields we DID ground, how many are correct?
  * coverage  — of the labeled fields, how many got any grounded value?

Labels are ground truth for evaluation ONLY; they are never a sizing input and
never fill production values. Pure logic; the CSV loader is a thin convenience.
"""
from __future__ import annotations

import csv
from pathlib import Path

DEFAULT_LABELS = Path(__file__).with_name("eval_labels.csv")


def load_labels(path=None) -> list[dict]:
    """Load (brand_key, field, expected) label rows. expected = substring to find."""
    path = path or DEFAULT_LABELS
    out: list[dict] = []
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            brand_key = (row.get("brand_key") or "").strip().upper()
            field = (row.get("field") or "").strip()
            expected = (row.get("expected") or "").strip()
            if brand_key and field and expected:
                out.append({"brand_key": brand_key, "field": field, "expected": expected})
    return out


def _value(record: dict, field: str):
    return ((record.get("fields") or {}).get(field) or {}).get("value")


def evaluate(records_by_key: dict, labels: list[dict]) -> dict:
    """records_by_key: {brand_key: typed_record}. Returns precision/coverage + misses."""
    checked = matched = wrong = withheld = 0
    misses: list[dict] = []
    for label in labels:
        record = records_by_key.get(label["brand_key"])
        if record is None:
            continue
        checked += 1
        value = _value(record, label["field"])
        if value is None:
            withheld += 1
            misses.append({**label, "got": None, "result": "WITHHELD"})
        elif label["expected"].lower() in str(value).lower():
            matched += 1
        else:
            wrong += 1
            misses.append({**label, "got": value, "result": "WRONG"})
    grounded = matched + wrong
    return {
        "checked": checked,
        "matched": matched,
        "grounded_but_wrong": wrong,
        "withheld": withheld,
        "precision": round(matched / grounded, 3) if grounded else None,
        "coverage": round(grounded / checked, 3) if checked else None,
        "misses": misses,
    }
