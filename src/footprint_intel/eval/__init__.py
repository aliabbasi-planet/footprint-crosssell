"""Eval lane of the footprint blackboard: score external footprint against a gold set.

``run_eval()`` is the single entrypoint (wired to ``python -m footprint_intel eval`` by the
orchestration step). Gold labels live in GOLD_EVAL_LABELS (sql/footprint_intel/14_gold_eval.sql),
seeded from ``gold_labels.csv`` in this package; ``calibration`` stays inert until the gold set
is large enough to fit anything honestly.
"""
from __future__ import annotations

from .harness import evaluate, format_report, run_eval

__all__ = ["evaluate", "format_report", "run_eval"]
