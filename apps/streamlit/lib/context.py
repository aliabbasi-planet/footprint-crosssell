"""Per-session UI state: filter keys, scenario choice and chat history.

Reset filters touches filter keys only; clear chat touches chat keys only. A
change of snapshot, scenario, policy or filters invalidates the chat history
explicitly so answers from different scopes are never mixed.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping, MutableMapping, Sequence

from lib.metrics import ILLUSTRATIVE_SCENARIOS, QUALIFIED_SCENARIO

FILTER_KEYS = {"merchant": "flt_merchant", "country": "flt_country", "region": "flt_region"}
ILLUSTRATIVE_KEY = "flt_illustrative"
CAPTURE_KEY = "flt_capture"
DEFAULT_CAPTURE = "25% capture"
RESETTABLE_KEYS = (*FILTER_KEYS.values(), ILLUSTRATIVE_KEY, CAPTURE_KEY)
CHAT_MESSAGES = "chat_messages"
CHAT_TURNS = "chat_turns"
CHAT_FINGERPRINT = "chat_context_fp"


def reset_filters(state: MutableMapping[str, Any]) -> None:
    for key in RESETTABLE_KEYS:
        if key in state:
            del state[key]


def clear_chat(state: MutableMapping[str, Any]) -> None:
    state[CHAT_MESSAGES] = []
    state[CHAT_TURNS] = []


def ensure_chat(state: MutableMapping[str, Any]) -> None:
    for key in (CHAT_MESSAGES, CHAT_TURNS):
        if key not in state:
            state[key] = []


def current_filters(state: Mapping[str, Any]) -> dict[str, list[str]]:
    return {dimension: list(state.get(key) or []) for dimension, key in FILTER_KEYS.items()}


def active_scenario(state: Mapping[str, Any]) -> str:
    if not state.get(ILLUSTRATIVE_KEY):
        return QUALIFIED_SCENARIO
    label = state.get(CAPTURE_KEY) or DEFAULT_CAPTURE
    return ILLUSTRATIVE_SCENARIOS.get(label, ILLUSTRATIVE_SCENARIOS[DEFAULT_CAPTURE])


def fingerprint(
    snapshot_id: Any, scenario_id: Any, policy_id: Any, filters: Mapping[str, Sequence[str]]
) -> str:
    canonical = json.dumps(
        {
            "snapshot": snapshot_id,
            "scenario": scenario_id,
            "policy": policy_id,
            "filters": {key: sorted(map(str, values)) for key, values in sorted(filters.items()) if values},
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def sync_chat_context(state: MutableMapping[str, Any], current: str) -> bool:
    """Record the context fingerprint; clear chat and return True when it changed."""
    previous = state.get(CHAT_FINGERPRINT)
    state[CHAT_FINGERPRINT] = current
    if previous is not None and previous != current and (state.get(CHAT_MESSAGES) or state.get(CHAT_TURNS)):
        clear_chat(state)
        return True
    return False


def describe(
    snapshot_id: Any, scenario_id: Any, policy_id: Any, filters: Mapping[str, Sequence[str]]
) -> str:
    parts = [f"snapshot {snapshot_id}", f"policy {policy_id}", f"scenario {scenario_id}"]
    parts += [f"{dimension}: {', '.join(values) if values else 'all'}" for dimension, values in filters.items()]
    return " \u00b7 ".join(parts)
