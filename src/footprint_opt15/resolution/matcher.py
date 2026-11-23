"""Brand matching: confirm a discovered place belongs to the requested enterprise
brand, directly (alias / fuzzy) or via a known operator/franchisee.

Design: discovery is enterprise-seeded, so each job already names the brand we are
locating (e.g. "Starbucks in Turkey"). The matcher's job is therefore to CONFIRM a
place against that brand and return an explainable score + method, not to guess the
brand from scratch. An open-ended `resolve` is also provided for unseeded use.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field

from . import normalize


def jaro(s1: str, s2: str) -> float:
    if s1 == s2:
        return 1.0 if s1 else 0.0
    len1, len2 = len(s1), len(s2)
    if len1 == 0 or len2 == 0:
        return 0.0
    match_dist = max(max(len1, len2) // 2 - 1, 0)
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    for i in range(len1):
        start = max(0, i - match_dist)
        end = min(i + match_dist + 1, len2)
        for j in range(start, end):
            if s2_matches[j] or s1[i] != s2[j]:
                continue
            s1_matches[i] = s2_matches[j] = True
            matches += 1
            break
    if matches == 0:
        return 0.0
    transpositions = 0
    k = 0
    for i in range(len1):
        if not s1_matches[i]:
            continue
        while not s2_matches[k]:
            k += 1
        if s1[i] != s2[k]:
            transpositions += 1
        k += 1
    transpositions //= 2
    return (
        matches / len1 + matches / len2 + (matches - transpositions) / matches
    ) / 3


def jaro_winkler(s1: str, s2: str, prefix_weight: float = 0.1) -> float:
    base = jaro(s1, s2)
    prefix = 0
    for a, b in zip(s1, s2):
        if a != b:
            break
        prefix += 1
        if prefix == 4:
            break
    return base + prefix * prefix_weight * (1 - base)


def _merchant_key(label: str) -> str:
    return normalize.normalize_name(label, drop_legal=False)


def _merchant_overlap(a_norm: str, b_norm: str) -> bool:
    """Loose bridge across label variants, e.g. 'burger king' <-> 'burger king king foods'."""
    if not a_norm or not b_norm:
        return False
    return a_norm == b_norm or a_norm in b_norm or b_norm in a_norm


@dataclass
class MatchResult:
    score: float
    method: str  # alias_substring | fuzzy_jaro_winkler | operator_map | no_match


@dataclass
class BrandMatcher:
    # merchant_key -> set of normalized alias substrings
    aliases: dict[str, set[str]] = field(default_factory=dict)
    # merchant_key -> list of (operator_name_norm, country_canonical or 'GLOBAL')
    operators: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    threshold: float = 0.85

    # --- loaders ------------------------------------------------------------
    @classmethod
    def from_seeds(
        cls,
        poc_target_path=None,
        operator_map_path=None,
        threshold: float = 0.85,
    ) -> "BrandMatcher":
        from .. import config  # local import keeps config optional for unit tests

        poc_target_path = poc_target_path or config.POC_TARGET_MERCHANTS
        operator_map_path = operator_map_path or config.EXT_OPERATOR_MAP
        aliases: dict[str, set[str]] = {}
        operators: dict[str, list[tuple[str, str]]] = {}

        with open(poc_target_path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                merchant = row["merchant"].strip()
                key = _merchant_key(merchant)
                bucket = aliases.setdefault(key, set())
                bucket.add(normalize.normalize_name(merchant, drop_legal=False))
                pattern = (row.get("match_pattern") or "").strip().strip("%")
                if pattern:
                    bucket.add(normalize.normalize_name(pattern, drop_legal=False))

        with open(operator_map_path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                key = _merchant_key(row["merchant"].strip())
                operator = normalize.normalize_name(row.get("operator_name") or "")
                country = normalize.normalize_country(row.get("country") or "")
                if operator:
                    operators.setdefault(key, []).append((operator, country or "GLOBAL"))
        return cls(aliases=aliases, operators=operators, threshold=threshold)

    # --- matching -----------------------------------------------------------
    def _aliases_for(self, merchant: str) -> set[str]:
        key = _merchant_key(merchant)
        found: set[str] = set(self.aliases.get(key, set()))
        for other_key, vals in self.aliases.items():
            if _merchant_overlap(key, other_key):
                found |= vals
        found.add(normalize.normalize_name(merchant, drop_legal=False))
        return {a for a in found if a}

    def _operators_for(self, merchant: str) -> list[tuple[str, str]]:
        key = _merchant_key(merchant)
        out: list[tuple[str, str]] = []
        for other_key, vals in self.operators.items():
            if _merchant_overlap(key, other_key):
                out.extend(vals)
        return out

    def match(self, name: str, merchant: str, country: str | None = None) -> MatchResult:
        """Confidence that `name` is `merchant` (optionally via an operator in `country`)."""
        name_norm = normalize.normalize_name(name)
        if not name_norm:
            return MatchResult(0.0, "no_match")

        aliases = self._aliases_for(merchant)
        # 1) direct alias substring -> exact brand hit
        for alias in aliases:
            if alias and alias in name_norm:
                return MatchResult(1.0, "alias_substring")

        # 2) fuzzy against each alias (handles spelling / local variants)
        best = 0.0
        for alias in aliases:
            best = max(best, jaro_winkler(name_norm, alias))
        if best >= self.threshold:
            return MatchResult(round(best, 4), "fuzzy_jaro_winkler")

        # 3) operator / franchisee crosswalk (name trades as the operator)
        country_norm = normalize.normalize_country(country or "")
        for operator_norm, op_country in self._operators_for(merchant):
            if operator_norm and operator_norm in name_norm:
                if op_country in ("GLOBAL", "", country_norm):
                    return MatchResult(0.9, "operator_map")

        return MatchResult(round(best, 4), "no_match")
