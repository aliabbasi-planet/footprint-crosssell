"""Eval lane: score the external footprint against a hand-labelled gold set.

``run_eval()`` is the single entrypoint. Gold labels live in the GOLD_EVAL_LABELS
seed (transform/seeds/gold_eval_labels.csv), mirrored by ``gold_labels.csv`` in
this package; ``calibration`` stays inert until the gold set is large enough to
fit anything honestly.
"""
from __future__ import annotations

from .harness import evaluate, format_report, run_eval

__all__ = ["evaluate", "format_report", "run_eval"]
