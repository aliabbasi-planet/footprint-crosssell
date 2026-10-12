# Footprint Cross-Sell - Option A

A Streamlit dashboard and dbt pipeline for comparing Planet's internal footprint
with externally documented brand footprints. The Option A work separates observed
data, illustrative revenue scenarios, and evidence-qualified opportunities. Missing
evidence is not zero opportunity, and footprint coverage is not share of wallet.

**Start here:** [Install and run the app](apps/streamlit/README.md). Use the
`optionA` branch for this work. The `dev` branch is intentionally not updated.

## Requirements

- Git and **Python 3.11** (the tested local runtime).
- A browser and an authorized Snowflake login, normally using browser SSO.
- An existing Snowflake warehouse and access to the Option A marts. Installing
  Python packages does **not** create the data or grant database access.

The local app requirements are in
[`apps/streamlit/requirements.txt`](apps/streamlit/requirements.txt). They include
Streamlit, pandas, Altair, the Snowflake connector, PyArrow, and keyring for secure
local SSO caching. Direct dependencies are pinned; transitive dependencies are
resolved during installation. dbt, Snowpark, and Snowflake CLI are not required
just to view the local dashboard.

## Quick start: Windows PowerShell

Run these commands in **PowerShell**, not in the Python interpreter. Run each
line separately and stop if a command reports an error. Do not copy the `PS>`
prompt. Virtual-environment activation is not needed.

### 1. Clone and install

```powershell
git clone --branch optionA https://github.com/aliabbasi-planet/footprint-crosssell.git
Set-Location footprint-crosssell
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r .\apps\streamlit\requirements.txt
& .\.venv\Scripts\python.exe -m pip check
```

If you already have the `optionA` repository and
`.venv`, do not clone or recreate them: start at the two install commands and the
`pip check` command from the repository root. If an existing uv-created venv
reports `No module named pip`, first run:

```powershell
& .\.venv\Scripts\python.exe -m ensurepip --upgrade
```

### 2. Configure your Snowflake connection

