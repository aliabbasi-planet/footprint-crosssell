"""Batched European-country benchmark workflow builder.

Run:  python src/footprint_opt15/n8n/build_benchmark_eu_workflow.py
Writes fp_benchmark_eu_discovery.json next to this file.

This workflow asks about ~10 European countries per question (batched):
  "How many {brand} {location_type} are in each of: France, Germany, UK...?"

80 jobs (20 brands × 4 batches of ~10 countries), 1 SerpApi call each.
The country list is in the TEXT_QUERY column of each job row.
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"
RAW_TABLE = f"{SCHEMA}.LANDING_AI_MODE_RAW"
SIGNAL_TABLE = f"{SCHEMA}.LANDING_AI_MODE_SIGNAL"
RUNS_TABLE = f"{SCHEMA}.AI_MODE_RUNS"
JOBS_TABLE = f"{SCHEMA}.FOOTPRINT_DISCOVERY_JOBS"
BRANDS_TABLE = f"{SCHEMA}.BENCHMARK_BRANDS"

RAW_COLS = [
    "ai_run_id", "job_id", "merchant", "brand_key", "country", "enterprise_flag",
    "question_kind", "question", "engine", "answer_markdown", "answer_text",
    "references_json", "citation_count", "ai_mode_url", "search_id", "dq_flags",
    "raw_payload",
]
SIGNAL_COLS = [
    "ai_run_id", "job_id", "merchant", "brand_key", "country", "signal_type",
    "product_family", "signal_key", "value_number", "value_text", "value_unit",
    "source_url", "citation_title", "snippet", "confidence", "method",
    "as_of_period", "dq_flags",
]

# ---------------------------------------------------------------------------
# Build questions: one batched multi-country question per job
# ---------------------------------------------------------------------------
JS_BUILD_QUESTIONS = r"""// Batched European variant: asks about ~10 countries in one question.
// The country list comes from TEXT_QUERY column (e.g. "FRANCE, GERMANY, UK, ...").
const runId = $('Set run_id').first().json.run_id;

function brandKey(name){ return String(name || '').toUpperCase().replace(/[^A-Z0-9]+/g, ' ').trim(); }

const out = [];
for (const item of $input.all()){
  const j = item.json;
  const merchant   = String(j.merchant   ?? j.MERCHANT   ?? '').trim();
  const batchLabel = String(j.country    ?? j.COUNTRY    ?? '').trim();
  const countryList= String(j.text_query ?? j.TEXT_QUERY ?? '').trim();
  const jobId      = j.job_id   ?? j.JOB_ID   ?? null;
  const entFlag    = j.enterprise_flag ?? j.ENTERPRISE_FLAG ?? null;
  const locType    = String(j.location_type ?? j.LOCATION_TYPE ?? 'stores, outlets or locations').trim();
  const domain     = String(j.domain ?? j.DOMAIN ?? '').trim();
  const domainHint = domain ? ` (official website: ${domain})` : '';

  if (!countryList) continue;

  const question = `How many ${merchant} ${locType} are currently open and operating in EACH of the following European countries? `
    + `Countries: ${countryList}. `
    + `For EACH country listed, give the EXACT number of physical ${locType} currently operating. `
    + `Present your answer as a NUMBERED LIST in this exact format:\n`
    + `1. Country Name — Number of ${locType}\n`
    + `2. Country Name — Number of ${locType}\n`
    + `(and so on for every country listed above)\n\n`
    + `Rules:\n`
    + `- If ${merchant}${domainHint} has ZERO presence in a country, write: Country Name — 0\n`
    + `- Do NOT skip any country from the list above — every country MUST appear in your answer\n`
    + `- Do NOT confuse the number of rooms or units with the number of physical locations/properties\n`
    + `- Include ALL formats: company-owned, franchised, licensed, managed\n`
    + `- If ${merchant} operates under sub-brands, give the combined total per country\n`
    + `- Cite a source URL for every non-zero number`;

  out.push({ json: {
    run_id: runId, job_id: jobId, merchant, brand_key: brandKey(merchant),
    country: batchLabel, enterprise_flag: entFlag,
    question_kind: 'FOOTPRINT_EU_BATCH',
    question, engine: 'google_ai_mode',
    gl: null, hl: 'en', location: null,
    region_code: null, search_area: null,
    country_list: countryList,
  }});
}
return out;
"""

# ---------------------------------------------------------------------------
# Parse: extract per-country counts from the batched answer
# ---------------------------------------------------------------------------
JS_PARSE_AND_GATE = r"""// Parse batched multi-country answer.
// Looks for patterns like "France — 250" or "France: 250" or "France - 250 hotels"
const NOUNS = ["coffee shops","coffee shop","locations","location","outlets","outlet",
  "restaurants","restaurant","properties","property","branches","branch","stores","store",
  "hotels","hotel","cafes","cafe","shops","shop","sites","site","bars","bar","kiosks","kiosk",
  "boutiques","boutique","resorts","resort","clubs","club"];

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
    const url = r.link || r.url;
    if(!url || seen.has(url)) continue;
    seen.add(url);
    out.push({ index: r.index ?? null, url, title: r.title ?? null, source: r.source ?? null });
  }
  return out;
}
function toInt(raw){
  const d = String(raw||'').replace(/[,\s]/g,'').replace(/\.(\d{3})/, '$1');
  if (/^\d+$/.test(d) && d.length <= 6) return parseInt(d, 10);
  // handle "~250" or "approximately 250"
  const m2 = String(raw||'').match(/(\d[\d,]*)/);
  if (m2) { const v = m2[1].replace(/,/g,''); if (/^\d+$/.test(v) && v.length<=6) return parseInt(v,10); }
  return null;
}

