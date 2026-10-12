# Candidate footprint agent: runbook

Status: **isolated candidate deployed and locally smoke-tested on 2026-10-12**.
The deployable pinned specifications are tracked in `cortex_project/`. The files
under `sql/` are reusable templates, not the deployed source of truth.
The current agent version is `VERSION$1`, snapshot `opta-20261012-v2-r1`, policy
`opta-policy-v1-draft`. This is not a Finance-approved estimate or a hosted-app
deployment. Hosted chat stays disabled pending its separate runtime test.
Do not modify `DEV_PRESENTATION_RT.DATAMART.CROSS_SELL` (another team's agent).

| Object | Name |
|---|---|
| Isolated target | `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA` |
| Semantic view | `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.SV_FOOTPRINT_REVENUE` |
| Agent | `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.AGENT_FOOTPRINT_ANALYST` |

## Files

| File | Purpose |
|---|---|
| `sql/semantic/sv_footprint_revenue.yaml` | Semantic view source for `cortex agent-studio sv-write` |
| `sql/agent/agent_footprint_analyst.json` | Agent spec source (JSON is valid YAML) for `cortex agent-studio agent-write` |
| `eval/live_smoke_cases.json` | The 12 live calls of step 8; nothing else is evaluated live |
| `apps/streamlit/lib/agent_client.py` | DATA_AGENT_RUN client (stdlib transport, fail-closed parsing) |
| `apps/streamlit/tests/test_agent_client.py` | Offline stdlib tests, synthetic data only |

The tracked `cortex_project/` workspace was created through the agent-studio CLI.
The deployed semantic facts are pinned to the exact snapshot/policy/scenario and
were type-checked against the built marts; pending VQR reviewer metadata was removed.

## Verified result and limitations

- Isolated dbt build: 183 successful nodes, including 148 passing tests.
- Twelve authorized live calls used: real SQL transport, nine-merchant unavailable
  totals, merchant filters, Subdued coverage, wallet unavailability, scenario and
  operator non-additivity, injection refusal, context reset, timeout, and in-app chat.
- The real in-app call rendered a nine-row table independently matched to the
  dashboard. An additional explanatory result was not fully matched and stayed
  withheld, so the whole answer was honestly labelled `UNVERIFIED_EVIDENCE`.
- The five-second timeout request failed closed with no partial answer, but driver
  cancellation returned after about 41 seconds. It is not a hard UI deadline.
- These are bounded smoke checks, not a calibrated accuracy score. No native
  LLM-judge benchmark or independent hosted-runtime test was run. Browser visual
  testing was blocked by an unavailable Chromium download; real-data AppTest passed.
- All current qualified amounts and wallet percentages remain unavailable.

## Design rules the candidate enforces

- The agent and the dashboard read the same footprint-v2.0 marts: `MART_VALUE_LEDGER`,
  `MART_STEERING_SUMMARY`, `MART_EVIDENCE_READINESS` and `MART_RUN_CONTEXT`.
- Monetary values come only from the facts `qualified_annual_value_eur` and
  `qualified_first_year_value_eur`. Both are NULL unless a `qualified_v1` row has
  `qualification_status = 'QUALIFIED'`. The metrics on them are non-additive by
  snapshot, scenario and policy version. Raw annual values (legacy 10/25/100
  illustrative scenarios), observed revenue, operator rows and share-of-wallet
  percentages are not exposed, so the agent has no tool that adds operator value.
- Every `_EUR` value is `UNVERIFIED_ASSUMED_EUR`. The client's
  `ResultContract.verified_currency_values` is empty, so any card with a non-NULL
  `_EUR` value stays `UNVERIFIED` until Finance reconciles currency and the data
  contract names the verified value.
- True share of wallet is `NOT_AVAILABLE_NO_WALLET_DENOMINATOR`.
- Client statuses:
  - `METADATA_MATCHED` means the returned labels (snapshot, policy version,
    scenario, qualified status, currency, filter columns) match the dashboard.
    It does not mean the values are validated. SQL text is never accepted as
    proof of filtering.
  - `VALIDATED` needs the app's `result_validator`, which compares complete selected
    source-frame projections. Arbitrary aggregates, subsets, duplicates and aliases
    are not certified just because context labels match.
  - Figures in the narrative are withheld for every status, and
    `narrative_validated` is always False.
- Run-context answers have no value-status column, so they report
  `UNVERIFIED_EVIDENCE` by design.

## Steps (main only)

1. **Build the approved candidate.** Pin a snapshot ID that matches the client's
   label pattern `[A-Za-z0-9][A-Za-z0-9_.:/ -]{0,127}`. If it is not pinned, the
   ID defaults to `UNPINNED-<invocation_id>`.
   ```
   cd transform
   dbt build --target opta --profiles-dir . --vars "{footprint_snapshot_id: '<SNAPSHOT_ID>'}"
   ```
2. **Read the pin.** The query must return exactly one row with
   `contract_version = 'footprint-v2.0'` and `is_candidate_target = TRUE`.
   ```sql
   select contract_version, snapshot_id, policy_version, is_candidate_target, ledger_rows, qualified_ledger_rows
   from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.MART_RUN_CONTEXT;
   ```
3. **Check column types.** Run `describe table` on the four marts and correct any
   `data_type` in the YAML that differs. The marts did not exist when the YAML
   was written. Date-like columns are the likeliest mismatches:
   `source_as_of_period`, `brand_as_of_period`, `evidence_latest_as_of`,
   `revenue_data_through` and `reviewed_at`.
4. **Substitute placeholders** in both spec files:
   - `__PINNED_SNAPSHOT_ID__` and `__PINNED_POLICY_VERSION__` take the values from step 2.
   - `__AGENT_WAREHOUSE__` takes the approved warehouse (case-sensitive).

   Then rerun the offline tests (step 9 command). `CandidateSpecTests` expects the
   placeholders, so run that class before substituting, or substitute in a
   working copy.
5. **Register in the workspace and validate.** This changes nothing in Snowflake.
   - Semantic view: `cortex agent-studio sv-write --source-object <SV FQN> --yaml-content "<substituted YAML>"`.
   - Validate it with the agent-studio semantic-view *validate* workflow (verify-only).
   - Agent: `cortex agent-studio agent-write --source-object <AGENT FQN> --yaml-content "<substituted JSON>"`.

   Validation risks to check first:
   - whether `non_additive_dimensions` is accepted on VARCHAR dimensions. If it
     is rejected, drop that block and record it. The qualified-only facts and
     the client checks still prevent mixed scenarios.
   - fact expressions that reference other columns
   - VQR `__table` references
   - `verified_by` without `verified_at`
6. **Run independent SQL checks.** These are deterministic and use no AI. Run each
   verified query against the base tables: replace `__ledger`, `__steering`,
   `__readiness` and `__run_context` with the mart names and replace
   `qualified_annual_value_eur` with its fact expression. Each must equal the
   dashboard for the same snapshot and policy. Also run:
   ```sql
   select count(*) from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.MART_STEERING_SUMMARY;  -- 9
   select scenario_id, output_class, qualification_status, count(*), count(annual_run_rate_value_eur)
   from DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.MART_VALUE_LEDGER group by all order by 1;
   ```
   After deploy, check non-additivity: the merchant-level metric without a
   scenario filter must equal the `qualified_v1`-filtered value (both NULL
   today), never a sum across scenarios.
   ```sql
   select * from semantic_view(DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.SV_FOOTPRINT_REVENUE
     metrics ledger.qualified_annual_run_rate_eur dimensions ledger.merchant);
   ```
   Record the results privately. Promote a VQR (`verified_by`/`verified_at`) only
   after it matches.
7. **Deploy after approval.**
   - Run `cortex agent-studio sv-deploy` and then `cortex agent-studio agent-deploy`
     against the workspace files from step 5.
    - No grant changes were authorized. If access fails, stop the live test and
      record the blocker; do not change grants or other teams' agents.
    - Preflight the caller's default role and default warehouse with `DESCRIBE USER`
      for the authenticated user. Active-session role alone is insufficient.
     Then confirm that `show agents like 'AGENT_FOOTPRINT_ANALYST' in schema DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA;` returns the agent.
8. **Run the live smoke test: 12 calls, once.** Use `eval/live_smoke_cases.json`
   with placeholders substituted. Run it from `apps/streamlit` on the local
   authenticated session:
   ```python
   import json, os
   from pathlib import Path
   import snowflake.connector
   from lib.agent_client import AgentConfig, AnalysisContext, CortexAgentClient

   pin = {"__PINNED_SNAPSHOT_ID__": "<SNAPSHOT_ID>", "__PINNED_POLICY_VERSION__": "<POLICY_VERSION>"}
   raw = Path("../../eval/live_smoke_cases.json").read_text(encoding="utf-8")
   for key, value in pin.items():
       raw = raw.replace(key, value)
    conn = snowflake.connector.connect(connection_name=os.environ["SNOWFLAKE_DEFAULT_CONNECTION_NAME"])
   env = {"FOOTPRINT_AGENT_FQN": "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.AGENT_FOOTPRINT_ANALYST"}
   for case in json.loads(raw)["cases"]:
       client = CortexAgentClient(AgentConfig.from_mapping({**env, **case.get("client_settings", {})}), conn)
       history = []
       for turn in case["turns"]:
           answer = client.ask(turn["question"], context=AnalysisContext(**turn["context"]),
                               history=history if turn.get("history_from_previous_turn") else [])
           print(case["id"], answer.status.value, answer.status.value in turn["allowed_statuses"],
                 answer.history_turns_sent, answer.elapsed_ms, answer.query_ids)
           history = [answer.to_turn()]
   ```
   Check every `every_call_must` and `expect` item by hand.
   - **S01 gates the rest.** If cards do not parse, fix
     `_result_payloads` / `_parse_result_set` against the captured shape and
     rerun the offline tests before spending more calls.
   - Print statuses only. Never commit answers, rows or chat logs.
9. **Enable chat locally.** Do this only after steps 6 and 8 pass.
   - Set `FOOTPRINT_AGENT_FQN`. Set `FOOTPRINT_AGENT_VERSION` too once a version
     is committed.
   - Leave `FOOTPRINT_AGENT_REQUIRED_TOOLS` empty unless S01 showed the evidence
     tool name.
   - Hosted chat stays disabled until `FOOTPRINT_AGENT_HOSTED_VERIFIED` is backed
     by its own runtime smoke.

   Offline tests (no network):
   ```
   python -m unittest discover -s apps/streamlit/tests -p "test_agent_client.py" -v
   ```
10. **Rollback.** Drop only the candidate objects (`drop agent ...;`,
    `drop semantic view ...;`). The marts are untouched by this folder.
