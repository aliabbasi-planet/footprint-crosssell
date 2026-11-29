# Planet Footprint Intelligence

Self-contained cross-sell **gap analysis** for **25 enterprise brands × 21
Western-European markets** (525 brand × country cells). It measures where Planet
already serves each brand, sizes the external market with citation-gated evidence,
and turns the gap into a prioritised, warm-intro-backed commercial lead list.

This branch (`footprint_intel_limited`) is **fully independent** — it does not read
or depend on the `optionA` or `option1.5 (opt15)` codebases or schemas. Its own
brand-resolution UDF, enterprise seed, and multi-agent evidence pipeline stand alone.

## Method (multi-agent blackboard)

Each lane reads and writes shared Snowflake tables (the blackboard); no lane calls
another directly, so every hand-off is inspectable and re-runnable.

```
Planner (SP_FI_PLAN) -> n8n Researcher -> Verifier (SP_FI_EXTRACT) -> Reconciler (09) -> AE feedback (11)
      ^                                                                     |                  |
      +---- weak cells re-queued with an escalated query (max 2 attempts) --+<---- re-ranks NBA +
                          Eval (src/footprint_intel/eval) scores the result against GOLD_EVAL_LABELS (14)
```

| Lane | Object | Role |
|---|---|---|
| Planner | `SP_FI_PLAN` (07) | VoI-gates the 525 cells and Cortex-authors one query per cell, emitted as two jobs: a `PRIMARY` lane and a `CORROBORATING` lane on a different engine (each its own `job_id`, so n8n runs both unchanged). Cells whose latest evidence is abstained, conflicted or single-source are re-queued with an escalated query (`attempt_no` ≤ 2, `escalation_state`) instead of blindly re-run. |
| Researcher | n8n + SerpApi (`src/footprint_intel/n8n`) | Runs APPROVED jobs, confirms the cited digits are present on the fetched page, and flags `ABSTAINED_*` rather than guessing. |
| Verifier | `SP_FI_EXTRACT` (08) | Grains each fact (country vs global, stock vs flow) into `FACT_EXTERNAL_EVIDENCE`, keeping `source_lane` + `source_url`; an abstained value is kept and down-weighted, never silently dropped. |
| Reconciler | `09_reconcile_marts.sql` (+ `SP_FI_REFRESH`) | Authority-weighted merge (`FP_SOURCE_TIER`) into `INT_EXTERNAL_FOOTPRINT`, corroboration (distinct sources that agree within a tolerance; disagreement is surfaced, not averaged away), transparent confidence, owned/franchised play mix, gap marts, NBA. |
| Feedback | `AE_FEEDBACK` / `V_AE_FEEDBACK_LATEST` (11) + both apps | AE verdicts (`GOOD` / `BAD` / `PURSUING` / `WON` / `LOST`) close the loop: the latest brand-level verdict (country NULL, as both apps write it) re-ranks the NBA as `FEEDBACK_RANK`; `PRIORITY_RANK` stays raw. |
| Eval | `src/footprint_intel/eval` + `GOLD_EVAL_LABELS` (14) | Precision / recall / MAE against a hand-labelled gold set, plus a regression diff vs `BENCHMARK_OPT15`. |

Reliability stance = **verify-or-abstain**: a cell with no qualifying external
evidence is abstained (never guessed); weak sources are tiered `LOW` and flagged
`LOW_SOURCE_REVIEW` rather than trusted silently. External figures are
grain-corrected and source-authority-weighted.

## Honest substitutes (what could not be built, and what stands in)

- **D&B / DUNS → Salesforce parent groups.** There is no D&B licence, share or
  secret, and every internal DUNS column is empty. `DIM_OPERATOR_RESOLUTION` (12)
  resolves each served operator to a canonical entity and parent group from Planet's
  own Salesforce hierarchy (`ULTIMATE_PARENT_ID_C`) for warm-intro rollups; `duns`
  stays NULL. A public-register adapter (SEC EDGAR / UK Companies House) is
  documented in 12 but **disabled**: it needs `SEC_EDGAR_UA` /
  `COMPANIES_HOUSE_API_KEY` secrets plus an External Access Integration, and those
  registers issue CIKs / company numbers, not DUNS.
