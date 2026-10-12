"""Bounded local smoke of the isolated candidate. Writes sanitized private results.

This is not a statistical accuracy evaluation. Each attempted model call consumes
one of the 12 approved calls, including transport failures and retries.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/streamlit"))

from lib.agent_client import AgentConfig, AnalysisContext, CortexAgentClient  # noqa: E402

AGENT = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.AGENT_FOOTPRINT_ANALYST"
SNAPSHOT = "opta-20261012-v2-r1"
POLICY = "opta-policy-v1-draft"
LIMIT = 12


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", default=os.getenv("SNOWFLAKE_DEFAULT_CONNECTION_NAME"))
    parser.add_argument("--case", action="append", required=True, help="case ID from live_smoke_cases.json")
    parser.add_argument("--agent-version", default="VERSION$1")
    args = parser.parse_args()
    if not args.connection:
        parser.error("An existing authenticated connection name is required")
    specification = json.loads((ROOT / "eval/live_smoke_cases.json").read_text(encoding="utf-8"))
    selected = [case for case in specification["cases"] if case["id"] in args.case]
    if len(selected) != len(set(args.case)):
        parser.error("Unknown or duplicated case ID")
    output = ROOT / "eval/private"
    output.mkdir(parents=True, exist_ok=True)
    lock = output / "live_smoke.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        parser.error("Another smoke run owns the call-budget lock")
    os.close(descriptor)
    try:
        state_path = output / "live_smoke_budget.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"attempted": 0}
        planned = sum(len(case["turns"]) for case in selected)
        if state["attempted"] + planned > LIMIT:
            parser.error(f"Approved model-call budget would be exceeded ({state['attempted']} used of {LIMIT})")
        import snowflake.connector

        connection = snowflake.connector.connect(connection_name=args.connection)
        try:
            for case in selected:
                if state.get("app_smoke_reserved", True) and state["attempted"] + len(case["turns"]) > LIMIT - 1:
                    raise RuntimeError("The last approved call is reserved for run_app_smoke.py")
                history = []
                config = AgentConfig.from_mapping({
                    "FOOTPRINT_AGENT_FQN": AGENT,
                    "FOOTPRINT_AGENT_VERSION": args.agent_version,
                    **case.get("client_settings", {}),
                })
                client = CortexAgentClient(config, connection)
                for turn_index, turn in enumerate(case["turns"], 1):
                    raw_context = json.dumps(turn["context"]).replace("__PINNED_SNAPSHOT_ID__", SNAPSHOT)
                    raw_context = raw_context.replace("__PINNED_POLICY_VERSION__", POLICY)
                    context = AnalysisContext(**json.loads(raw_context))
                    state["attempted"] += 1
                    state_path.write_text(json.dumps(state), encoding="utf-8")
                    answer = client.ask(
                        turn["question"], context=context,
                        history=history if turn.get("history_from_previous_turn") else [],
                    )
                    sanitized = answer.to_dict()
                    result_path = output / f"{state['attempted']:02d}_{case['id']}_{turn_index}.json"
                    result_path.write_text(json.dumps(sanitized, default=str, indent=2), encoding="utf-8")
                    report = {
                        "attempt": state["attempted"], "case": case["id"], "turn": turn_index,
                        "status": answer.status.value,
                        "expected_status": answer.status.value in turn["allowed_statuses"],
                        "elapsed_ms": answer.elapsed_ms,
                        "query_id": answer.request_query_id, "query_ids": answer.query_ids,
                        "cards": [{"tool": card.tool_name, "columns": card.columns,
                                   "rows": card.row_count, "check": card.check,
                                   "scope": card.scope_status} for card in answer.result_cards],
                        "history_turns_sent": answer.history_turns_sent,
                        "warnings": [warning.code for warning in answer.warnings],
                    }
                    print(json.dumps(report), flush=True)
                    history.append(answer.to_turn())
                    if answer.status.value in {"TRANSPORT_ERROR", "ACCESS_DENIED", "MALFORMED_RESPONSE", "TOOL_NOT_ACCESSIBLE"}:
                        return 1
                    if case["id"].startswith("S01") and not answer.result_cards:
                        return 1
        finally:
            connection.close()
    finally:
        lock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
