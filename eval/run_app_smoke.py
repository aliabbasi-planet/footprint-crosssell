"""One real AppTest chat call, sharing the approved twelve-call smoke budget."""
import json
import os

from run_live_smoke import AGENT, LIMIT, ROOT


def main():
    from streamlit.testing.v1 import AppTest

    os.environ["FOOTPRINT_DB"] = "DEV_PRESENTATION_AAB"
    os.environ["FOOTPRINT_SCHEMA"] = "CROSSSELL_FOOTPRINT_OPTA"
    os.environ["FOOTPRINT_AGENT_FQN"] = AGENT
    os.environ["FOOTPRINT_AGENT_VERSION"] = "VERSION$1"
    if not os.environ.get("SNOWFLAKE_DEFAULT_CONNECTION_NAME"):
        raise RuntimeError("An existing SSO connection name is required")
    private = ROOT / "eval/private"
    private.mkdir(parents=True, exist_ok=True)
    lock = private / "live_smoke.lock"
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(descriptor)
    try:
        state_path = private / "live_smoke_budget.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state["attempted"] >= LIMIT:
            raise RuntimeError("Approved live call budget exhausted")
        app = AppTest.from_file(str(ROOT / "apps/streamlit/streamlit_app.py"), default_timeout=150)
        app.run(timeout=150)
        assert not app.exception and not app.error
        assert any(metric.label == "Merchants in view" and metric.value == "9" for metric in app.metric)
        assert app.chat_input and not app.chat_input[0].disabled
        state["attempted"] += 1
        state_path.write_text(json.dumps(state), encoding="utf-8")
        app.chat_input[0].set_value(
            "List all nine merchants with exactly these columns from the steering summary: "
            "merchant, qualified_status, snapshot_id, policy_version, revenue_data_through. "
            "Return every merchant once, no aggregates or constant label columns. "
            "Explain why no supported qualified total is available."
        )
        app.run(timeout=150)
        assert not app.exception and not app.error
        answers = [message["answer"] for message in app.session_state["chat_messages"]
                   if message["role"] == "assistant"]
        assert len(answers) == 1
        answer = answers[0]
        (private / f"{state['attempted']:02d}_actual_app_chat.json").write_text(
            json.dumps(answer.to_dict(), default=str, indent=2), encoding="utf-8",
        )
        print(json.dumps({
            "attempt": state["attempted"], "status": answer.status.value,
            "elapsed_ms": answer.elapsed_ms, "query_ids": answer.query_ids,
            "request_query_id": answer.request_query_id,
            "cards": [{"columns": card.columns, "rows": card.row_count, "check": card.check}
                      for card in answer.result_cards],
            "ui_exception_count": len(app.exception),
            "validated_tables_shown": sum("QUALIFIED_STATUS" in table.value.columns for table in app.dataframe),
        }))
        # Extra explanatory gate queries may fail the stricter full-frame check.
        # They must remain withheld without hiding the separately matched table.
        assert answer.status.value in {"VALIDATED", "UNVERIFIED_EVIDENCE"}
        assert any(card.independently_validated and card.row_count == 9 for card in answer.result_cards)
        assert any("QUALIFIED_STATUS" in table.value.columns for table in app.dataframe)
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
