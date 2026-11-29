"""Confidence calibration scaffold (Platt + isotonic) — INERT until the gold set is big enough.

Maps the transparent, rule-based raw ``confidence_score`` (0-1, built in 09 from source tier +
corroboration agreement + abstain down-weight) onto an EMPIRICAL probability that the cell's
external count is right within the eval tolerance, learned from GOLD_EVAL_LABELS outcomes.

Activation threshold — deliberately conservative, and counted on *scoreable pairs*: gold-labelled
cells the pipeline sized AND that carry a raw confidence_score (a label on a cell the pipeline
never sized carries no calibration signal, so raw GOLD_EVAL_LABELS row counts are not enough):

* ``MIN_LABELS = 100``          pairs before ANY fit; below ~100 binary outcomes even the
                                2-parameter Platt slope is mostly noise.
* ``MIN_PER_CLASS = 15``        at least this many correct AND incorrect outcomes; a one-sided
                                sample cannot be calibrated.
* ``ISOTONIC_MIN_LABELS = 250`` isotonic regression is non-parametric (one free level per block)
                                and overfits small samples; below this only Platt is fitted.

Below the gate ``fit_calibrator`` returns an inert :class:`Calibrator` whose ``predict`` is the
identity, so callers can wire it in now with zero behavioural change. scipy/numpy are imported
lazily — they are not base dependencies (``pip install scipy``); sklearn is not used.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

MIN_LABELS = 100
MIN_PER_CLASS = 15
ISOTONIC_MIN_LABELS = 250


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def brier(probs: Sequence[float], outcomes: Sequence[int]) -> float:
    """Mean squared error between predicted probabilities and 0/1 outcomes (lower is better)."""
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / len(outcomes)


@dataclass
class Calibrator:
    """Raw confidence_score -> calibrated P(correct within tolerance). Identity while inert."""

    method: str = "identity"            # identity | platt | isotonic
    active: bool = False
    reason: str = ""
    n_pairs: int = 0
    n_correct: int = 0
    n_wrong: int = 0
    params: dict[str, Any] = field(default_factory=dict)
    brier_raw: float | None = None          # in-sample, raw score used as a probability
    brier_calibrated: float | None = None   # in-sample, after calibration

    def predict(self, score: float) -> float:
        if not self.active:
            return float(score)
        if self.method == "platt":
            return _sigmoid(self.params["a"] * float(score) + self.params["b"])
        import numpy as np  # isotonic: piecewise-linear through the fitted knots, clamped at ends

        return float(np.interp(float(score), self.params["x"], self.params["y"]))

    def predict_many(self, scores: Iterable[float]) -> list[float]:
        return [self.predict(s) for s in scores]

    def summary(self) -> dict[str, Any]:
        return {
            "method": self.method, "active": self.active, "reason": self.reason,
            "n_pairs": self.n_pairs, "n_correct": self.n_correct, "n_wrong": self.n_wrong,
            "thresholds": {"min_labels": MIN_LABELS, "min_per_class": MIN_PER_CLASS,
                           "isotonic_min_labels": ISOTONIC_MIN_LABELS},
            "params": self.params, "brier_raw": self.brier_raw,
            "brier_calibrated": self.brier_calibrated,
        }


def gate(n_pairs: int, n_correct: int, n_wrong: int) -> tuple[bool, str]:
    """Is there enough labelled evidence to fit anything? -> (ok, human-readable reason)."""
    if n_pairs < MIN_LABELS:
        return False, f"{n_pairs} scoreable labelled pairs < {MIN_LABELS} required"
    if min(n_correct, n_wrong) < MIN_PER_CLASS:
        return False, (f"need >= {MIN_PER_CLASS} correct and >= {MIN_PER_CLASS} wrong outcomes "
                       f"(have {n_correct} / {n_wrong})")
    return True, "threshold met"


def fit_platt(scores: Sequence[float], outcomes: Sequence[int]) -> tuple[float, float]:
    """Platt scaling: P = sigmoid(a * score + b), fitted by max likelihood (scipy BFGS).

    Uses Platt's smoothed targets ((N+ + 1)/(N+ + 2), 1/(N- + 2)) so a small sample cannot
    push the map to hard 0/1 probabilities.
    """
    import numpy as np
    from scipy.optimize import minimize
    from scipy.special import expit

    s = np.asarray(scores, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    n_pos = float(y.sum())
    n_neg = float(len(y) - n_pos)
    t = np.where(y > 0, (n_pos + 1) / (n_pos + 2), 1 / (n_neg + 2))

    def nll(w):  # -sum[t log p + (1-t) log(1-p)] == sum[log(1 + e^z) - t z], z = a s + b
        z = w[0] * s + w[1]
        return float(np.sum(np.logaddexp(0.0, z) - t * z))

    def grad(w):
        r = expit(w[0] * s + w[1]) - t
        return np.array([float(np.sum(r * s)), float(np.sum(r))])

    res = minimize(nll, np.array([0.0, math.log((n_pos + 1) / (n_neg + 1))]), jac=grad,
                   method="BFGS")
    return float(res.x[0]), float(res.x[1])


def fit_isotonic(scores: Sequence[float], outcomes: Sequence[int]) -> tuple[list[float], list[float]]:
    """Monotone (non-decreasing) step map via scipy.optimize.isotonic_regression.

    Tied scores are pooled first (mean outcome, weight = count) so the knots are unique.
    Returns (knot scores, calibrated probabilities) for piecewise-linear prediction.
    """
    import numpy as np
    from scipy.optimize import isotonic_regression

    s = np.asarray(scores, dtype=float)
    y = np.asarray(outcomes, dtype=float)
    knots, inverse, counts = np.unique(s, return_inverse=True, return_counts=True)
    means = np.bincount(inverse, weights=y) / counts
    res = isotonic_regression(means, weights=counts.astype(float), increasing=True)
    return [float(v) for v in knots], [float(v) for v in res.x]


def fit_calibrator(scores: Iterable[float | None], outcomes: Iterable[bool | int], *,
                   method: str = "auto") -> Calibrator:
    """Fit a calibrator on (raw score, correct?) pairs — or return an inert one below the gate.

    method: "auto" (isotonic at >= ISOTONIC_MIN_LABELS pairs, else Platt), "platt" or "isotonic".
    """
    pairs = [(float(s), 1 if o else 0) for s, o in zip(scores, outcomes)
             if s is not None and not math.isnan(float(s))]
    n = len(pairs)
    n_ok = sum(y for _, y in pairs)
    counts = {"n_pairs": n, "n_correct": n_ok, "n_wrong": n - n_ok}
    ok, why = gate(n, n_ok, n - n_ok)
    if not ok:
        return Calibrator(reason=why, **counts)
    try:
        import numpy  # noqa: F401
        import scipy.optimize  # noqa: F401
    except ImportError:
        return Calibrator(reason="threshold met but scipy is not installed (pip install scipy)",
                          **counts)
    if method == "auto":
        method = "isotonic" if n >= ISOTONIC_MIN_LABELS else "platt"
    if method == "isotonic" and n < ISOTONIC_MIN_LABELS:
        return Calibrator(reason=f"isotonic needs >= {ISOTONIC_MIN_LABELS} pairs (have {n})",
                          **counts)
    s = [p for p, _ in pairs]
    y = [o for _, o in pairs]
    if method == "platt":
        a, b = fit_platt(s, y)
        params: dict[str, Any] = {"a": a, "b": b}
    elif method == "isotonic":
        x, fx = fit_isotonic(s, y)
        params = {"x": x, "y": fx}
    else:
        raise ValueError(f"method must be auto|platt|isotonic, got {method!r}")
    cal = Calibrator(method=method, active=True, reason=f"{method} fitted on {n} pairs",
                     params=params, **counts)
    cal.brier_raw = brier(s, y)
    cal.brier_calibrated = brier(cal.predict_many(s), y)
    return cal