- **Calibrated confidence → transparent rule.** No labelled outcomes existed (all
  evidence `UNREVIEWED`), so 09's confidence is a glass-box rule (source-tier
  authority + corroboration agreement + abstain down-weight), not a fitted
  probability. `eval/calibration.py` scaffolds Platt (scipy `minimize`) and isotonic
  (scipy `isotonic_regression`) calibration that stays **inert** until there are
  ≥ 100 scoreable gold-labelled pairs with ≥ 15 right and ≥ 15 wrong (isotonic only
  from 250). scipy is optional (`pip install scipy`).
- **Ground truth → seed gold set.** The opt15 benchmark shares sources with this
  pipeline, so it is a regression check, not truth. Truth is a seed of 39 brand ×
  country cells (6 brands) read off primary filings — 10-K, annual report / URD,
  interim results — each with `source_url` + `as_of`
  (`src/footprint_intel/eval/gold_labels.csv`, loaded by 14). That is 7.4% of the
  525 cells and hotel-heavy, so the harness prints coverage and 95% intervals on
  every run; add filing-backed rows to the CSV and 14 to grow it.
- **Serverless schedule → suspended warehouse task.** Serverless tasks are blocked
  (`EXECUTE MANAGED TASK` is not reachable) and the research half needs outbound
  HTTP (no External Access Integration), so only the reconcile half runs in
  Snowflake: `TASK_FI_REFRESH` (13) calls `SP_FI_REFRESH()` — the same 09 unit as
  `refresh` — while the research half is scheduled in n8n.

## Snowflake layout (medallion)

| Layer | Schema | Objects |
|---|---|---|
| Bronze/silver | `DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE` | `FP_RESOLVE_BRAND25` (own UDF), `DIM_ENTERPRISE`/`DIM_BRAND`/`DIM_COUNTRY`/`BRAND_COUNTRY_GRID`, `INT_INTERNAL_FOOTPRINT`, `OPERATOR_MAP`/`OPERATOR_PORTFOLIO`, `DIM_OPERATOR_RESOLUTION`, research contract tables, `FACT_EXTERNAL_EVIDENCE`, `INT_EXTERNAL_FOOTPRINT`, `AE_FEEDBACK`/`V_AE_FEEDBACK_LATEST`, `GOLD_EVAL_LABELS`, `SP_FI_PLAN`, `SP_FI_EXTRACT`, `SP_FI_REFRESH`, `TASK_FI_REFRESH` |
| Gold | `DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE` | `MART_BRAND_SOW`, `MART_OPERATOR_OPPORTUNITIES`, `MART_COMMERCIAL_COVERAGE`, `MART_BRAND_SCORE`, `MART_GAP_CELL`, `MART_NEXT_BEST_ACTION`, `BENCHMARK_OPT15` (one-time comparison snapshot) |

Internal source: `PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER` +
`PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE` (CCL, 12 source systems).
External source: the n8n + Cortex pipeline (the SerpApi key lives only in n8n).

## Repository layout

```text
sql/footprint_intel/     00 resolve UDF · 01 schemas+seeds · 02 internal · 03 operators
                         04 marts · 05 scoring/NBA · 06 research contract · 07 planner
                         08 verifier · 09 reconcile/gap (+SP_FI_REFRESH) · 10 benchmark snapshot (only opt15 ref)
                         11 AE feedback · 12 operator resolution · 13 recurring task · 14 gold eval set
src/footprint_intel/     build/verify/refresh/eval CLI, config, Snowflake IO, n8n workflow generator,
                         eval/ (gold-set harness + calibration scaffold)
apps/footprint_intel/    Analyst dashboard (gap, SoW, country map, NBA, benchmark, DQ)
apps/footprint_command/  Executive command center + advanced analytics + signed-PDF report studio
```

`docs/` and `external-docs/` are git-ignored (local-only).

