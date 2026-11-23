# footprint_opt15 — Option 1.5 footprint intelligence

Separate, isolated build that adds a **governed Google Places (standard API)**
discovery + consumption layer on top of the Option A directory sizing — because the
**premium Places tier is not yet licensed**. Everything Places-derived is
**CANDIDATE / NON-SIZING** until the premium tier is licensed and a human reviews it.

- **Branch:** `option1.5`  ·  **Schema:** `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15`
  (isolated from `CROSSSELL_FOOTPRINT` and the Option A `…_OPTA`).
- **Option A stays untouched:** the Places adapter + the `option15` marts build only
  when `enabled_source_tiers` includes `B` (the `opt15` dbt target). Under Tier A
  (dev / uat / prod / opta) they are disabled.

## Package layout
```
src/footprint_opt15/
  config.py          constants: schemas, tables, Places field mask, thresholds, capture bands
  resolution/        normalize (accents + legal suffixes) + Jaro-Winkler + alias/operator matcher
  validation/        per-place DQ checks -> dq_flags; cross-source reconciliation vs Option A
  analytics/         penetration / gap / SAM funnel; capture ASSUMPTION band; EV; explainability;
                     the 8 relationship scenarios
  discovery/         enterprise-seeded job builder; standard-tier Places client; local runner
  io/                Snowflake read/MERGE helpers (lazy driver import)
  n8n/               importable workflow JSON + build_workflow.py generator + manual README
  cli.py             python -m footprint_opt15 {gen-jobs,discover,gen-n8n}
```

## End-to-end runbook
1. **Schema + tables (once):** run `sql/option15/01_schema_and_landing.sql` (already
   applied in dev). Creates the schema, `FOOTPRINT_DISCOVERY_JOBS`, `LANDING_EXT_PLACES`.
2. **Seed jobs** from enterprise brands × countries (not city sweeps):
   `python -m footprint_opt15 gen-jobs --merchants Starbucks "Burger King" --insert`
3. **Discover** candidates — either:
   - **n8n:** import `src/footprint_opt15/n8n/fp_places_discovery.json` (see that folder's
     README for credentials + the two gotchas), or
   - **local CLI:** `GOOGLE_PLACES_API_KEY=… python -m footprint_opt15 discover`
   Both land identical rows into `LANDING_EXT_PLACES` (Tier B, UNREVIEWED, non-sizing).
4. **Build the analytics** into OPT15 (needs your Snowflake auth, same as the opta target):
   ```
   cd transform
   dbt build --target opt15 --vars '{enabled_source_tiers: [A, B]}' --profiles-dir .
   ```
   Produces `mart_penetration_gap_opt15` (penetration/gap on Option-A sizing, with a
   Places reconciliation status) and `mart_unserved_locations_opt15` (the candidate
   target list). Omit the `--vars` to get a clean Option-A-equivalent build into OPT15.

## Guarantees
- **No fabrication:** penetration/gap are WITHHELD (null) wherever no Option-A total
  exists; Google Places is never a denominator and never sizes (registry
  `opt_b_google_places.qualifies_for_sizing = false`).
- **Explainable:** every opportunity carries a decomposable evidence block (internal
  facts + external facts with `source_url`/`as_of` + match method/score + relationship
  path + the capture-band label `ASSUMPTION_UNFIT`).
- **Isolated:** the dbt candidate guard + the CI manifest check both confirm every
  relation writes only to `CROSSSELL_FOOTPRINT_OPT15`.

## Tests
```
PYTHONPATH=src python -m unittest discover -s src/footprint_opt15/tests -p 'test_*.py'
```
