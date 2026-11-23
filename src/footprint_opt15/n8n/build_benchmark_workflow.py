"""Reproducible builder for the benchmark-only n8n workflow `fp_benchmark_discovery.json`.

Run:  python src/footprint_opt15/n8n/build_benchmark_workflow.py
Writes fp_benchmark_discovery.json next to this file.

This is a BENCHMARK variant of build_ai_mode_workflow.py. It reads only the 20
benchmark brands (country_basis='BENCHMARK') and asks 3 improved question kinds:

  FOOTPRINT_COUNTRY_LIST — names specific sources (store locator, Wikipedia,
      annual reports), says "even if approximate", forces numbered-list format,
      includes the brand's domain so AI can check their actual store finder.
  FOOTPRINT_PRIORITY     — single-country deep-dive on the brand's priority
      market (e.g. Accor→France, Starbucks→UK). Much easier for AI Mode to
      answer accurately than a global question.
  COMMERCIAL             — revenue, domain, operating model, payment providers
      (same as the enterprise sweep).

Per-brand location_type ("hotels" vs "restaurants" vs "boutiques") is read from
BENCHMARK_BRANDS via a JOIN in the "Get Approved Jobs" query, so the questions
are specific rather than generic "stores, outlets or locations".

Data lands in the EXISTING LANDING_AI_MODE_RAW / SIGNAL / FACT tables (keyed by
a benchmark-specific run_id like 'benchmark-20261105-140000'). The Cortex
extract procedures (SP_AI_MODE_EXTRACT, SP_AI_MODE_COUNT_BASIS) run at the end.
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
# Code node 1: Build 3 questions per benchmark brand
# ---------------------------------------------------------------------------
JS_BUILD_QUESTIONS = r"""// Benchmark variant: 3 question kinds per brand.
// Reads location_type, domain, priority_country from the job row (JOINed to BENCHMARK_BRANDS).
const runId = $('Set run_id').first().json.run_id;
const KINDS = ['FOOTPRINT_COUNTRY_LIST', 'FOOTPRINT_PRIORITY', 'COMMERCIAL'];

const HL_BY_REGION = { AU:'en',AT:'de',BE:'nl',BR:'pt',CA:'en',CL:'es',CN:'zh-cn',CO:'es',CZ:'cs',
  DK:'da',FI:'fi',FR:'fr',DE:'de',GR:'el',HU:'hu',IN:'en',ID:'id',IE:'en',IT:'it',JP:'ja',
  KZ:'ru',KW:'ar',LB:'ar',MX:'es',NL:'nl',NO:'no',PH:'en',PL:'pl',PT:'pt',QA:'ar',RO:'ro',
  SA:'ar',SG:'en',KR:'ko',ES:'es',SE:'sv',CH:'de',TW:'zh-tw',TH:'th',TR:'tr',AE:'ar',GB:'en',
  US:'en',VN:'vi' };

function brandKey(name){ return String(name || '').toUpperCase().replace(/[^A-Z0-9]+/g, ' ').trim(); }

function question(kind, merchant, locationType, domain, priorityCountry){
  const loc = locationType || 'stores, outlets or locations';
  const domainHint = domain ? ` (official site: ${domain})` : '';

  if (kind === 'FOOTPRINT_COUNTRY_LIST'){
    return `According to ${merchant}'s official store locator${domainHint}, `
      + `Wikipedia's list of ${merchant} ${loc}, their latest annual report, `
      + `and industry databases (Statista, Euromonitor, hotel/restaurant industry reports): `
      + `How many ${merchant} ${loc} are currently operating in EVERY country worldwide? `
      + `Present as a NUMBERED LIST: 1. Country Name — Number of ${loc}. `
      + `Include ALL countries even if the number is approximate — state "approximately" and cite the source. `
      + `Also give the worldwide/global total SEPARATELY and clearly label it as the global total. `
      + `Give the year or date each number refers to. `
      + `Cite a source URL for every number.`;
  }

  if (kind === 'FOOTPRINT_PRIORITY'){
    return `How many ${merchant} ${loc} are currently open and operating `
      + `in ${priorityCountry} right now? `
      + `Give the EXACT total number including ALL formats `
      + `(company-owned, franchised, licensed, managed). `
      + `If ${merchant} operates under different brand names or sub-brands in ${priorityCountry}, `
      + `list each sub-brand with its count and give the combined total. `
      + `State whether this is the total number of physical locations (not franchise agreements). `
      + `If available, also list the number per major city or region within ${priorityCountry}. `
      + `Cite the source and date for every number.`;
  }

  // COMMERCIAL — same as enterprise sweep
  return `For ${merchant}${domainHint}, cite a source URL for every fact: `
    + `(1) which payment and tax-free providers do they use — name the provider per capability for `
    + `tax-free/VAT refunds, dynamic currency conversion (DCC), card acquiring, online payment gateway, `
    + `property management system (PMS), tokenization and fraud prevention; `
    + `(2) their official website / domain; `
    + `(3) their operating model (company-owned, franchised, or mixed); `
    + `(4) their most recent annual revenue, with the currency and the year it refers to; `
    + `(5) their main product categories or services offered.`;
}

