# Footprint Cross-Sell dashboard: install and run

This guide covers running the **Option A Streamlit app on your own computer**.
This version is released only on `optionA`; `dev` is unchanged. The entry point is
`apps/streamlit/streamlit_app.py`, not a file at the repository root.

The dashboard reads existing Snowflake marts. It does not create them, research
new merchants, generate AI briefings or show pre-generated narratives. You need
an authorized Snowflake connection even though the code repository is public.

It has eight tabs. Five cover the Option A steering contract: **Steering summary**
(all nine merchants), **Opportunities** (the value ledger for one scenario),
**Insights & narrative** (ranked gaps with grounded explanations), **Evidence &
method** (gates, citations and run context) and **Ask the analyst** (optional
Cortex Agent chat). Three more are **Tier-B candidate, non-sizing** study tracks
that populate only against the OPT15 candidate schema: **Footprint gap (LEAD_GEN)**
and **Mid-market cross-sell (LEAD_GEN)** over the surveyed LEAD_GEN universe, and
**AI-Mode discovery** (the merchant-seeded Google AI Mode lane, empty until its
SerpAPI key is configured). Observed revenue, qualified scenario values, the
illustrative legacy scenario and withheld/unknown opportunity are shown separately
and never added together; the candidate tracks are counts and signals kept apart
from the Option A sizing and never added to it. An unknown value is shown as a
status such as *No supported total yet*, never as zero. Internal counts are payment
points (source UIDs), not stores.

## Prerequisites

