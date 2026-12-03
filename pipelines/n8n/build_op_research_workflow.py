"""Build the n8n `operator_discovery` workflow for the Operator Intelligence study.

Run:  python src/footprint_intel/n8n/build_op_research_workflow.py
Writes operator_discovery.json next to this file, ready to import into n8n.

SEPARATE researcher lane for EXTERNAL operator / franchisee discovery (25 brands x 21
markets). Mirrors build_fi_research_workflow.py but is simpler: it does NOT do numeric
citation-confirmation — operator extraction + citation-gating happen Snowflake-side in
SP_OP_EXTRACT (Verifier) and corroboration/authority in SP_OP_RECONCILE (Adjudicator).
Per run it:
  1. PULLS APPROVED jobs from RESEARCH_OPERATOR_JOBS (the Cortex Planner SP_OP_PLAN wrote
     the exact localized, official-source-biased `query` + `engine` per job).
  2. For each job calls ONE SerpApi engine (google_ai_mode | google), no_cache=true.
  3. Captures the answer text/markdown + references[] and bulk-MERGEs them into
     LANDING_OPERATOR_RAW (idempotent). Flags ABSTAINED_OPERATOR when no citation.
  4. Logs the run (RESEARCH_OPERATOR_RUNS), marks jobs DONE, and fires SP_OP_EXTRACT.

Credentials are n8n credential references (placeholders here); NEVER hard-code keys:
  * SerpApi   -> "serpApi" predefined credential.
  * Snowflake -> "snowflakeApi" credential (EEA warehouse, FI-scoped service role).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# ---- Snowflake contract (operator study objects). Config-driven via
#      FOOTPRINT_CORE_DB / FOOTPRINT_SCHEMA so the generated workflow targets
#      your own workspace; defaults match the reference layout. ----
SCHEMA = f"{os.environ.get('FOOTPRINT_CORE_DB', 'DEV_CORE_AAB')}.{os.environ.get('FOOTPRINT_SCHEMA', 'FOOTPRINT_ENTERPRISE')}"
JOBS_TABLE = f"{SCHEMA}.RESEARCH_OPERATOR_JOBS"
RAW_TABLE = f"{SCHEMA}.LANDING_OPERATOR_RAW"
RUNS_TABLE = f"{SCHEMA}.RESEARCH_OPERATOR_RUNS"
EXTRACT_PROC = f"{SCHEMA}.SP_OP_EXTRACT"

# Tuning knobs
SPLIT_BATCH = 10         # jobs per Snowflake MERGE call
HTTP_INTERVAL = 1200     # ms between SerpApi requests (throttle, stay under cap)

# LANDING_OPERATOR_RAW column order (run_id prepended by the MERGE builder).
RAW_COLS = [
    "run_id", "job_id", "brand", "country", "engine", "question_kind", "query",
    "answer_markdown", "answer_text", "references_json", "citation_count",
    "result_url", "search_id", "dq_flags", "raw_payload",
]

# ============================================================================
# Code node 1 — Build request: Planner-authored query + locale/engine params.
# ============================================================================
JS_BUILD_REQUEST = r"""// One item per job. The Planner (SP_OP_PLAN) already wrote the exact `query` and
// `engine`; this node only adds locale hints (gl/hl). No question text is invented here.
const runId = $('Set run_id').first().json.run_id;
const HL_BY_REGION = { AT:'de',BE:'nl',CZ:'cs',DK:'da',FI:'fi',FR:'fr',DE:'de',GR:'el',
  IS:'is',IE:'en',IT:'it',LU:'fr',MC:'fr',NL:'nl',NO:'no',PL:'pl',PT:'pt',ES:'es',
  SE:'sv',CH:'de',GB:'en' };