const out = [];
for (const item of $input.all()){
  const j = item.json;
  const merchant  = String(j.merchant  ?? j.MERCHANT  ?? '').trim();
  const country   = String(j.country   ?? j.COUNTRY   ?? '').trim();
  const jobId     = j.job_id   ?? j.JOB_ID   ?? null;
  const entFlag   = j.enterprise_flag ?? j.ENTERPRISE_FLAG ?? null;
  const region    = String(j.region_code    ?? j.REGION_CODE    ?? '').trim().toUpperCase();
  const locType   = String(j.location_type  ?? j.LOCATION_TYPE  ?? '').trim();
  const domain    = String(j.domain         ?? j.DOMAIN         ?? '').trim();
  const priCountry= String(j.priority_country ?? j.PRIORITY_COUNTRY ?? country).trim();
  const gl        = region ? region.toLowerCase() : null;
  const hl        = HL_BY_REGION[region] || 'en';

  for (const kind of KINDS){
    out.push({ json: {
      run_id: runId, job_id: jobId, merchant, brand_key: brandKey(merchant),
      country: kind === 'FOOTPRINT_PRIORITY' ? priCountry : 'GLOBAL',
      enterprise_flag: entFlag, question_kind: kind,
      question: question(kind, merchant, locType, domain, priCountry),
      engine: 'google_ai_mode',
      gl: kind === 'FOOTPRINT_PRIORITY' ? gl : null,
      hl: kind === 'FOOTPRINT_PRIORITY' ? hl : 'en',
      location: null,
      region_code: region || null, search_area: null,
    }});
  }
}
return out;
"""

# ---------------------------------------------------------------------------
# Code node 2: parse the AI Mode answer + citation-gate signals
# (identical to the enterprise sweep — same extraction logic)
# ---------------------------------------------------------------------------
JS_PARSE_AND_GATE = r"""// Parse AI Mode answer + citation-gate. Same logic as enterprise sweep
// but also handles FOOTPRINT_COUNTRY_LIST and FOOTPRINT_PRIORITY kinds.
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
const NOUNS = ["coffee shops","coffee shop","locations","location","outlets","outlet",
  "restaurants","restaurant","properties","property","branches","branch","stores","store",
  "hotels","hotel","cafes","cafe","shops","shop","sites","site","bars","bar","kiosks","kiosk",
  "boutiques","boutique","resorts","resort","clubs","club"];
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
    const url = r.link || r.url;
    if(!url || seen.has(url)) continue;
    seen.add(url);
    out.push({ index: r.index ?? null, url, title: r.title ?? null, source: r.source ?? null });
  }
  return out;
}
function sentences(t){ return String(t||'').split(/(?<=[.!?])\s+|\n+/).map(s=>s.trim()).filter(Boolean); }
function toInt(raw){ const d=String(raw||'').replace(/[.,\s]/g,''); return (/^[0-9]+$/.test(d) && d.length<=7 && Number(d)>0) ? parseInt(d,10) : null; }

