# Planet Footprint Intelligence

Self-contained cross-sell **gap analysis** for **25 enterprise brands × 21
Western-European markets** (525 brand × country cells). It measures where Planet
already serves each brand, sizes the external market with citation-gated evidence,
and turns the gap into a prioritised, warm-intro-backed commercial lead list.

This branch (`footprint_intel_limited`) is **fully independent** — it does not read
or depend on the `optionA` or `option1.5 (opt15)` codebases or schemas. Its own
brand-resolution UDF, enterprise seed, and multi-agent evidence pipeline stand alone.

## Method (multi-agent blackboard)

```
Cortex Planner (SP_FI_PLAN)  ->  n8n Researcher            ->  Cortex Verifier (SP_FI_EXTRACT)  ->  Reconciler (SQL)
VoI-gates cells, authors          SerpApi lanes + citation      grains each fact (country vs            authority-weighted merge
one query per cell                confirm (fetch URL, check     global, stock vs flow),                 (FP_SOURCE_TIER), gap marts,
                                  the digits are present)       strict JSON, citation-gated             NBA, scoring
```

Reliability stance = **verify-or-abstain**: a cell with no qualifying external
evidence is abstained (never guessed); weak sources are tiered `LOW` and flagged
`LOW_SOURCE_REVIEW` rather than trusted silently. External figures are
grain-corrected and source-authority-weighted.

## Snowflake layout (medallion)

| Layer | Schema | Objects |
|---|---|---|
| Bronze/silver | `DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE` | `FP_RESOLVE_BRAND25` (own UDF), `DIM_ENTERPRISE`/`DIM_BRAND`/`DIM_COUNTRY`/`BRAND_COUNTRY_GRID`, `INT_INTERNAL_FOOTPRINT`, `OPERATOR_MAP`/`OPERATOR_PORTFOLIO`, research contract tables, `FACT_EXTERNAL_EVIDENCE`, `INT_EXTERNAL_FOOTPRINT`, `SP_FI_PLAN`, `SP_FI_EXTRACT` |
| Gold | `DEV_PRESENTATION_AAB.FOOTPRINT_INTELLIGENCE` | `MART_BRAND_SOW`, `MART_OPERATOR_OPPORTUNITIES`, `MART_COMMERCIAL_COVERAGE`, `MART_BRAND_SCORE`, `MART_GAP_CELL`, `MART_NEXT_BEST_ACTION`, `BENCHMARK_OPT15` (one-time comparison snapshot) |

Internal source: `PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER` +
`PROD_PRESENTATION.CURATED.CURATED_CCL_REVENUE` (CCL, 12 source systems).
External source: the n8n + Cortex pipeline (the SerpApi key lives only in n8n).

## Repository layout

```text
sql/footprint_intel/     00 resolve UDF · 01 schemas+seeds · 02 internal · 03 operators
                         04 marts · 05 scoring/NBA · 06 research contract · 07 planner
                         08 verifier · 09 reconcile/gap · 10 benchmark snapshot (only opt15 ref)
src/footprint_intel/     build/verify/refresh CLI, config, Snowflake IO, n8n workflow generator
apps/footprint_intel/    Analyst dashboard (11 tabs: gap, SoW, country map, NBA, benchmark, DQ)
apps/footprint_command/  Executive command center + advanced analytics + signed-PDF report studio
```

`docs/` and `external-docs/` are git-ignored (local-only).

## Build

```powershell
$env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="EHJCFME-DS90480"; $env:PYTHONPATH="src"
python -m footprint_intel build     # (re)create all objects from sql/footprint_intel/*.sql (00-10)
python -m footprint_intel verify    # row-count sanity checks
python -m footprint_intel refresh   # rebuild only the external reconcile + gap marts (after an n8n run)
```

The build is reproducible and non-destructive: landing/jobs/fact tables use
`CREATE TABLE IF NOT EXISTS`, so re-running never drops collected evidence.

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
opt15 schema. On the overlapping cells the two agree to a ~10.7% median; where they
diverge, this pipeline is the reliable one (option15 mixed ~37% internal-estimate
echo into its "external" counts and had grain blow-ups this method corrects).

## Compliance

Output is sales **intelligence** for expanding share with existing customers — not
marketing automation. No external page content is stored (only citation metadata +
the resolved facts). Hand-off to Salesforce is reliability-gated and only after
PIA + LIA + Privacy Notice.