## Build, refresh, eval

```powershell
$env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="EHJCFME-DS90480"; $env:PYTHONPATH="src"
python -m footprint_intel build     # (re)create all objects from sql/footprint_intel/*.sql (00-14, config.SQL_FILES order)
python -m footprint_intel verify    # row-count sanity checks
python -m footprint_intel refresh   # rebuild only the external reconcile + gap marts (09), e.g. after an n8n run
python -m footprint_intel eval      # precision / recall / MAE vs GOLD_EVAL_LABELS + regression diff vs BENCHMARK_OPT15
python -m footprint_intel eval --gold-source csv   # score against the seed CSV (no table needed)
python -m footprint_intel eval --json              # full metrics dict as JSON
```

Build order is `00`–`08`, then `11`, `12`, `14` (tables 09 joins), then `09`, then
`13` (its task calls 09's `SP_FI_REFRESH`), with `10` last. The build is
reproducible and non-destructive: jobs, evidence, feedback, operator-resolution and
gold tables use `CREATE TABLE IF NOT EXISTS` (seeds via `MERGE`), and new columns
arrive via `ALTER TABLE … ADD COLUMN IF NOT EXISTS`, so re-running never drops
collected evidence, AE verdicts or gold labels.

## Scheduling the refresh

`TASK_FI_REFRESH` (13) runs `CALL SP_FI_REFRESH()` daily at 05:00 UTC on the
`DATA_SCIENCE` warehouse and is created **SUSPENDED**: `build` never starts a
credit-spending schedule, and because it is `CREATE TASK IF NOT EXISTS`, a re-build
never re-suspends a task you resumed. Resuming needs `EXECUTE TASK` held by the
task's **owner** role (whichever role ran `build`). DATA_SCIENTIST inherits it
through `SCH_FULL_DEV_AR` (checked 2026-11-23), so the owner can run:

```sql
ALTER TASK DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH RESUME;   -- start the daily schedule
EXECUTE TASK DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH;         -- one-off run
ALTER TASK DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.TASK_FI_REFRESH SUSPEND;  -- stop
```

If that grant goes away, grant `EXECUTE TASK ON ACCOUNT` to the owner or transfer
ownership to a role that holds it (details in the header of `13_recurring.sql`).
The research half (`SP_FI_PLAN` → n8n → `SP_FI_EXTRACT`) is scheduled in n8n: swap
the workflow's Manual Trigger for a Schedule Trigger preceded by `CALL SP_FI_PLAN()`
and finishing before 05:00 UTC — or append `CALL SP_FI_REFRESH()` after
`SP_FI_EXTRACT` and leave the task suspended.

## Dashboards (local)

```powershell
$env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="EHJCFME-DS90480"
# Analyst dashboard
Set-Location apps/footprint_intel;   streamlit run app.py --server.port 8522 --server.headless true
# Executive command center (advanced analytics + signed PDF)
Set-Location apps/footprint_command; streamlit run app.py --server.port 8523 --server.headless true
```

## Benchmark vs the previous (option15) run

`BENCHMARK_OPT15` is a **one-time snapshot** of option15's adjudicated footprint,
copied into our own schema by `sql/footprint_intel/10_benchmark_snapshot.sql` purely
so the dashboards can show the head-to-head. The apps read that snapshot, never the
opt15 schema. It is a regression reference, not ground truth: option15 mixed ~37%
internal-estimate echo into its "external" counts, and both runs lean on the same
web answers. `python -m footprint_intel eval` therefore scores both against the
gold set: on the integrated build (2026-11-23, 39 gold cells, tolerance max(1, 15%)) this
pipeline was right on 85.7% of the cells it sized (recall 76.9%) against 54.1%
(recall 51.3%) for option15, and the two agreed on 130 of 215 overlapping cells.

## Compliance

Output is sales **intelligence** for expanding share with existing customers — not
marketing automation. No external page content is stored (only citation metadata +
the resolved facts). Hand-off to Salesforce is reliability-gated and only after
PIA + LIA + Privacy Notice.