// Use $input.all() to avoid name-dependency issues (direct upstream).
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
  const flags=[];
  if(!answer) flags.push('EMPTY_ANSWER');
  if(!references.length) flags.push('NO_CITATIONS');

  const raw = {
    job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null, brand_key: ctx.brand_key ?? null,
    country: ctx.country ?? null, enterprise_flag: ctx.enterprise_flag ?? null,
    question_kind: ctx.question_kind ?? null, question: ctx.question ?? null,
    engine: ctx.engine ?? 'google_ai_mode', answer_markdown: md, answer_text: text,
    references_json: JSON.stringify(references), citation_count: references.length,
    ai_mode_url: meta.google_ai_mode_url || null, search_id: meta.id || null,
    dq_flags: flags.length ? flags.join('|') : null,
    raw_payload: JSON.stringify(payload).slice(0, 1000000),
  };

  const ref0 = references[0] || null;
  const signals = [];
  function emit(s){ signals.push(Object.assign({
    job_id: ctx.job_id ?? null, merchant: ctx.merchant ?? null, brand_key: ctx.brand_key ?? null,
    country: ctx.country ?? null, product_family: null, value_number: null, value_text: null,
    value_unit: null, citation_title: ref0 ? ref0.title : null, confidence: null,
    signal_key: s.product_family || 'ALL', method: 'AI_MODE_SYNTHESIS', as_of_period: asOf, dq_flags: null,
  }, s)); }

  if(ref0){
    const qk = ctx.question_kind || '';
    if(qk === 'FOOTPRINT_COUNTRY_LIST' || qk === 'FOOTPRINT_COUNT' || qk === 'FOOTPRINT_PRIORITY'){
      let best=null;
      for(const sent of sentences(answer)){
        const mentions = !!ctx.country && ctx.country !== 'GLOBAL'
          && sent.toLowerCase().includes(String(ctx.country).toLowerCase());
        COUNT_RE.lastIndex=0; let m;
        while((m=COUNT_RE.exec(sent))!==null){
          const v=toInt(m[1]); if(v===null) continue;
          const cand=[mentions?1:0, v, sent];
          if(best===null || cand[0]>best[0] || (cand[0]===best[0] && cand[1]>best[1])) best=cand;
        }
      }
      if(best){
        emit({ signal_type:'FOOTPRINT_COUNT', value_number:best[1], value_unit:'locations_candidate',
          source_url:ref0.url, snippet:String(best[2]).slice(0,500), confidence:0.4 });
      }
    } else {
      for(const fam of FAMILIES){
        const kws = FAMILY_KEYWORDS[fam] || [];
        for(const sent of sentences(answer)){
          const low = sent.toLowerCase();
          if(kws.some(k=>low.includes(k)) && AFFIRM.some(a=>low.includes(a))){
            emit({ signal_type:'PRODUCT_PRESENCE', product_family:fam, value_text:sent.slice(0,300),
              source_url:ref0.url, snippet:sent.slice(0,500), confidence:0.4 });
            for(const prov of PROVIDERS){
              if(low.includes(prov.toLowerCase())){
                emit({ signal_type:'PRODUCT_PROVIDER', product_family:fam, value_text:prov,
                  source_url:ref0.url, snippet:sent.slice(0,500), confidence:0.3 });
                break;
              }
            }
            break;
          }
        }
      }
      const rev = REVENUE_RE.exec(answer);
      if(rev){
        const sent = sentences(answer).find(s=>s.includes(rev[0])) || rev[0];
        emit({ signal_type:'REVENUE_HINT', value_text:rev[0].trim(), value_unit:'currency_text',
          source_url:ref0.url, snippet:String(sent).slice(0,500), confidence:0.3 });
      }
    }
  }
  out.push({ json: { raw, signals } });
}
return out;
"""

# ---------------------------------------------------------------------------
# Code node 3: Build RAW MERGE (uses $input.all() — name-independent)
# ---------------------------------------------------------------------------
JS_BUILD_RAW_MERGE = (
    "// Build idempotent MERGE for this job's RAW rows.\n"
    f"const target = '{RAW_TABLE}';\n"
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
# Code node 4: Build SIGNAL MERGE (uses $input.all() — name-independent)
# ---------------------------------------------------------------------------
JS_BUILD_SIGNAL_MERGE = (
    "// Build idempotent MERGE for this job's SIGNAL rows.\n"
    f"const target = '{SIGNAL_TABLE}';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(SIGNAL_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = [];\n"
    "for(const it of $input.all()){ for(const s of (it.json.signals||[])){ if(s && s.source_url) rows.push(s); } }\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no signal rows */', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', ');\n"
    "const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.ai_run_id=s.ai_run_id AND t.job_id=s.job_id AND t.signal_type=s.signal_type AND t.signal_key=s.signal_key `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

RUN_ID_EXPR = "{{ $('Set run_id').first().json.run_id }}"

# GET_JOBS: JOINs to BENCHMARK_BRANDS for location_type, domain, priority_country
GET_JOBS_SQL = (
    "SELECT j.job_id, j.merchant, j.country, j.region_code, j.search_area, j.enterprise_flag,\n"
    f"       b.location_type, b.domain, b.priority_country\n"
    f"FROM {JOBS_TABLE} j\n"
    f"JOIN {BRANDS_TABLE} b ON UPPER(j.merchant) = UPPER(b.brand)\n"
    "WHERE j.country_basis = 'BENCHMARK' AND j.status = 'APPROVED'\n"
    "ORDER BY j.merchant"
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

# MARK_DONE: only BENCHMARK jobs (not blanket)
MARK_DONE_SQL = (
    f"UPDATE {JOBS_TABLE}\n"
    f"SET status = 'DONE', run_id = '{RUN_ID_EXPR}'\n"
    "WHERE status = 'APPROVED' AND country_basis = 'BENCHMARK'"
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
    node = {
        "id": node_id,
        "name": name,
        "type": node_type,
        "typeVersion": type_version,
        "position": position,
        "parameters": parameters,
    }
    if credentials:
        node["credentials"] = credentials
    if execute_once:
        node["executeOnce"] = True
    return node


def build() -> dict:
    nodes = [
        _node("b_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("b_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [440, 300], {
            "assignments": {"assignments": [{
                "id": "a_runid", "name": "run_id", "type": "string",
                "value": "={{ 'benchmark-' + $now.format('yyyyLLdd-HHmmss') }}",
            }]},
            "options": {},
        }),
        _node("b_getjobs", "Get Approved Jobs", "n8n-nodes-base.snowflake", 1, [640, 300], {
            "operation": "executeQuery", "query": GET_JOBS_SQL,
        }, credentials=SNOWFLAKE_CRED),
        _node("b_startrun", "Start run", "n8n-nodes-base.snowflake", 1, [840, 140], {
            "operation": "executeQuery", "query": "=" + START_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("b_loop", "Loop Over Jobs", "n8n-nodes-base.splitInBatches", 3, [1040, 300], {
            "batchSize": 1, "options": {},
        }),
        _node("b_buildq", "Build questions", "n8n-nodes-base.code", 2, [1260, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_QUESTIONS,
        }),
        _node("b_http", "SerpApi AI Mode", "n8n-nodes-base.httpRequest", 4.2, [1460, 400], {
            "method": "GET",
            "url": "https://serpapi.com/search.json",
            "sendQuery": True,
            "queryParameters": {"parameters": [
                {"name": "engine", "value": "google_ai_mode"},
                {"name": "q", "value": "={{ $json.question }}"},
                {"name": "gl", "value": "={{ $json.gl || undefined }}"},
                {"name": "hl", "value": "={{ $json.hl || undefined }}"},
                {"name": "location", "value": "={{ $json.location || undefined }}"},
            ]},
            "authentication": "genericCredentialType",
            "genericAuthType": "httpQueryAuth",
            "options": {"response": {"response": {"responseFormat": "json"}}},
        }, credentials={"httpQueryAuth": {"id": "REPLACE_ME", "name": "SerpApi key (api_key query param)"}}),
        _node("b_parse", "Parse + gate signals", "n8n-nodes-base.code", 2, [1660, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_PARSE_AND_GATE,
        }),
        _node("b_rawsql", "Build RAW MERGE", "n8n-nodes-base.code", 2, [1860, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_RAW_MERGE,
        }),
        _node("b_rawmerge", "MERGE raw", "n8n-nodes-base.snowflake", 1, [2060, 400], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("b_sigsql", "Build SIGNAL MERGE", "n8n-nodes-base.code", 2, [2260, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_SIGNAL_MERGE,
        }),
        _node("b_sigmerge", "MERGE signals", "n8n-nodes-base.snowflake", 1, [2460, 400], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("b_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1260, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("b_done", "Mark jobs DONE", "n8n-nodes-base.snowflake", 1, [1460, 180], {
            "operation": "executeQuery", "query": "=" + MARK_DONE_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("b_cortex", "Cortex extract facts", "n8n-nodes-base.snowflake", 1, [1660, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_EXTRACT_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("b_countbasis", "Cortex count_basis", "n8n-nodes-base.snowflake", 1, [1860, 180], {
            "operation": "executeQuery", "query": "=" + CORTEX_COUNTBASIS_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
    ]

    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get Approved Jobs", "type": "main", "index": 0}]]},
        "Get Approved Jobs": {"main": [[
            {"node": "Loop Over Jobs", "type": "main", "index": 0},
            {"node": "Start run", "type": "main", "index": 0},
        ]]},
        "Loop Over Jobs": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],
            [{"node": "Build questions", "type": "main", "index": 0}],
        ]},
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

    return {
        "name": "fp_benchmark_discovery",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "footprint-option15"}, {"name": "benchmark"}],
    }


def main() -> None:
    out_path = Path(__file__).with_name("fp_benchmark_discovery.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