const builds = $('Build questions').all();
const inputs = $input.all();
const out = [];

for(let idx=0; idx<inputs.length; idx++){
  const ctx = (builds[idx] && builds[idx].json) ? builds[idx].json : {};
  const payload = inputs[idx].json || {};
  const meta = payload.search_metadata || {};
  const text = answerText(payload);
  const md = payload.reconstructed_markdown ?? null;
  const references = refList(payload);
  const answer = text || (md || '');
  const createdAt = meta.created_at || null;
  const asOf = (createdAt && /^\d{4}-\d{2}-\d{2}/.test(createdAt)) ? createdAt.slice(0,10)
             : new Date().toISOString().slice(0,10);
  const flags = [];
  if(!answer) flags.push('EMPTY_ANSWER');
  if(!references.length) flags.push('NO_CITATIONS');

  const raw = {
    job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null, brand_key: ctx.brand_key ?? null,
    country: ctx.country ?? null, enterprise_flag: ctx.enterprise_flag ?? null,
    question_kind: ctx.question_kind ?? 'FOOTPRINT_EU_BATCH',
    question: ctx.question ?? null,
    engine: ctx.engine ?? 'google_ai_mode', answer_markdown: md, answer_text: text,
    references_json: JSON.stringify(references), citation_count: references.length,
    ai_mode_url: meta.google_ai_mode_url || null, search_id: meta.id || null,
    dq_flags: flags.length ? flags.join('|') : null,
    raw_payload: JSON.stringify(payload).slice(0, 1000000),
  };

  // Extract per-country counts from the answer
  const ref0 = references[0] || null;
  const signals = [];
  const countryList = String(ctx.country_list || '').split(',').map(s=>s.trim()).filter(Boolean);

  // Pattern: "Country Name — 123" or "Country Name: 123" or "Country Name - 123 hotels"
  // Also matches "1. Country Name — 123"
  for (const ctry of countryList){
    const esc = ctry.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    // try multiple patterns
    const patterns = [
      new RegExp(esc + '\\s*[—–\\-:]\\s*(?:approximately\\s+|~)?([0-9][0-9,\\.\\s]*)', 'i'),
      new RegExp(esc + '\\s*[—–\\-:]\\s*(?:0|zero|none|no presence)', 'i'),
      new RegExp('([0-9][0-9,]*)[+]?\\s+(?:in\\s+)?' + esc, 'i'),
    ];

    let found = false;
    for (const re of patterns){
      const m = re.exec(answer);
      if (m) {
        if (m[0].toLowerCase().match(/\b(0|zero|none|no presence)\b/)) {
          signals.push({
            job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null,
            brand_key: ctx.brand_key ?? null, country: ctry,
            signal_type: 'FOOTPRINT_COUNT', product_family: null,
            signal_key: 'ALL', value_number: 0, value_text: null,
            value_unit: 'zero_presence',
            source_url: ref0 ? ref0.url : null,
            citation_title: ref0 ? ref0.title : null,
            snippet: m[0].slice(0,500), confidence: 0.6,
            method: 'AI_MODE_SYNTHESIS', as_of_period: asOf, dq_flags: null,
          });
          found = true; break;
        }
        const val = toInt(m[1]);
        if (val !== null && val < 50000) {
          signals.push({
            job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null,
            brand_key: ctx.brand_key ?? null, country: ctry,
            signal_type: 'FOOTPRINT_COUNT', product_family: null,
            signal_key: 'ALL', value_number: val, value_text: null,
            value_unit: 'locations_candidate',
            source_url: ref0 ? ref0.url : null,
            citation_title: ref0 ? ref0.title : null,
            snippet: m[0].slice(0,500), confidence: 0.5,
            method: 'AI_MODE_SYNTHESIS', as_of_period: asOf, dq_flags: null,
          });
          found = true; break;
        }
      }
    }
    if (!found) {
      // country was in the question but no match found in answer
      signals.push({
        job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null,
        brand_key: ctx.brand_key ?? null, country: ctry,
        signal_type: 'FOOTPRINT_COUNT', product_family: null,
        signal_key: 'ALL', value_number: null, value_text: 'NOT_FOUND_IN_ANSWER',
        value_unit: null,
        source_url: ref0 ? ref0.url : null,
        citation_title: ref0 ? ref0.title : null,
        snippet: null, confidence: 0.0,
        method: 'AI_MODE_SYNTHESIS', as_of_period: asOf, dq_flags: 'COUNTRY_NOT_PARSED',
      });
    }
  }

  out.push({ json: { raw, signals } });
}
return out;
"""

# ---------------------------------------------------------------------------
# Build RAW MERGE
# ---------------------------------------------------------------------------
JS_BUILD_RAW_MERGE = (
    "const target = '" + RAW_TABLE + "';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(RAW_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = $input.all().map(i=>i.json.raw)\n"
    "  .filter(r=>r && r.job_id!==null && r.job_id!==undefined && r.question_kind);\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no raw rows */', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', ');\n"
    "const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.ai_run_id=s.ai_run_id AND t.job_id=s.job_id AND t.question_kind=s.question_kind `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

# ---------------------------------------------------------------------------
# Build SIGNAL MERGE — per-country signals (multiple per job)
# ---------------------------------------------------------------------------
JS_BUILD_SIGNAL_MERGE = (
    "const target = '" + SIGNAL_TABLE + "';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(SIGNAL_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = [];\n"
    "for(const it of $input.all()){ for(const s of (it.json.signals||[])){ if(s) rows.push(s); } }\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no signal rows */', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', ');\n"
    "const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.ai_run_id=s.ai_run_id AND t.job_id=s.job_id AND t.signal_type=s.signal_type `\n"
    "  + `AND COALESCE(t.country,'')=COALESCE(s.country,'') AND t.signal_key=s.signal_key `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

RUN_ID_EXPR = "{{ $('Set run_id').first().json.run_id }}"

GET_JOBS_SQL = (
    "SELECT j.job_id, j.merchant, j.country, j.region_code, j.text_query,\n"
    "       j.enterprise_flag, b.location_type, b.domain, b.priority_country\n"
    f"FROM {JOBS_TABLE} j\n"
    f"JOIN {BRANDS_TABLE} b ON UPPER(j.merchant) = UPPER(b.brand)\n"
    "WHERE j.country_basis = 'BENCHMARK_EU' AND j.status = 'APPROVED'\n"
    "ORDER BY j.merchant, j.country"
)
START_RUN_SQL = (
    f"INSERT INTO {RUNS_TABLE} (ai_run_id, engine, jobs_requested, status)\n"
    f"VALUES ('{RUN_ID_EXPR}', 'google_ai_mode', "
    "{{ $('Get Approved Jobs').all().length }}, 'RUNNING')"
)
COMPLETE_RUN_SQL = (
    f"UPDATE {RUNS_TABLE} t\n"
    f"SET t.jobs_processed   = r.jp,\n"
    f"    t.questions_asked  = r.qa,\n"
    f"    t.api_calls        = r.ac,\n"
    f"    t.signals_grounded = COALESCE(g.sg, 0),\n"
    f"    t.signals_withheld = r.sw,\n"
    f"    t.est_cost_usd     = r.ec,\n"
    "    t.ended_at         = CURRENT_TIMESTAMP(),\n"
    "    t.status           = 'COMPLETE'\n"
    "FROM (\n"
    "    SELECT COUNT(DISTINCT job_id) AS jp, COUNT(*) AS qa, COUNT(*) AS ac,\n"
    "           SUM(IFF(dq_flags LIKE '%NO_CITATIONS%', 1, 0)) AS sw,\n"
    "           COUNT(*) * 0.02 AS ec\n"
    f"    FROM {RAW_TABLE}\n"
    f"    WHERE ai_run_id = '{RUN_ID_EXPR}'\n"
    ") r\n"
    "CROSS JOIN (\n"
    "    SELECT COUNT(*) AS sg\n"
    f"    FROM {SIGNAL_TABLE}\n"
    f"    WHERE ai_run_id = '{RUN_ID_EXPR}'\n"
    ") g\n"
    f"WHERE t.ai_run_id = '{RUN_ID_EXPR}'"
)
MARK_DONE_SQL = (
    f"UPDATE {JOBS_TABLE}\n"
    f"SET status = 'DONE', run_id = '{RUN_ID_EXPR}'\n"
    "WHERE status = 'APPROVED' AND country_basis = 'BENCHMARK_EU'"
)
CORTEX_EXTRACT_SQL = (
    f"CALL {SCHEMA}.SP_AI_MODE_EXTRACT('{RUN_ID_EXPR}', 'claude-sonnet-4-6', 0, FALSE)"
)
CORTEX_COUNTBASIS_SQL = (
    f"CALL {SCHEMA}.SP_AI_MODE_COUNT_BASIS('{RUN_ID_EXPR}', 'claude-sonnet-4-6', 0)"
)

SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}


def _node(node_id, name, node_type, type_version, position, parameters,
          credentials=None, execute_once=False):
    node = {"id": node_id, "name": name, "type": node_type, "typeVersion": type_version,
            "position": position, "parameters": parameters}
    if credentials:
        node["credentials"] = credentials
    if execute_once:
        node["executeOnce"] = True
    return node


def build() -> dict:
    nodes = [
        _node("e_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("e_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [440, 300], {
            "assignments": {"assignments": [{"id": "a_runid", "name": "run_id", "type": "string",
                "value": "={{ 'bm-eu-' + $now.format('yyyyLLdd-HHmmss') }}"}]}, "options": {}}),
        _node("e_getjobs", "Get Approved Jobs", "n8n-nodes-base.snowflake", 1, [640, 300], {
            "operation": "executeQuery", "query": GET_JOBS_SQL}, credentials=SNOWFLAKE_CRED),
        _node("e_startrun", "Start run", "n8n-nodes-base.snowflake", 1, [840, 140], {
            "operation": "executeQuery", "query": "=" + START_RUN_SQL},
            credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("e_loop", "Loop Over Jobs", "n8n-nodes-base.splitInBatches", 3, [1040, 300], {
            "batchSize": 1, "options": {}}),
        _node("e_buildq", "Build questions", "n8n-nodes-base.code", 2, [1260, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_QUESTIONS}),
        _node("e_http", "SerpApi AI Mode", "n8n-nodes-base.httpRequest", 4.2, [1460, 400], {
            "method": "GET", "url": "https://serpapi.com/search.json", "sendQuery": True,
            "queryParameters": {"parameters": [
                {"name": "engine", "value": "google_ai_mode"},
                {"name": "q", "value": "={{ $json.question }}"},
                {"name": "hl", "value": "={{ $json.hl || 'en' }}"},
            ]}, "authentication": "genericCredentialType", "genericAuthType": "httpQueryAuth",
            "options": {"response": {"response": {"responseFormat": "json"}}}},
            credentials={"httpQueryAuth": {"id": "REPLACE_ME", "name": "SerpApi key (api_key query param)"}}),
        _node("e_parse", "Parse + gate signals", "n8n-nodes-base.code", 2, [1660, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_PARSE_AND_GATE}),
        _node("e_rawsql", "Build RAW MERGE", "n8n-nodes-base.code", 2, [1860, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_RAW_MERGE}),
        _node("e_rawmerge", "MERGE raw", "n8n-nodes-base.snowflake", 1, [2060, 400], {
            "operation": "executeQuery", "query": "={{ $json.sql }}"}, credentials=SNOWFLAKE_CRED),
        _node("e_sigsql", "Build SIGNAL MERGE", "n8n-nodes-base.code", 2, [2260, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_SIGNAL_MERGE}),
        _node("e_sigmerge", "MERGE signals", "n8n-nodes-base.snowflake", 1, [2460, 400], {
            "operation": "executeQuery", "query": "={{ $json.sql }}"}, credentials=SNOWFLAKE_CRED),
        _node("e_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1260, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL},
            credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("e_done", "Mark jobs DONE", "n8n-nodes-base.snowflake", 1, [1460, 180], {
            "operation": "executeQuery", "query": "=" + MARK_DONE_SQL},
            credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("e_cortex", "Cortex extract facts", "n8n-nodes-base.snowflake", 1, [1660, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_EXTRACT_SQL},
            credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("e_countbasis", "Cortex count_basis", "n8n-nodes-base.snowflake", 1, [1860, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_COUNTBASIS_SQL},
            credentials=SNOWFLAKE_CRED, execute_once=True),
    ]
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get Approved Jobs", "type": "main", "index": 0}]]},
        "Get Approved Jobs": {"main": [[
            {"node": "Loop Over Jobs", "type": "main", "index": 0},
            {"node": "Start run", "type": "main", "index": 0}]]},
        "Loop Over Jobs": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],
            [{"node": "Build questions", "type": "main", "index": 0}]]},
        "Build questions": {"main": [[{"node": "SerpApi AI Mode", "type": "main", "index": 0}]]},
        "SerpApi AI Mode": {"main": [[{"node": "Parse + gate signals", "type": "main", "index": 0}]]},
        "Parse + gate signals": {"main": [[{"node": "Build RAW MERGE", "type": "main", "index": 0}]]},
        "Build RAW MERGE": {"main": [[{"node": "MERGE raw", "type": "main", "index": 0}]]},
        "MERGE raw": {"main": [[{"node": "Build SIGNAL MERGE", "type": "main", "index": 0}]]},
        "Build SIGNAL MERGE": {"main": [[{"node": "MERGE signals", "type": "main", "index": 0}]]},
        "MERGE signals": {"main": [[{"node": "Loop Over Jobs", "type": "main", "index": 0}]]},
        "Complete run": {"main": [[{"node": "Mark jobs DONE", "type": "main", "index": 0}]]},
        "Mark jobs DONE": {"main": [[{"node": "Cortex extract facts", "type": "main", "index": 0}]]},
        "Cortex extract facts": {"main": [[{"node": "Cortex count_basis", "type": "main", "index": 0}]]},
    }
    return {"name": "fp_benchmark_eu_discovery", "nodes": nodes, "connections": connections,
            "active": False, "settings": {"executionOrder": "v1"}, "pinData": {},
            "meta": {"templateCredsSetupCompleted": False},
            "tags": [{"name": "footprint-option15"}, {"name": "benchmark-eu"}]}


def main() -> None:
    out_path = Path(__file__).with_name("fp_benchmark_eu_discovery.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")

if __name__ == "__main__":
    main()