Follow the [password-free SSO setup](apps/streamlit/README.md#configure-snowflake-sso)
in the app README. The example creates a connection named `footprint-local` in
**your home directory**, not in this repository. If you already have a connection
such as `EHJCFME-DS90480`, use that exact connection name instead.

### 3. Start the app

From the **repository root**, paste the following as **one complete line**.
Replace `footprint-local` with your configured connection name; keep the semicolons.
Port **8510** keeps this app separate from other local dashboards. If it is occupied,
choose another free port in both the command and browser URL; do not stop other apps.

```powershell
$project=(Get-Location).Path; $env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="footprint-local"; Set-Location "$project\apps\streamlit"; & "$project\.venv\Scripts\python.exe" -m streamlit run "$project\apps\streamlit\streamlit_app.py" --server.address 127.0.0.1 --server.port 8510 --server.headless true
```

Wait for the startup message, leave the terminal running, then open
**http://127.0.0.1:8510** in your browser. Complete the Snowflake SSO sign-in when
prompted. The app path is `apps/streamlit/streamlit_app.py`; the venv directory is
`.venv` **with a leading dot**. Opening the URL does not start the server.

For macOS/Linux commands, updates, health checks, and troubleshooting, see the
[full app guide](apps/streamlit/README.md).

## Verify locally without Snowflake credentials

From the repository root, after installing requirements:

```powershell
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe -m unittest discover -s apps/streamlit/tests -p "test_*.py" -v
```

The tests use explicitly synthetic fixtures, never live merchant data. They
exercise the actual app's rendering, filters, separate scenarios, chat contracts,
and error states. They do not open Snowflake sessions or generate AI
responses. Passing them is **not** a verification of source figures or database
permissions.

## Data and scope

The current research scope is nine merchants:

- F&B: Starbucks, SSP, Burger King / King Foods.
- Hospitality: Accor, Marriott, Four Seasons.
- Retail: Luxottica, Dolce & Gabbana, Subdued.

The default data location is `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT` (legacy).
The isolated candidate at `DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA` supplies
`MART_RUN_CONTEXT`, `MART_STEERING_SUMMARY`, `MART_VALUE_LEDGER`, and
`MART_EVIDENCE_READINESS`. The app rejects mixed candidate versions and clearly
labels the legacy fallback; static merchant narratives are no longer loaded.
Database/schema overrides are documented in the app guide.

The legacy revenue calculation is **illustrative**, not a forecast or a guaranteed
minimum: a reported footprint gap multiplied by a historical per-UID revenue rate
and an assumed capture fraction. Those inputs do not establish physical-site
comparability, commercial addressability, or country/product benchmark validity.
Internal payment points must not be presented as shops or hotel properties without
a verified mapping. Source URLs alone do not prove the underlying claims.

### What makes an estimate defensible

- Match customer, brand/group/operator, country, product, unit type and period.
- Reconcile revenue definitions, currency, refunds/rebates and complete months.
- Use independently verified site-month exposure, including documented zero revenue;
  do not interpret missing data as zero.
- Admit only reviewed Option A assertions: official brand publications and approved
  public registers. Keep secondary compilations quarantined and visibly separate.
- Establish product/country availability, contract constraints, comparable benchmark
  support, approved capture/rollout assumptions, and non-overlapping opportunities.
- Preserve the calculation inputs, source dates, approvals, snapshot and policy version.

The annual scenario is eligible additional site-product opportunities multiplied
by comparable annual revenue and an approved capture assumption. First-year revenue
also depends on the monthly rollout and exposure; it is a different measure.
Software tests cannot replace Finance and commercial review of those inputs.

The current observed-revenue summary can still omit a served country whose feed
has no matching revenue rows. It is explicitly unreconciled, not proof of complete
merchant revenue. `INT_BENCHMARK_V2` exposes the country/product missing-feed
diagnostics; they must be reconciled before Finance approval. The read-only
[`candidate_reconciliation.sql`](sql/agent/candidate_reconciliation.sql) compares
frozen and current illustrative inputs without treating withheld value as zero.

**Share of wallet** requires a matching customer-wide eligible payment-volume
denominator across providers. Neither store counts nor the capture setting supplies
that denominator. An unavailable wallet measure must stay unavailable.

### Commercial initiatives and what they mean

- **New-country expansion:** investigate a documented brand country with no observed
  active Planet payment point. Product availability and the contracting entity still
  need verification.
- **Deeper country penetration:** investigate additional eligible physical sites in
  an already-served country. Subtracting payment UIDs from stores is not a valid
  physical-site gap; the legacy calculation remains illustrative.
- **Win-back:** investigate a previously served country or site. Name-based inactive
  flags are leads, not proof that a customer relationship ended.
- **Operator-led outreach:** identify the franchisee, concession operator or hotel
  manager that could make the buying decision. It is a route to the same opportunity,
  not a separate amount to add to country revenue.
- **Existing-site product cross-sell:** a distinct opportunity that needs product-level
  adoption, eligibility and overlap checks. It is excluded from this footprint
  headline until those inputs and initiative boundaries are approved.
- **Wallet expansion:** requires customer-wide payment volumes across providers.
  It cannot be sized from footprint counts or an assumed capture percentage.

## Repository layout

```text
apps/streamlit/                 Dashboard, local requirements, tests and run guide
transform/                     dbt models, seeds, snapshots and tests
  models/_legacy/              Disabled earlier implementation
agent/option_a_discovery/       Candidate validation and seed-merge helpers
.cortex/skills/option-a-discovery/  Discovery workflow instructions
sql/                           Setup and optional Snowflake feature scripts
.github/workflows/             Existing PR, deployment and provenance checks
```

`docs/` and `external-docs/` are deliberately **local-only and git-ignored**.
They are not required to install, run, or test the app. Do not force-add them,
local connection files, credentials, build outputs, or `.venv` to Git.
Live revenue exports, site mappings, evaluation ground truth, and chat traces are
private artifacts; never commit them to this public repository. Test fixtures must
be clearly synthetic. Prefer approved in-account storage for reproducible evidence.

## Pipeline and deployment are separate

The dashboard reads already-built tables; it does not research new merchants or
rebuild dbt models when filters change. Conversational questions, when an authorized
Cortex Agent is configured, are separate model calls with their own access and cost.
A missing agent must not be replaced by fabricated chat responses. See the app guide
for supported connection paths and current integration prerequisites.

Candidate builds must use an explicitly isolated Snowflake target, not the shared
`CROSSSELL_FOOTPRINT` schema. Git branch isolation does not isolate database writes.
The approved candidate location for this work is
`DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA`. Inspect the dbt manifest/target and
pass isolation checks before building; keep live deployment separate from Git push.
dbt development uses separate tooling and connection configuration; do not install
it into the app venv merely to view the dashboard.

To read the candidate rather than the shared legacy marts, set these variables
in the same PowerShell terminal **before** the app launch command:

```powershell
$env:FOOTPRINT_DB="DEV_PRESENTATION_AAB"
$env:FOOTPRINT_SCHEMA="CROSSSELL_FOOTPRINT_OPTA"
```

These settings select existing data; they do not build or approve it. Configure
`FOOTPRINT_AGENT_FQN` only after the candidate agent has been deployed and its local
connection has passed a live test. Missing qualified amounts mean the required
evidence is unavailable, not that the commercial opportunity is zero.

The isolated candidate agent was locally tested for this release. To enable it
against the candidate marts, set these before launching:

```powershell
$env:FOOTPRINT_AGENT_FQN="DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.AGENT_FOOTPRINT_ANALYST"
$env:FOOTPRINT_AGENT_VERSION='VERSION$1'
```

The single quotes around `VERSION$1` matter in PowerShell. These object names are
specific to this account; they are not provisioned by installing the app. See the
[agent runbook](sql/agent/README.md) for scope, deployment and test limitations.

The source registry gates which acquisition adapters are enabled. Provenance
validation checks required citation fields, not the truth of the cited claims.
See the [discovery helper guide](agent/option_a_discovery/README.md).

### Expanding after the nine-merchant pilot

Keep merchant definitions and evidence in metadata, not dashboard conditionals.
Before adding the next merchants, resolve source-native identity, physical-site
exposure and comparable product-country economics for the current nine. Measure
candidate build time, query scans and evidence-review effort first; none is proven
to scale linearly to 100 merchants. Reuse reviewed evidence, rebuild only affected
models where appropriate, and keep live AI calls out of routine dashboard refreshes.

GitHub checks run on relevant pushes and pull requests to `optionA`, without
Snowflake credentials, data builds or AI calls. The existing warehouse catalog
compile job remains limited to pull requests targeting `main`. Deployment retains
its existing `main`/`v*` triggers; pushing `optionA` does not deploy or rebuild
Snowflake data. Release this work with an explicit `optionA:optionA` refspec and
verify the remote `dev` revision is unchanged. Never push all branches or force-push.

The offline candidate parse uses **dbt Fusion 2.0.0-preview.176**, matching the
local candidate engine. CI checks the downloaded release checksum, verifies every
model/seed/snapshot resolves to the candidate schema, and rejects enabled narrative
generation, hooks or grant configuration. Candidate customer/revenue inputs must
resolve to the frozen `BASELINE_V0_CCL_CUSTOMER` and `BASELINE_V0_CCL_REVENUE` clones.
The standalone check is:

```powershell
& .\.venv\Scripts\python.exe .github/scripts/check_candidate_manifest.py transform/target/manifest.json
```

Run it on the manifest produced by the candidate parse, not an older build. A
successful parse or guard check is not a warehouse build or verification of source
values. The baseline clones must already exist in the approved schema before a
candidate build; the app and CI do not create them.

Local installation does not configure a hosted Streamlit deployment. The
[app guide](apps/streamlit/README.md#snowflake-hosted-deployment) explains the
separate runtime files and the account-specific deployment prerequisites.