const out = [];
for (const item of $input.all()){
  const j = item.json;
  const brand   = String(j.brand ?? j.BRAND ?? '').trim();
  const country = String(j.country ?? j.COUNTRY ?? '').trim();
  const jobId   = j.job_id ?? j.JOB_ID ?? null;
  const engine  = String(j.engine ?? j.ENGINE ?? 'google_ai_mode').trim();
  const kind    = String(j.question_kind ?? j.QUESTION_KIND ?? 'OPERATOR_DISCOVERY').trim();
  const query   = String(j.query ?? j.QUERY ?? '').trim();
  const region  = String(j.region_code ?? j.REGION_CODE ?? '').trim().toUpperCase();
  const gl = region ? region.toLowerCase() : null;
  const hl = HL_BY_REGION[region] || 'en';
  out.push({ json: {
    run_id: runId, job_id: jobId, brand, country, engine, question_kind: kind, query,
    gl, hl, num: (engine === 'google') ? 10 : null,
  }});
}
return out;
"""

# ============================================================================
# Code node 2 — Parse operator answer: capture answer + references[] per engine.
# No numeric confirm (verification is Snowflake-side). Flag ABSTAINED_OPERATOR when
# the answer carries no citation (nothing verifiable for the Verifier to gate on).
# ============================================================================
JS_PARSE_OPERATOR = r"""// Index-paired 1:1 to 'Build request'. Capture answer text/markdown + references[].
function blockText(b){
  if(!b || typeof b!=='object') return '';
  const parts=[];
  if(b.snippet) parts.push(String(b.snippet));
  for(const it of (b.list||[])){
    if(it && typeof it==='object'){
      if(it.title) parts.push(String(it.title));
      for(const inner of (it.text_blocks||[])) parts.push(blockText(inner));
      if(it.snippet) parts.push(String(it.snippet));
    }
  }
  return parts.filter(Boolean).join('\n');
}
function answerText(p){ return (p.text_blocks||[]).map(blockText).join('\n').trim(); }
function refList(p){
  const out=[], seen=new Set();
  for(const r of (p.references||[])){
    if(!r || typeof r!=='object') continue;
    const url = r.link || r.url; if(!url || seen.has(url)) continue;
    seen.add(url); out.push({ index:r.index??null, url, title:r.title??null, source:r.source??null });
  }
  return out;
}

