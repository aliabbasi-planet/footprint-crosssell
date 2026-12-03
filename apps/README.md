# apps/ — Streamlit applications

Two read-only Streamlit apps over the gold marts. Both run **locally** and deploy
to **Streamlit-in-Snowflake** from the same source, with no code changes.

| App                | Audience            | What it adds                                                                 |
| ------------------ | ------------------- | ---------------------------------------------------------------------------- |
| `footprint_intel`  | Analyst             | The footprint/gap study: coverage, penetration, operator intel, the re-research worklist, feedback capture. |
| `footprint_command`| Director / exec     | A commercial-science layer: opportunity composite, brand segmentation, attractiveness x presence, warm-intro network, territory map, and a signed PDF report. |

## How config and connection work

- **Where the data is** comes from `lib/config.py`: environment variables
  (`FOOTPRINT_CORE_DB` / `FOOTPRINT_PRES_DB` / `FOOTPRINT_SCHEMA`) first, then
  `app_config.json` next to the app, then safe defaults. A local run gets it from
  the environment (`footprint env export`); a Snowflake-hosted run reads
  `app_config.json`, which `footprint deploy apps` writes from your environment.
- **How it queries** comes from `lib/connection.py`: inside Snowflake it uses the
  active Snowpark session; locally it uses `st.connection("snowflake")`.

## Run locally

```bash
pip install -r apps/footprint_intel/requirements.txt
eval "$(footprint env export --env dev)"          # sets FOOTPRINT_* + the connection name
streamlit run apps/footprint_intel/app.py
```

Local runs authenticate through `st.connection("snowflake")`, which reads your
`~/.snowflake/connections.toml` (or `.streamlit/secrets.toml`). See
`connections.toml.example` at the repo root.

## Deploy to Snowflake

```bash
footprint deploy apps --env dev        # writes app_config.json, then snow streamlit deploy
# or directly:
cd apps/footprint_intel && snow streamlit deploy --database "$FOOTPRINT_PRES_DB" \
    --schema "$FOOTPRINT_SCHEMA" --role "$FOOTPRINT_ROLE"
```

Each app is self-contained for deployment: `snowflake.yml` (manifest),
`environment.yml` (Snowflake Anaconda packages), `requirements.txt` (local pins),
`app_config.json` (destination), and a per-app `lib/`.

> The legacy `footprint_unified` app is intentionally **not** part of this branch:
> it read a frozen `FOOTPRINT_INTELLIGENCE` schema that the enterprise pipeline
> does not build. Its capabilities are covered by the two apps above.
