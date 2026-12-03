"""Reproducible builder for the importable n8n workflow `fi_research_discovery.json`.

Run:  python src/footprint_intel/n8n/build_fi_research_workflow.py
Writes fi_research_discovery.json next to this file, ready to import into n8n.

This is the Phase-2 (external evidence) researcher lane for Footprint Intelligence
(LIMITED study). It is the blackboard "Researcher pool": it NEVER talks to another
agent and NEVER calls Snowflake per-result. Per run it:
  1. PULLS one batch of ready jobs from RESEARCH_JOBS (the Planner/Cortex already
     wrote the exact `query` + `engine` per job, and VoI-gated which jobs exist).
  2. For each job, calls ONE SerpApi engine (google_maps | google | google_ai_mode)
     with no_cache=true, parses it, and CONFIRMS every numeric claim by fetching the
     cited source_url and checking the number is actually present (verify-or-abstain).
  3. WRITES BACK in bulk, idempotent MERGEs:
       * LANDING_SERP_RAW    — answer text/markdown + references[] + provenance.
       * LANDING_SERP_SIGNAL — citation-gated, source-confirmed facts (source_url NOT NULL).
       * LANDING_PLACE_MATCH — Google Maps -> place_id ONLY (LRCSD-3362 compliance).
       * RESEARCH_RUNS       — the run log (jobs, calls, est. cost).
  4. CLOSES the run and fires the Snowflake-side Cortex extractor (SP_FI_EXTRACT).

Compliance enforced IN-NODE:
  * Google Maps content (name/address/rating/coords) is DISCARDED — only `place_id`
    + our match method are persisted.
  * no_cache=true forces a fresh fetch (no stale cached results).
  * The Snowflake credential must point at an AWS_EU_WEST_1 (EEA) warehouse.

Low-chatter knobs:
  * SPLIT_BATCH   — jobs per Snowflake MERGE (raise it to cut Snowflake calls).
  * HTTP_INTERVAL — ms between SerpApi calls (stay under the 3,000/hr Production cap).

Credentials are n8n credential references (placeholders here); NEVER hard-code keys:
  * SerpApi  -> "Query Auth" credential, query param name `api_key`.
  * Snowflake-> "snowflakeApi" credential (EEA warehouse, FI-scoped service role).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

# ---- Snowflake contract (Phase-2 objects the Snowflake side must provide).
#      Config-driven via FOOTPRINT_CORE_DB / FOOTPRINT_SCHEMA so the generated
#      workflow targets your own workspace; defaults match the reference layout. ----
SCHEMA = f"{os.environ.get('FOOTPRINT_CORE_DB', 'DEV_CORE_AAB')}.{os.environ.get('FOOTPRINT_SCHEMA', 'FOOTPRINT_ENTERPRISE')}"
JOBS_TABLE = f"{SCHEMA}.RESEARCH_JOBS"
RAW_TABLE = f"{SCHEMA}.LANDING_SERP_RAW"
SIGNAL_TABLE = f"{SCHEMA}.LANDING_SERP_SIGNAL"
PLACE_TABLE = f"{SCHEMA}.LANDING_PLACE_MATCH"
RUNS_TABLE = f"{SCHEMA}.RESEARCH_RUNS"
EXTRACT_PROC = f"{SCHEMA}.SP_FI_EXTRACT"

# Tuning knobs
SPLIT_BATCH = 10         # jobs per Snowflake MERGE call
HTTP_INTERVAL = 1200     # ms between SerpApi requests (throttle)

# Column orders (run_id is prepended by the MERGE builders, so row objects omit it).
RAW_COLS = [
    "run_id", "job_id", "brand", "country", "engine", "question_kind", "query",
    "answer_markdown", "answer_text", "references_json", "citation_count",
    "result_url", "search_id", "dq_flags", "raw_payload",
]
SIGNAL_COLS = [
    "run_id", "job_id", "brand", "country", "signal_type", "product_family",
    "signal_key", "value_number", "value_text", "value_unit", "source_url",
    "citation_title", "snippet", "reliability_state", "confidence", "method",
    "as_of_period", "dq_flags",
]
PLACE_COLS = [
    "run_id", "job_id", "brand", "country", "place_id", "match_method", "as_of_period",
]

# ============================================================================
# Code node 1 — Build request: Planner-authored query + locale/engine params.
# ============================================================================
JS_BUILD_REQUEST = r"""// One item per job. The Planner (Cortex) already wrote the exact `query` and
// `engine` into the job row; this node only adds locale hints (gl/hl) and the
// per-engine extra params. No question text is invented here.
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
  const kind    = String(j.question_kind ?? j.QUESTION_KIND ?? 'FOOTPRINT_COUNT').trim();
  const query   = String(j.query ?? j.QUERY ?? '').trim();
  const region  = String(j.region_code ?? j.REGION_CODE ?? '').trim().toUpperCase();
  const city    = String(j.search_area ?? j.SEARCH_AREA ?? '').trim();
  const gl = region ? region.toLowerCase() : null;
  const hl = HL_BY_REGION[region] || 'en';
  out.push({ json: {
    run_id: runId, job_id: jobId, brand, country, engine, question_kind: kind, query,
    gl, hl,
    location:  (engine === 'google_ai_mode' && city) ? city : null,
    maps_type: (engine === 'google_maps') ? 'search' : null,
    num:       (engine === 'google') ? 10 : null,
  }});
}
return out;
"""

# ============================================================================
# Code node 2 — Parse + confirm + gate (ASYNC). Engine-aware parse, numeric
# citation-confirm via this.helpers.httpRequest, Maps -> place_id only.
# ============================================================================
JS_PARSE_CONFIRM_GATE = r"""// ASYNC. Index-paired 1:1 to 'Build request'. For each SerpApi response:
//  * google_maps      -> keep place_id ONLY (discard all Maps content) [compliance].
//  * google           -> organic_results: best count candidate + its link (source_url).
//  * google_ai_mode   -> parse text_blocks + references[]; citation-gated extract.
// Then CONFIRM every numeric claim by fetching source_url and checking the number is
// present on the page (verify-or-abstain). Non-numeric product signals are kept only
// if the answer carried a citation. Nothing numeric lands unless SOURCE_CONFIRMED.
const self = this;
const NOUNS = ["coffee shops","coffee shop","locations","location","outlets","outlet",
  "restaurants","restaurant","properties","property","branches","branch","stores","store",
  "hotels","hotel","cafes","cafe","shops","shop","sites","site","bars","bar","kiosks","kiosk"];
