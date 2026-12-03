# Reproducibility

The goal: anyone can clone this repo, point it at their own Snowflake workspace,
and reproduce the entire raw -> gold pipeline (and the apps and agent) with no
hidden state.

## What is committed vs generated vs confidential

| Category | Examples | In git? |
| -------- | -------- | ------- |
| Transformation logic | `transform/models/**`, `snowflake/**` | yes |
| Reference data (derived, non-confidential) | `transform/seeds/*.csv` (brands, countries, aliases, gold labels, geo, products) | yes |
| Example config | `*.example.yaml`, `connections.toml.example`, `.env.example` | yes |
| Resolved config | `config/environments/dev.yaml`, `connections.toml`, `.env` | no (git-ignored) |
| Build artifacts | `transform/target`, `dbt_packages`, `__pycache__` | no |
| Confidential source | `external_doc/Enterprise_brands.xlsx`, any CRM extract (`*.xlsx`) | no |

The brand universe comes from a confidential workbook. Its **derived, non-
confidential output** (the 191 brand names + verticals + the resolution patterns)
is committed as seeds and a generated UDF, so the pipeline reproduces without the
workbook. The workbook itself stays local.

## Deterministic reproduction

From a clean clone (see [deployment.md](deployment.md) for the full commands):

```
pip install -e ".[dev]"
cp config/environments/dev.example.yaml config/environments/dev.yaml   # edit destinations
eval "$(footprint env export --env dev)"
footprint apply --layer functions --env dev
footprint apply --layer research  --env dev
cd transform && dbt seed && dbt build          # reproduces every mart + runs the tests
```

The transforms are deterministic: given the same sources and seeds, `dbt build`
produces identical marts. The only non-determinism is in the *inputs* — new
external evidence the research loop lands over time — which is exactly what a
refresh is meant to pick up.

## Regenerating the seeds

The brand/vertical/enterprise seeds and the `FP_RESOLVE_BRAND` UDF are generated
from the workbook. If you have it:

```bash
footprint seeds --workbook external_doc/Enterprise_brands.xlsx
```

This rewrites `transform/seeds/seed_brand_vertical.csv`,
`transform/seeds/dim_enterprise.csv`, and
`snowflake/10_functions/fp_resolve_brand.sql`. The committed copies are the last
generated snapshot, so you only regenerate when the universe changes. The
curation maps (banner patterns, verticals, AE owners) live in
`src/footprint/seeds.py`.

## Offline verification

`make check` reproduces the CI gate with nothing but PyPI: ruff, byte-compile,
`sqlfluff lint transform/models`, an offline `dbt parse`, and the test suite. It
never touches a warehouse, so it runs on any clone immediately.