const builds = $('Build request').all();
const inputs = $input.all();
const out = [];
for(let idx=0; idx<inputs.length; idx++){
  const ctx = (builds[idx] && builds[idx].json) ? builds[idx].json : {};
  const payload = inputs[idx].json || {};
  const meta = payload.search_metadata || {};
  const engine = ctx.engine || 'google_ai_mode';
  const flags = [];
  let answerMd = null, answerTxt = null, references = [], resultUrl = null, rawPayload = null;

  if(engine === 'google'){
    const org = payload.organic_results || [];
    const parts = [];
    for(const r of org){ if(r && (r.snippet||r.title)) parts.push(String(r.title||'')+' — '+String(r.snippet||'')); }
    answerTxt = parts.join('\n').slice(0, 20000);
    references = org.filter(r=>r && r.link).map(r=>({ url:r.link, title:r.title??null, source:r.source??null }));
    resultUrl = (payload.search_metadata||{}).google_url || null;
    rawPayload = JSON.stringify({ organic:(org||[]).slice(0,10) }).slice(0,1000000);
  } else {   // google_ai_mode
    answerTxt = answerText(payload);
    answerMd  = payload.reconstructed_markdown ?? null;
    references = refList(payload);
    resultUrl = meta.google_ai_mode_url || null;
    rawPayload = JSON.stringify(payload).slice(0,1000000);
  }

  const answer = answerTxt || (answerMd || '');
  if(!answer) flags.push('EMPTY_ANSWER');
  if(!references.length){ flags.push('NO_CITATIONS'); flags.push('ABSTAINED_OPERATOR'); }

  const raw = {
    job_id: ctx.job_id ?? null, brand: ctx.brand ?? null, country: ctx.country ?? null,
    engine, question_kind: ctx.question_kind ?? 'OPERATOR_DISCOVERY', query: ctx.query ?? null,
    answer_markdown: answerMd, answer_text: answerTxt,
    references_json: JSON.stringify(references), citation_count: references.length,
    result_url: resultUrl, search_id: meta.id || null,
    dq_flags: flags.length ? flags.join('|') : null, raw_payload: rawPayload,
  };
  out.push({ json: { raw } });
}
return out;
"""


# ---- MERGE builder (idempotent bulk upsert) ----
def _merge_js(target: str, cols: list[str], src_expr: str, on_keys: list[str]) -> str:
    on = " AND ".join(f"t.{k}=s.{k}" for k in on_keys)
    return (
        f"// Idempotent bulk MERGE into {target}. Reads per-job bundles from 'Parse operator answer'.\n"
        f"const target = '{target}';\n"
        "const runId = $('Set run_id').first().json.run_id;\n"
        f"const COLS = {json.dumps(cols)};\n"
        "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
        "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
        f"const rows = {src_expr};\n"
        "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no rows */', rows: 0 } }]; }\n"
        "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
        "const cols = COLS.join(', ');\n"
        "const src = COLS.map(c=>'s.'+c).join(', ');\n"
        "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
        f"  + `ON {on} `\n"
        "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
        "return [{ json: { sql, rows: rows.length } }];\n"
    )


JS_BUILD_RAW_MERGE = _merge_js(
    RAW_TABLE, RAW_COLS,
    "$('Parse operator answer').all().map(i=>i.json.raw).filter(r=>r && r.job_id!==null && r.job_id!==undefined)",
    ["run_id", "job_id", "question_kind", "engine"],
)

# ---- Snowflake SQL ----
RUN_ID = "{{ $('Set run_id').first().json.run_id }}"

GET_JOBS_SQL = (
    "SELECT job_id, brand, country, engine, question_kind, query, region_code, search_area\n"
    f"FROM {JOBS_TABLE}\n"
    "WHERE status = 'APPROVED'\n"
    "ORDER BY priority DESC NULLS LAST, brand, country"
)
START_RUN_SQL = (
    f"INSERT INTO {RUNS_TABLE} (run_id, jobs_requested, status)\n"
    f"VALUES ('{RUN_ID}', {{{{ $('Get Approved Jobs').all().length }}}}, 'RUNNING')"
)
COMPLETE_RUN_SQL = (
    f"UPDATE {RUNS_TABLE} t\n"
    "SET t.jobs_processed = r.jp, t.api_calls = r.ac, t.facts_landed = 0,\n"
    "    t.est_cost_usd = r.ec, t.ended_at = CURRENT_TIMESTAMP(), t.status = 'COMPLETE'\n"
    "FROM (\n"
    "    SELECT COUNT(DISTINCT job_id) AS jp, COUNT(*) AS ac, COUNT(*) * 0.02 AS ec\n"
    f"    FROM {RAW_TABLE} WHERE run_id = '{RUN_ID}'\n"
    ") r\n"
    f"WHERE t.run_id = '{RUN_ID}'"
)
MARK_DONE_SQL = (
    f"UPDATE {JOBS_TABLE}\n"
    f"SET status = 'DONE', run_id = '{RUN_ID}'\n"
    "WHERE status = 'APPROVED'"
)
# Snowflake-side Verifier (Cortex AI_COMPLETE) runs HERE at ingestion, never in n8n.
CORTEX_EXTRACT_SQL = f"CALL {EXTRACT_PROC}('{RUN_ID}', 'claude-sonnet-4-5')"

SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake FI (EEA service role)"}}


def _node(node_id, name, node_type, type_version, position, parameters,
          credentials=None, execute_once=False):
    node = {
        "id": node_id, "name": name, "type": node_type, "typeVersion": type_version,
        "position": position, "parameters": parameters,
    }
    if credentials:
        node["credentials"] = credentials
    if execute_once:
        node["executeOnce"] = True
    return node


def build() -> dict:
    nodes = [
        _node("n_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("n_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [440, 300], {
            "assignments": {"assignments": [{
                "id": "a_runid", "name": "run_id", "type": "string",
                "value": "={{ 'op-' + $now.format('yyyyLLdd-HHmmss') }}",
            }]},
            "options": {},
        }),
        _node("n_getjobs", "Get Approved Jobs", "n8n-nodes-base.snowflake", 1, [640, 300], {
            "operation": "executeQuery", "query": GET_JOBS_SQL,
        }, credentials=SNOWFLAKE_CRED),
        _node("n_startrun", "Start run", "n8n-nodes-base.snowflake", 1, [840, 140], {
            "operation": "executeQuery", "query": "=" + START_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_loop", "Loop Over Jobs", "n8n-nodes-base.splitInBatches", 3, [1040, 300], {
            "batchSize": SPLIT_BATCH, "options": {},
        }),
        _node("n_buildreq", "Build request", "n8n-nodes-base.code", 2, [1260, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_REQUEST,
        }),
        _node("n_http", "SerpApi call", "n8n-nodes-base.httpRequest", 4.2, [1460, 420], {
            "method": "GET",
            "url": "https://serpapi.com/search.json",
            "sendQuery": True,
            "queryParameters": {"parameters": [
                {"name": "engine", "value": "={{ $json.engine }}"},
                {"name": "q", "value": "={{ $json.query }}"},
                {"name": "gl", "value": "={{ $json.gl || undefined }}"},
                {"name": "hl", "value": "={{ $json.hl || undefined }}"},
                {"name": "num", "value": "={{ $json.num || undefined }}"},
                {"name": "no_cache", "value": "false"},
            ]},
            "authentication": "predefinedCredentialType",
            "nodeCredentialType": "serpApi",
            "options": {
                "response": {"response": {"responseFormat": "json", "neverError": True}},
                "batching": {"batch": {"batchSize": 1, "batchInterval": HTTP_INTERVAL}},
                "timeout": 60000,
            },
        }, credentials={"serpApi": {"id": "REPLACE_ME", "name": "SerpApi account"}}),
        _node("n_parse", "Parse operator answer", "n8n-nodes-base.code", 2, [1660, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_PARSE_OPERATOR,
        }),
        _node("n_rawsql", "Build RAW MERGE", "n8n-nodes-base.code", 2, [1860, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_RAW_MERGE,
        }),
        _node("n_rawmerge", "MERGE raw", "n8n-nodes-base.snowflake", 1, [2060, 420], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1260, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_done", "Mark jobs DONE", "n8n-nodes-base.snowflake", 1, [1460, 180], {
            "operation": "executeQuery", "query": "=" + MARK_DONE_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_cortex", "Cortex extract operators", "n8n-nodes-base.snowflake", 1, [1660, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_EXTRACT_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
    ]

    for _n in nodes:
        if _n["name"] == "SerpApi call":
            _n["retryOnFail"] = False
            _n["onError"] = "continueRegularOutput"

    # splitInBatches v3: output 0 = 'done', output 1 = 'loop'.
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get Approved Jobs", "type": "main", "index": 0}]]},
        "Get Approved Jobs": {"main": [[
            {"node": "Loop Over Jobs", "type": "main", "index": 0},
            {"node": "Start run", "type": "main", "index": 0},
        ]]},
        "Loop Over Jobs": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],    # output 0 = done
            [{"node": "Build request", "type": "main", "index": 0}],   # output 1 = loop
        ]},
        "Build request": {"main": [[{"node": "SerpApi call", "type": "main", "index": 0}]]},
        "SerpApi call": {"main": [[{"node": "Parse operator answer", "type": "main", "index": 0}]]},
        "Parse operator answer": {"main": [[{"node": "Build RAW MERGE", "type": "main", "index": 0}]]},
        "Build RAW MERGE": {"main": [[{"node": "MERGE raw", "type": "main", "index": 0}]]},
        "MERGE raw": {"main": [[{"node": "Loop Over Jobs", "type": "main", "index": 0}]]},
        "Complete run": {"main": [[{"node": "Mark jobs DONE", "type": "main", "index": 0}]]},
        "Mark jobs DONE": {"main": [[{"node": "Cortex extract operators", "type": "main", "index": 0}]]},
    }

    return {
        "name": "operator_discovery",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "operator-intel"}],
    }


def main() -> None:
    out_path = Path(__file__).with_name("operator_discovery.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