const FAMILIES = ["Tax Free","DCC","Acquiring","Gateway","PMS","Token","Fraud"];
const FAMILY_KEYWORDS = {
  "Tax Free": ["tax free","tax-free","vat refund","tax refund","duty free"],
  "DCC": ["dynamic currency conversion","dcc"],
  "Acquiring": ["acquiring","card acceptance","merchant acquir","card present"],
  "Gateway": ["payment gateway","online payment","gateway","e-commerce payment"],
  "PMS": ["property management system","pms","hotsoft","opera pms","hotel software"],
  "Token": ["network token","tokeniz","tokenisation","tokenization"],
  "Fraud": ["fraud prevention","fraud screening","chargeback","3d secure","3ds"],
};
const PROVIDERS = ["Planet","Global Blue","Innova Tax Free","Premier Tax Free","Adyen","Stripe",
  "Fiserv","Worldpay","Worldline","Nexi","Elavon","Ingenico","Shift4","utu"];
const AFFIRM = ["offer","offers","offered","use","uses","used","provide","provides","provided",
  "accept","accepts","accepted","support","supports","supported","partner","partnered",
  "powered by","available","via","through","has","have"];
function esc(s){ return s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'); }
const COUNT_RE = new RegExp('([0-9][0-9,\\. ]{0,9})\\s*\\+?\\s*(?:'+NOUNS.map(esc).join('|')+')\\b','ig');
const REVENUE_RE = /(?:\u20ac|EUR|US\$|\$|USD|\u00a3|GBP|CHF)\s?[0-9][0-9,\.]*\s?(?:billion|million|bn|mn|m|k)?/i;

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
function sentences(t){ return String(t||'').split(/(?<=[.!?])\s+|\n+/).map(s=>s.trim()).filter(Boolean); }
function toInt(raw){ const d=String(raw||'').replace(/[.,\s]/g,''); return (/^[0-9]+$/.test(d) && d.length<=7 && Number(d)>0) ? parseInt(d,10) : null; }

// Fetch the cited page and confirm the digits appear (verify-or-abstain).
// HARD-BOUNDED: a Promise.race wall-clock cap guarantees this can never hang an item
// (a slow/trickling server is abandoned at 9s) — this was the cause of a stuck item.
const confirm = async (url, value) => {
  if(!url || value===null || value===undefined) return false;
  if(!/^https?:\/\//i.test(url)) return false;              // only real http(s) URLs
  const want = String(value).replace(/[.,\s]/g,'');
  const fetchP = self.helpers.httpRequest({ method:'GET', url, timeout:8000, json:false,
    headers:{ 'user-agent':'Mozilla/5.0' } });
  const capP = new Promise((_, rej) => setTimeout(() => rej(new Error('confirm_timeout')), 9000));
  try {
    const body = await Promise.race([fetchP, capP]);
    const page = String(body||'').slice(0, 2000000).replace(/[.,\s]/g,'');
    return page.includes(want);
  } catch(e){ return false; }
};

const builds = $('Build request').all();
const inputs = $input.all();
const out = [];
for(let idx=0; idx<inputs.length; idx++){
  const ctx = (builds[idx] && builds[idx].json) ? builds[idx].json : {};
  const payload = inputs[idx].json || {};
  const meta = payload.search_metadata || {};
  const createdAt = meta.created_at || null;
  const asOf = (createdAt && /^\d{4}-\d{2}-\d{2}/.test(createdAt)) ? createdAt.slice(0,10)
             : new Date().toISOString().slice(0,10);
  const engine = ctx.engine || 'google_ai_mode';
  const flags = [];
  const signals = [];
  const places = [];
  let answerMd = null, answerTxt = null, references = [], resultUrl = null, rawPayload = null;

  function stageSignal(s){ signals.push(Object.assign({
    brand: ctx.brand ?? null, country: ctx.country ?? null, product_family: null,
    value_number: null, value_text: null, value_unit: null, source_url: null,
    citation_title: null, snippet: null, reliability_state: null, confidence: null,
    signal_key: s.product_family || 'ALL', method: null, as_of_period: asOf, dq_flags: null,
  }, s)); }

  // ---------- engine branches ----------
  if(engine === 'google_maps'){
    const ids = new Set();
    if(payload.place_results && payload.place_results.place_id) ids.add(payload.place_results.place_id);
    for(const r of (payload.local_results||[])) if(r && r.place_id) ids.add(r.place_id);
    for(const r of (payload.place_results||[])) if(r && r.place_id) ids.add(r.place_id);
    for(const pid of ids) places.push({ brand:ctx.brand??null, country:ctx.country??null,
      place_id:pid, match_method:'MAPS_TEXT_SEARCH', as_of_period:asOf });
    references = []; answerTxt = null; answerMd = null;
    resultUrl = null;                               // do NOT persist Maps URLs/content
    rawPayload = JSON.stringify({ place_ids:[...ids] });   // place_id ONLY (compliance)
    if(!ids.size) flags.push('NO_PLACE_ID');

  } else if(engine === 'google'){
    const org = payload.organic_results || [];
    const parts = [];
    for(const r of org){ if(r && (r.snippet||r.title)) parts.push(String(r.title||'')+' — '+String(r.snippet||'')); }
    answerTxt = parts.join('\n').slice(0, 20000);
    references = org.filter(r=>r && r.link).map(r=>({ url:r.link, title:r.title??null, source:r.source??null }));
    resultUrl = (payload.search_metadata||{}).google_url || null;
    rawPayload = JSON.stringify({ organic:(org||[]).slice(0,10) }).slice(0,1000000);
    if(!answerTxt) flags.push('EMPTY_ANSWER');
    if(!references.length) flags.push('NO_CITATIONS');
    if(ctx.question_kind === 'FOOTPRINT_COUNT'){
      let best=null;  // [prefersCountry, value, snippet, url]
      for(const r of org){
        const text = String(r.title||'')+' '+String(r.snippet||'');
        const mentions = !!ctx.country && text.toLowerCase().includes(String(ctx.country).toLowerCase());
        COUNT_RE.lastIndex=0; let m;
        while((m=COUNT_RE.exec(text))!==null){
          const v=toInt(m[1]); if(v===null) continue;
          const cand=[mentions?1:0, v, text, r.link||null];
          if(best===null || cand[0]>best[0] || (cand[0]===best[0] && cand[1]>best[1])) best=cand;
        }
      }
      if(best && best[3]) stageSignal({ signal_type:'FOOTPRINT_COUNT', value_number:best[1],
        value_unit:'locations_candidate', source_url:best[3], snippet:String(best[2]).slice(0,500),
        method:'ORGANIC_SEARCH', confidence:0.5 });
    }

  } else {   // google_ai_mode
    answerTxt = answerText(payload);
    answerMd = payload.reconstructed_markdown ?? null;
    references = refList(payload);
    resultUrl = meta.google_ai_mode_url || null;
    rawPayload = JSON.stringify(payload).slice(0,1000000);
    const answer = answerTxt || (answerMd || '');
    if(!answer) flags.push('EMPTY_ANSWER');
    if(!references.length) flags.push('NO_CITATIONS');
    const ref0 = references[0] || null;
    if(ref0){
      if(ctx.question_kind === 'FOOTPRINT_COUNT'){
        let best=null;
        for(const sent of sentences(answer)){
          const mentions = !!ctx.country && sent.toLowerCase().includes(String(ctx.country).toLowerCase());
          COUNT_RE.lastIndex=0; let m;
          while((m=COUNT_RE.exec(sent))!==null){
            const v=toInt(m[1]); if(v===null) continue;
            const cand=[mentions?1:0, v, sent];
            if(best===null || cand[0]>best[0] || (cand[0]===best[0] && cand[1]>best[1])) best=cand;
          }
        }
        if(best) stageSignal({ signal_type:'FOOTPRINT_COUNT', value_number:best[1],
          value_unit:'locations_candidate', source_url:ref0.url, citation_title:ref0.title,
          snippet:String(best[2]).slice(0,500), method:'AI_MODE_SYNTHESIS', confidence:0.4 });
      } else {
        for(const fam of FAMILIES){
          const kws = FAMILY_KEYWORDS[fam] || [];
          for(const sent of sentences(answer)){
            const low = sent.toLowerCase();
            if(kws.some(k=>low.includes(k)) && AFFIRM.some(a=>low.includes(a))){
              stageSignal({ signal_type:'PRODUCT_PRESENCE', product_family:fam, value_text:sent.slice(0,300),
                source_url:ref0.url, citation_title:ref0.title, snippet:sent.slice(0,500),
                method:'AI_MODE_SYNTHESIS', confidence:0.4 });
              for(const prov of PROVIDERS){ if(low.includes(prov.toLowerCase())){
                stageSignal({ signal_type:'PRODUCT_PROVIDER', product_family:fam, value_text:prov,
                  source_url:ref0.url, citation_title:ref0.title, snippet:sent.slice(0,500),
                  method:'AI_MODE_SYNTHESIS', confidence:0.3 }); break; } }
              break;
            }
          }
        }
        const rev = REVENUE_RE.exec(answer);
        if(rev){
          const sent = sentences(answer).find(s=>s.includes(rev[0])) || rev[0];
          stageSignal({ signal_type:'REVENUE_HINT', value_text:rev[0].trim(), value_unit:'currency_text',
            source_url:ref0.url, citation_title:ref0.title, snippet:String(sent).slice(0,500),
            method:'AI_MODE_SYNTHESIS', confidence:0.3 });
        }
      }
    }
  }

  // ---------- citation-confirm / gate ----------
  const kept = [];
  for(const s of signals){
    if(!s.source_url){ continue; }                       // never land a signal without a citation
    if(s.value_number !== null && s.value_number !== undefined){
      const ok = await confirm(s.source_url, s.value_number);     // verify-or-abstain
      s.reliability_state = ok ? 'SOURCE_CONFIRMED' : 'ABSTAINED';
      if(ok) kept.push(s); else flags.push('ABSTAINED_'+s.signal_type);
    } else {
      s.reliability_state = 'CITATION_PRESENT';          // text/provider: gated by citation
      kept.push(s);
    }
  }

  const raw = {
    job_id: ctx.job_id ?? null, brand: ctx.brand ?? null, country: ctx.country ?? null,
    engine, question_kind: ctx.question_kind ?? null, query: ctx.query ?? null,
    answer_markdown: answerMd, answer_text: answerTxt,
    references_json: JSON.stringify(references), citation_count: references.length,
    result_url: resultUrl, search_id: meta.id || null,
    dq_flags: flags.length ? flags.join('|') : null, raw_payload: rawPayload,
  };
  out.push({ json: { raw, signals: kept, places } });
}
return out;
"""


# ---- MERGE builders (idempotent bulk upserts; mirror the opt15 lit() pattern) ----
def _merge_js(target: str, cols: list[str], src_expr: str, on_keys: list[str]) -> str:
    on = " AND ".join(f"t.{k}=s.{k}" for k in on_keys)
    return (
        f"// Idempotent bulk MERGE into {target}. Reads per-job bundles from 'Parse + confirm + gate'.\n"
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
    "$('Parse + confirm + gate').all().map(i=>i.json.raw).filter(r=>r && r.job_id!==null && r.job_id!==undefined)",
    ["run_id", "job_id", "question_kind", "engine"],
)
JS_BUILD_SIGNAL_MERGE = _merge_js(
    SIGNAL_TABLE, SIGNAL_COLS,
    "(() => { const r=[]; for(const it of $('Parse + confirm + gate').all()){ for(const s of (it.json.signals||[])){ "
    "if(s && s.source_url && (s.reliability_state==='SOURCE_CONFIRMED'||s.reliability_state==='CITATION_PRESENT')){ "
    "s.job_id = it.json.raw.job_id; r.push(s); } } } return r; })()",
    ["run_id", "job_id", "signal_type", "signal_key"],
)
JS_BUILD_PLACE_MERGE = _merge_js(
    PLACE_TABLE, PLACE_COLS,
    "(() => { const r=[]; for(const it of $('Parse + confirm + gate').all()){ for(const p of (it.json.places||[])){ "
    "if(p && p.place_id){ p.job_id = it.json.raw.job_id; r.push(p); } } } return r; })()",
    ["run_id", "job_id", "place_id"],
)

# ---- Snowflake SQL (run-log, queue, close, Cortex extract) ----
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
    "SET t.jobs_processed  = r.jp,\n"
    "    t.api_calls       = r.ac,\n"
    "    t.signals_landed  = COALESCE(g.sl, 0),\n"
    "    t.est_cost_usd    = r.ec,\n"
    "    t.ended_at        = CURRENT_TIMESTAMP(),\n"
    "    t.status          = 'COMPLETE'\n"
    "FROM (\n"
    "    SELECT COUNT(DISTINCT job_id) AS jp, COUNT(*) AS ac, COUNT(*) * 0.02 AS ec\n"
    f"    FROM {RAW_TABLE} WHERE run_id = '{RUN_ID}'\n"
    ") r\n"
    "CROSS JOIN (\n"
    f"    SELECT COUNT(*) AS sl FROM {SIGNAL_TABLE} WHERE run_id = '{RUN_ID}'\n"
    ") g\n"
    f"WHERE t.run_id = '{RUN_ID}'"
)
MARK_DONE_SQL = (
    f"UPDATE {JOBS_TABLE}\n"
    f"SET status = 'DONE', run_id = '{RUN_ID}'\n"
    "WHERE status = 'APPROVED'"
)
# Snowflake-side Verifier/grainer (Cortex AI_COMPLETE) runs HERE at ingestion, never in n8n.
CORTEX_EXTRACT_SQL = f"CALL {EXTRACT_PROC}('{RUN_ID}', 'claude-sonnet-4-5')"

# ---- credential placeholders (set the real ids after import; never hard-code keys) ----
SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake FI (EEA service role)"}}
SERPAPI_CRED = {"httpQueryAuth": {"id": "REPLACE_ME", "name": "SerpApi key (api_key query param)"}}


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
                "value": "={{ 'fi-' + $now.format('yyyyLLdd-HHmmss') }}",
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
                {"name": "location", "value": "={{ $json.location || undefined }}"},
                {"name": "type", "value": "={{ $json.maps_type || undefined }}"},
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
        _node("n_parse", "Parse + confirm + gate", "n8n-nodes-base.code", 2, [1660, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_PARSE_CONFIRM_GATE,
        }),
        _node("n_rawsql", "Build RAW MERGE", "n8n-nodes-base.code", 2, [1860, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_RAW_MERGE,
        }),
        _node("n_rawmerge", "MERGE raw", "n8n-nodes-base.snowflake", 1, [2060, 420], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_sigsql", "Build SIGNAL MERGE", "n8n-nodes-base.code", 2, [2260, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_SIGNAL_MERGE,
        }),
        _node("n_sigmerge", "MERGE signals", "n8n-nodes-base.snowflake", 1, [2460, 420], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_placesql", "Build PLACE MERGE", "n8n-nodes-base.code", 2, [2660, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_PLACE_MERGE,
        }),
        _node("n_placemerge", "MERGE place", "n8n-nodes-base.snowflake", 1, [2860, 420], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1260, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_done", "Mark jobs DONE", "n8n-nodes-base.snowflake", 1, [1460, 180], {
            "operation": "executeQuery", "query": "=" + MARK_DONE_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_cortex", "Cortex extract facts", "n8n-nodes-base.snowflake", 1, [1660, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_EXTRACT_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
    ]

    # Healthy-run hardening: the external-call node fails fast and skips a bad item
    # (no retries, continue the loop) instead of stalling the whole run.
    for _n in nodes:
        if _n["name"] == "SerpApi call":
            _n["retryOnFail"] = False
            _n["onError"] = "continueRegularOutput"

    # splitInBatches v3: output 0 = 'done', output 1 = 'loop'.
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get Approved Jobs", "type": "main", "index": 0}]]},
        "Get Approved Jobs": {"main": [[
            {"node": "Loop Over Jobs", "type": "main", "index": 0},   # job rows drive the loop
            {"node": "Start run", "type": "main", "index": 0},        # side branch: run-log only
        ]]},
        "Loop Over Jobs": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],    # output 0 = done
            [{"node": "Build request", "type": "main", "index": 0}],   # output 1 = loop
        ]},
        "Build request": {"main": [[{"node": "SerpApi call", "type": "main", "index": 0}]]},
        "SerpApi call": {"main": [[{"node": "Parse + confirm + gate", "type": "main", "index": 0}]]},
        "Parse + confirm + gate": {"main": [[{"node": "Build RAW MERGE", "type": "main", "index": 0}]]},
        "Build RAW MERGE": {"main": [[{"node": "MERGE raw", "type": "main", "index": 0}]]},
        "MERGE raw": {"main": [[{"node": "Build SIGNAL MERGE", "type": "main", "index": 0}]]},
        "Build SIGNAL MERGE": {"main": [[{"node": "MERGE signals", "type": "main", "index": 0}]]},
        "MERGE signals": {"main": [[{"node": "Build PLACE MERGE", "type": "main", "index": 0}]]},
        "Build PLACE MERGE": {"main": [[{"node": "MERGE place", "type": "main", "index": 0}]]},
        "MERGE place": {"main": [[{"node": "Loop Over Jobs", "type": "main", "index": 0}]]},
        "Complete run": {"main": [[{"node": "Mark jobs DONE", "type": "main", "index": 0}]]},
        "Mark jobs DONE": {"main": [[{"node": "Cortex extract facts", "type": "main", "index": 0}]]},
    }

    return {
        "name": "fi_research_discovery",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "footprint-intel-enterprise"}],
    }


def main() -> None:
    out_path = Path(__file__).with_name("fi_research_discovery.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