- Git and **Python 3.11**, the tested Python version.
- Internet access to install packages and reach Snowflake and your identity provider.
- A browser for SSO and the dashboard.
- An existing Snowflake connection with access to the warehouse and marts listed
  under [Data requirements](#data-requirements). Ask the data owner for the correct
  account, login name, role, and warehouse; do not guess or reuse someone else's login.

No Docker, database server, Snowflake CLI, or dbt installation is needed to run
this app against already-built marts. Snowpark is used by the Snowflake-hosted
runtime, but the local path uses the Python connector instead.

The local requirements pin Streamlit, pandas, Altair, the Snowflake connector,
PyArrow, and keyring. The connector includes the `pandas` and
`secure-local-storage` extras. These are direct dependency pins, not a complete
transitive lockfile. The commands below install their dependencies automatically.

## Windows PowerShell setup

Run each command on its own line, in order. If one fails, stop and address its
terminal error before continuing. Do not paste a `PS>` prompt or concatenate
separate commands without semicolons. These commands use the venv's Python
directly, so **activation and execution-policy changes are unnecessary**.

### 1. Clone either branch

```powershell
git clone --branch optionA https://github.com/aliabbasi-planet/footprint-crosssell.git
Set-Location footprint-crosssell
```

If the repo is already cloned, open a
PowerShell terminal in its root instead of cloning again.

### 2. Create the venv and install requirements

Run from the repository root:

```powershell
py -3.11 --version
py -3.11 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r .\apps\streamlit\requirements.txt
& .\.venv\Scripts\python.exe -m pip check
```

Expected last output: `No broken requirements found.` The folder is `.venv`, not
`venv`. If the Windows `py` launcher is unavailable, use `python --version` to
confirm Python 3.11 and then `python -m venv .venv`.

For an existing `.venv`, skip creation and run the install/check commands. Some
uv-created environments do not include pip; add it to that venv, not to system
Python:

```powershell
& .\.venv\Scripts\python.exe -m ensurepip --upgrade
```

If you already use uv, the equivalent fresh setup is:

```powershell
uv venv --python 3.11 --seed .venv
uv pip install --python .\.venv\Scripts\python.exe -r .\apps\streamlit\requirements.txt
uv pip check --python .\.venv\Scripts\python.exe
```

Use **one** setup route. Do not recreate an existing environment while its app is
running. There is no project `pyproject.toml`, so `uv sync` is not the setup command.

## Configure Snowflake SSO

Streamlit uses the **Snowflake Python connector's** connections file, not a
Snowflake CLI `config.toml` and not the VS Code extension's active connection.

If you already have a working entry in your home `.snowflake/connections.toml`,
reuse its exact section name. For example, an entry `[EHJCFME-DS90480]` means the
launch command should set `SNOWFLAKE_DEFAULT_CONNECTION_NAME` to `EHJCFME-DS90480`.
The connection name is a local label; it is not necessarily your account identifier.

For a new local connection on Windows, create the home directory if needed and
open the file. **Append a new section; do not overwrite existing connections.**

```powershell
New-Item -ItemType Directory -Force "$HOME\.snowflake" | Out-Null
notepad "$HOME\.snowflake\connections.toml"
```

Example **password-free** SSO entry:

```toml
[footprint-local]
account = "YOUR_ORGANIZATION-YOUR_ACCOUNT"
user = "YOUR_LOGIN_NAME"
authenticator = "externalbrowser"
role = "DATA_SCIENTIST"
warehouse = "DATA_SCIENCE"
database = "DEV_PRESENTATION_AAB"
schema = "CROSSSELL_FOOTPRINT"
```

Replace the account and login placeholders. The role, warehouse and database
above are this project's defaults; use the values authorized for your own
account. Include a `host` only if your administrator supplies one. Do not put
passwords, tokens, or private keys in this example or in the repository.

Use `SNOWFLAKE_DEFAULT_CONNECTION_NAME` when launching, **not**
`SNOWFLAKE_CONNECTION_NAME`. No project `.streamlit/secrets.toml` is needed for
this setup. A pre-existing `[connections.snowflake]` section in a Streamlit
secrets file can override the connector-default path; avoid conflicting settings.

`keyring` enables secure local token caching where the operating system and
Snowflake policies allow it. It does not bypass SSO or guarantee zero future
sign-ins. A Linux desktop may also need a supported OS keyring service; without
one, authentication may still work but need repeated sign-ins.

## Run on Windows

### From the repository root

After configuring the connection, copy this as **one whole line**. Change only
`footprint-local` if your connection has a different name. Keep every semicolon:

```powershell
$repo=(Get-Location).Path; $env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="footprint-local"; Set-Location "$repo\apps\streamlit"; & "$repo\.venv\Scripts\python.exe" -m streamlit run "$repo\apps\streamlit\streamlit_app.py" --server.address 127.0.0.1 --server.port 8510 --server.headless true
```

This changes the working directory so Streamlit reads
`apps/streamlit/.streamlit/config.toml` and applies the project theme.

### Restart when your terminal is already in `apps\streamlit`

Do not repeat `Set-Location .\apps\streamlit` from inside that folder. Use:

```powershell
$env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="footprint-local"; & "..\..\.venv\Scripts\python.exe" -m streamlit run ".\streamlit_app.py" --server.address 127.0.0.1 --server.port 8510 --server.headless true
```

### Run the v2 candidate

The v2 marts are built only in the isolated candidate schema
`DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA`. To read them on a **separate
port**, leaving other running dashboards untouched, run this from the repository root as
**one whole line**. It resolves absolute paths first:

```powershell
$repo=(Get-Location).Path; $env:SNOWFLAKE_DEFAULT_CONNECTION_NAME="footprint-local"; $env:FOOTPRINT_DB="DEV_PRESENTATION_AAB"; $env:FOOTPRINT_SCHEMA="CROSSSELL_FOOTPRINT_OPTA"; Set-Location "$repo\apps\streamlit"; & "$repo\.venv\Scripts\python.exe" -m streamlit run "$repo\apps\streamlit\streamlit_app.py" --server.address 127.0.0.1 --server.port 8510 --server.headless true
```

Then open **http://127.0.0.1:8510**. `FOOTPRINT_SCHEMA` stays set in that
terminal; close it, or run `Remove-Item Env:FOOTPRINT_SCHEMA`, before launching
against the default schema again.

### What to expect

1. Wait for the terminal's server-started message and URL.
2. Open **http://127.0.0.1:8510** in a normal browser. Headless mode means Streamlit
   does not open that page automatically.
3. On the first data load, a browser sign-in window may open for Snowflake SSO.
   Complete it and return to the dashboard. An already-valid session can avoid
   a new prompt.
4. **Keep the terminal open.** Closing it or stopping the process stops the app.
5. Stop the server with `Ctrl+C` in the terminal that runs it.

The app binds only to your laptop's loopback interface. Do not expose it to the
network by changing the address to `0.0.0.0` without an appropriate authentication
and access-control design.

## macOS / Linux

The following are Bash/Zsh commands, **not PowerShell**. Python 3.11 must already
be installed. The local setup has been verified on Windows; these equivalent
commands are provided for other systems, not a claim of cross-platform testing.

```bash
git clone --branch optionA https://github.com/aliabbasi-planet/footprint-crosssell.git
cd footprint-crosssell
python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r apps/streamlit/requirements.txt
.venv/bin/python -m pip check
```

Create `~/.snowflake/` if it does not exist, and use a text editor to add the
password-free connection section above to `~/.snowflake/connections.toml`.
Keep the file private to your user. Then, from the repository root:

```bash
cd apps/streamlit
SNOWFLAKE_DEFAULT_CONNECTION_NAME=footprint-local ../../.venv/bin/python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8510 --server.headless true
```

Open http://127.0.0.1:8510 and complete SSO when requested. If you are already in
`apps/streamlit`, omit the `cd` line when restarting.

## Data requirements

Default location: **`DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT`**. The app first
probes `MART_RUN_CONTEXT`. When it has exactly one row, the app pins that row's
`snapshot_id` and `policy_version`, reads the v2 marts and rejects mixed snapshots,
ambiguous run context or unsupported contract versions rather than hiding the error:

| Mart | Purpose |
|---|---|
| `MART_RUN_CONTEXT` | Build, snapshot, policy and data-through context |
| `MART_STEERING_SUMMARY` | One row per merchant; observed, qualified and illustrative values kept apart |
| `MART_VALUE_LEDGER` | One row per economic opportunity and scenario, with gates and withheld reasons |
| `MART_EVIDENCE_READINESS` | Gate status, reason, owner and next action per merchant |

Without a v2 run context the app falls back to the legacy marts:
`MART_FOOTPRINT_COVERAGE` and `MART_COUNTRY_WHITESPACE` (required) and
`MART_OPERATOR_OPPORTUNITIES` (optional, reference only). Legacy mode shows a
warning, labels every value illustrative and unvalidated, hides the legacy
coverage ratios (they divide independent counts) and disables chat.
`MART_MERCHANT_NARRATIVES` is no longer read. To read the v2 candidate, see
[Run the v2 candidate](#run-the-v2-candidate).

### Candidate study marts (Tier B, non-sizing)

Three further tabs surface this release's candidate work. They load independently of
the v2 contract and appear only when these marts exist - set
`FOOTPRINT_SCHEMA=CROSSSELL_FOOTPRINT_OPT15` (see
[Run the v2 candidate](#run-the-v2-candidate)). In any other schema the tabs show a
clear "not available" note and the rest of the dashboard is unaffected.

| Mart | Tab | Purpose |
|---|---|---|
| `MART_LEADGEN_MARKET_GAP_OPT15` | Footprint gap (LEAD_GEN) | Count-based country x vertical market gap over the surveyed LEAD_GEN universe |
| `MART_LEADGEN_MIDMARKET_CROSSSELL_OPT15` | Mid-market cross-sell (LEAD_GEN) | Eligibility-gated brand x country x product cross-sell with AI/third-party wedges |
| `MART_AI_MODE_DISCOVERY_OPT15` | AI-Mode discovery | Merchant-seeded Google AI Mode footprint lane (empty until its SerpAPI key is configured) |

Every row in these marts is `qualifies_for_sizing=false` / `qualification_status=WITHHELD`:
they are counts and signals, never a monetary size, and are never blended with the
Option A sizing marts.

Your configured Snowflake role needs access to these objects and a usable query
warehouse. Ask the data owner to provision access or build missing marts; the
app does not create permissions, schemas or data. A dbt build is a separate data
engineering operation and can run AI generation and incur Snowflake charges.

To read equivalent marts in a different location, set these **non-secret**
variables before launching (and replace the example names):

```powershell
$env:FOOTPRINT_DB="YOUR_DATABASE"
$env:FOOTPRINT_SCHEMA="YOUR_SCHEMA"
```

Bash/Zsh equivalents:

```bash
export FOOTPRINT_DB="YOUR_DATABASE"
export FOOTPRINT_SCHEMA="YOUR_SCHEMA"
```

Restart the server after changing connection settings or target variables. The
names must be unquoted identifiers; anything else is rejected before a query
runs. Data is loaded once per browser session and kept for 10 minutes; use
**Refresh data** in the sidebar to reload. Loading queries Snowflake and uses
warehouse credits. The app never rebuilds marts, and it calls an AI model only
when you send a chat question to a configured agent.

## Optional: Ask the analyst (Cortex Agent chat)

Chat is off unless an agent is configured, and the dashboard works without it.
Set these **non-secret** variables before launching:

| Variable | Meaning |
|---|---|
| `FOOTPRINT_AGENT_FQN` | `DATABASE.SCHEMA.AGENT` with unquoted identifiers. The known unrelated `DEV_PRESENTATION_RT.DATAMART.CROSS_SELL` is explicitly blocked. Configure only an authorized footprint agent. |
| `FOOTPRINT_AGENT_VERSION` | Optional: `LIVE`, `DEFAULT`, `LAST`, `FIRST` or `VERSION$<n>` |
| `FOOTPRINT_AGENT_TIMEOUT_SECONDS` | Optional cancellation threshold, 5 to 900; default 120. Driver cancellation can finish later, so this is not a hard UI deadline. |
| `FOOTPRINT_AGENT_REQUIRED_TOOLS` | Optional comma-separated tool names |
| `FOOTPRINT_AGENT_HOSTED_VERIFIED` | Snowflake-hosted runtime only; leave unset until hosted identity and access are verified |

Questions go through your own authenticated connection (`DATA_AGENT_RUN`). Each
is pinned to the dashboard's snapshot, policy, scenario and filters, and changing
any of them clears the conversation. The app never shows the agent's thinking.
It masks every figure in the agent's prose, and it shows result rows only when
they match rows of the dashboard's own pinned marts; other rows are withheld
with the reason. **Clear chat** and **Reset filters** are separate buttons. Chat
is disabled for legacy marts and, by default, in a Snowflake-hosted runtime.
The offline tests patch the agent call, so they do not show that a live agent
works.

The isolated candidate was separately tested locally for this release, including
an actual in-app question. Use it only with the candidate schema and pinned data:

```powershell
$env:FOOTPRINT_AGENT_FQN="DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPTA.AGENT_FOOTPRINT_ANALYST"
$env:FOOTPRINT_AGENT_VERSION='VERSION$1'
```

The app can show a matched result table while withholding an additional unmatched
explanation table. It keeps the overall answer marked unverified in that case.
The [agent runbook](../../sql/agent/README.md) records smoke-test limits and the
remaining Finance, evidence and hosted-runtime dependencies.

## Verify the installation

From the repository root, these commands require no Snowflake login:

```powershell
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe -c "import streamlit, pandas, altair, snowflake.connector, pyarrow, keyring; print('All app imports OK')"
& .\.venv\Scripts\python.exe -m unittest discover -s apps/streamlit/tests -p "test_*.py" -v
```

On macOS/Linux replace `& .\.venv\Scripts\python.exe` with `.venv/bin/python`.
The tests use synthetic fixtures, mock Snowflake access and a patched agent call;
they never open a connection or call an agent. They check rendering, filters,
scenario selection, the legacy fallback, reset/clear separation, chat gating and
result withholding. They do not validate live figures, sources, database
permissions, SSO or agent behaviour. Streamlit may log
`missing ScriptRunContext` or `No runtime found` during these headless tests,
and one test deliberately logs a load-failure traceback; those messages alone
are not a failed test. Check the final test result.

While the app is running, use a **second terminal** to check server health:

```powershell
curl.exe --fail --show-error --max-time 5 http://127.0.0.1:8510/_stcore/health
```

Use `curl` rather than `curl.exe` on macOS/Linux. The expected body is `ok`.
This confirms the web server is reachable; it does **not** prove Snowflake data
loaded. Open the dashboard and check its visible content too.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `ERR_CONNECTION_REFUSED` | The browser cannot reach a listening server. Check the terminal first; wait for startup and keep it running. Use the printed host/port. If startup failed, report that terminal error, not only the browser message. |
| `File does not exist: streamlit_app.py` | The entry point is in `apps/streamlit`. Use the root launch command above. |
| `Set-Location ... accepts argument '='` | Multiple commands were concatenated without separators. Copy the single-line launch command with every `;` intact. |
| `venv\Scripts\python.exe` is not recognized | The folder is `.venv` with a leading dot. Check your working directory and complete the install step. |
| `streamlit` is not recognized / imports missing | Use the explicit `.venv` Python commands rather than a globally installed `streamlit`. Reinstall from `requirements.txt` and run `pip check`. |
| `No module named pip` in an existing venv | Run that venv's Python with `-m ensurepip --upgrade`, then install requirements. |
| Port 8510 already in use | Choose another free port in the command and URL; do not stop unrelated dashboards. The port does not change automatically. |
| `keyring` missing warning | Reinstall the requirements into the same `.venv` and restart. The secure-local-storage extra and keyring are included. OS keyring or SSO policy issues can still cause repeat sign-ins. |
| Connection entry not found / wrong account | Check the section name in your home `connections.toml` and `SNOWFLAKE_DEFAULT_CONNECTION_NAME`; an IDE connection or CLI config alone is not sufficient. Restart after changes. |
| Database, schema or mart unavailable | Check the configured role and target names with the data owner. Installing more Python packages does not solve missing data or access. |
| Yellow "Legacy marts" warning | `MART_RUN_CONTEXT` is missing or inaccessible. Check the explicit target and access; this warning is not proof that the table is absent. |
| "Chat is disabled: ..." | Read the message: no agent configured, an invalid or forbidden agent name, legacy marts, or an unverified hosted runtime. The dashboard keeps working. |
| Repeated `use_container_width` warnings | Update to the current app; it uses `width="stretch"`. Restart after updating dependencies. |
| SSO request appears to hang | Finish sign-in in your existing browser windows. If there is no prompt, inspect the terminal locally. Do not paste the long authentication URL or tokens into tickets or public logs. |

Before updating an existing checkout, stop its app, preserve your own edits, and
run `git pull --ff-only` on the branch you use. Re-run the requirements install,
`pip check`, and offline tests before restarting. Do not use a hard reset to
resolve a divergent checkout, particularly if it predates the documentation
history cleanup.

## Files and privacy

- `streamlit_app.py`: dashboard, chat tab and SiS/local connection selection.
- `lib/data.py`: v2 probe, snapshot pinning, legacy fallback and per-session cache.
- `lib/metrics.py`: null-safe totals, formatting, exports and the chat result validator.
- `lib/context.py`: filter, scenario and chat session state.
- `lib/agent_client.py`: Cortex Agent client (fail-closed answer parsing).
- `requirements.txt`: local Python dependencies, including SSO-cache support.
- `tests/`: offline tests; fixtures are synthetic, not external research data.
- `.streamlit/config.toml`: project theme.
- `environment.yml`: separate Snowflake warehouse-runtime package specification.
- `snowflake.yml`: separate Snowflake container-runtime deployment manifest.

`.venv/`, local Streamlit secrets, `docs/`, and `external-docs/` are git-ignored.
The private document folders are not part of installation or test requirements.
Never commit connection credentials, authentication URLs, cached tokens or keys.

## Snowflake-hosted deployment

Running `streamlit run` locally does **not** deploy the app to Snowflake.

The existing `snowflake.yml` describes the container-runtime deployment and
still has an account-specific `compute_pool` placeholder. Do not run it as-is:
a deployment owner must resolve the pool and privileges, confirm available
runtime/package versions support the app, verify all listed artifacts, and then
use the Snowflake deployment workflow. The local `requirements.txt` is not in
its artifacts list; adding a pip dependency file to those artifacts introduces
additional package-resolution and external-access requirements.

`environment.yml` is for the separate Snowflake warehouse-runtime route. It is
not read by local `pip`, `uv`, or `streamlit run`. This local installation guide
does not claim a hosted deployment has been executed or verified.
