"""Tier 3: individual per-country questions for 25 Group-A brands × 21 West European countries.

Run:  python src/footprint_opt15/n8n/build_tier3_eu_workflow.py

525 SerpApi calls. Each asks about ONE brand in ONE country with strict
anti-hallucination rules: "if no verifiable source, state NO VERIFIABLE DATA."

Group A = chains with enough public data for AI Mode to return reliable numbers.
Group B (Iceland-specific, single-location, B2B, very small brands) is excluded.

Cost: ~$10.50 | Runtime: ~35 minutes
"""
from __future__ import annotations
import json
from pathlib import Path

SCHEMA = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"
RAW_TABLE = f"{SCHEMA}.LANDING_AI_MODE_RAW"
SIGNAL_TABLE = f"{SCHEMA}.LANDING_AI_MODE_SIGNAL"
RUNS_TABLE = f"{SCHEMA}.AI_MODE_RUNS"
JOBS_TABLE = f"{SCHEMA}.FOOTPRINT_DISCOVERY_JOBS"

RAW_COLS = [
    "ai_run_id","job_id","merchant","brand_key","country","enterprise_flag",
    "question_kind","question","engine","answer_markdown","answer_text",
    "references_json","citation_count","ai_mode_url","search_id","dq_flags","raw_payload",
]
SIGNAL_COLS = [
    "ai_run_id","job_id","merchant","brand_key","country","signal_type",
    "product_family","signal_key","value_number","value_text","value_unit",
    "source_url","citation_title","snippet","confidence","method","as_of_period","dq_flags",
]

# ---------------------------------------------------------------------------
# Build questions: ONE per-country question with strict accuracy rules
# ---------------------------------------------------------------------------
JS_BUILD_QUESTIONS = r"""
const runId = $('Set run_id').first().json.run_id;
const HL = {AT:'de',BE:'nl',CZ:'cs',DK:'da',FI:'fi',FR:'fr',DE:'de',GR:'el',
  IS:'is',IE:'en',IT:'it',LU:'fr',MC:'fr',NL:'nl',NO:'no',PL:'pl',
  PT:'pt',ES:'es',SE:'sv',CH:'de',GB:'en'};

// Location type per brand — Group A only (25 brands)
const LOC = {
  'MARRIOTT':'hotels and resorts',
  'IHG HOTELS':'hotels',
  'RADISSON':'hotels',
  'SCANDIC HOTELS':'hotels',
  'NH HOTEL GROUP':'hotels',
  'STARBUCKS':'coffee shops and stores',
  'BURGER KING':'restaurants',
  'SSP':'food and beverage outlets',
  'DOLCE & GABBANA':'stores and boutiques',
  'LUXOTTICA':'optical retail stores (Sunglass Hut, LensCrafters, Ray-Ban, etc.)',
  'SUBDUED':'clothing stores',
  'SOHO HOUSE':'members clubs and hotels',
  'WHITBREAD':'hotels (Premier Inn) and restaurants',
  'FNAC':'electronics and media retail stores',
  'EUROPCAR':'car rental branches',
  'MANDARIN ORIENTAL':'luxury hotels',
  'ROSEWOOD HOTELS':'luxury hotels',
  'KRISPY KREME':'donut shops and stores',
  'PRINTEMPS':'department stores',
  'SELFRIDGES & CO':'department stores',
  'AMERICAN VINTAGE':'clothing stores',
  'ISABEL MARANT':'fashion boutiques',
  'APM MONACO':'jewelry stores and boutiques',
  'CLERMONT HOTELS':'hotels',
  'GLH HOTELS':'hotels',
};

function brandKey(name){ return String(name||'').toUpperCase().replace(/[^A-Z0-9]+/g,' ').trim(); }

const out = [];
for (const item of $input.all()){
  const j = item.json;
  const merchant = String(j.merchant ?? j.MERCHANT ?? '').trim();
  const country  = String(j.country  ?? j.COUNTRY  ?? '').trim();
  const jobId    = j.job_id ?? j.JOB_ID ?? null;
  const entFlag  = j.enterprise_flag ?? j.ENTERPRISE_FLAG ?? null;
  const region   = String(j.region_code ?? j.REGION_CODE ?? '').trim().toUpperCase();
  const gl       = region ? region.toLowerCase() : null;
  const hl       = HL[region] || 'en';
  const bk       = brandKey(merchant);
  const loc      = LOC[bk] || LOC[merchant.toUpperCase()] || 'physical locations';

  const question = `How many ${merchant} ${loc} are currently open and operating in ${country}?

STRICT RULES — follow these exactly:
1. Report ONLY the number of PHYSICAL locations (stores, hotels, restaurants, branches, outlets). Do NOT count rooms, units, terminals, or franchise agreements.
2. Use ONLY data from verifiable sources: the brand's official store locator or website, Wikipedia, the brand's latest annual report, or major industry databases.
3. If you CANNOT find a reliable, citable number for ${merchant} in ${country}, respond with exactly: "NO VERIFIABLE DATA for ${merchant} in ${country}"
4. Do NOT estimate, guess, or approximate. Do NOT use phrases like "approximately" or "around" unless the source itself uses that word.
5. Cite the EXACT source URL where this number can be independently verified by anyone.
6. State the year or date the number refers to.

Required response format:
${country}: [NUMBER] ${loc}
Source: [URL]
Year: [YEAR]`;

  out.push({ json: {
    run_id: runId, job_id: jobId, merchant, brand_key: bk,
    country, enterprise_flag: entFlag, question_kind: 'TIER3_COUNTRY',
    question, engine: 'google_ai_mode', gl, hl, location: null,
    region_code: region || null, search_area: null,
  }});
}
return out;
"""

# ---------------------------------------------------------------------------
# Parse: extract the single count from a per-country answer
# ---------------------------------------------------------------------------
JS_PARSE_AND_GATE = r"""
const NOUNS = ["coffee shops","coffee shop","locations","location","outlets","outlet",
  "restaurants","restaurant","properties","property","branches","branch","stores","store",
  "hotels","hotel","cafes","cafe","shops","shop","sites","site","bars","bar","kiosks","kiosk",
  "boutiques","boutique","resorts","resort","clubs","club","supermarkets","supermarket",
  "hypermarkets","hypermarket","departments","department"];

function blockText(b){
  if(!b||typeof b!=='object') return '';
  const parts=[];
  if(b.snippet) parts.push(String(b.snippet));
  for(const it of (b.list||[])){
    if(it&&typeof it==='object'){
      if(it.title) parts.push(String(it.title));
      for(const inner of (it.text_blocks||[])) parts.push(blockText(inner));
      if(it.snippet) parts.push(String(it.snippet));
    }
  }
  return parts.filter(Boolean).join('\n');
}
function answerText(p){ return (p.text_blocks||[]).map(blockText).join('\n').trim(); }
function refList(p){
  const out=[],seen=new Set();
  for(const r of (p.references||[])){
    if(!r||typeof r!=='object') continue;
    const url=r.link||r.url; if(!url||seen.has(url)) continue;
    seen.add(url);
    out.push({index:r.index??null,url,title:r.title??null,source:r.source??null});
  }
  return out;
}
function toInt(raw){
  const d=String(raw||'').replace(/[,\s]/g,'');
  if(/^\d+$/.test(d)&&d.length<=6) return parseInt(d,10);
  const m2=String(raw||'').match(/(\d[\d,]*)/);
  if(m2){const v=m2[1].replace(/,/g,''); if(/^\d+$/.test(v)&&v.length<=6) return parseInt(v,10);}
  return null;
}
function esc(s){ return s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'); }
const COUNT_RE = new RegExp('([0-9][0-9,\\.\\s]{0,9})\\s*\\+?\\s*(?:'+NOUNS.map(esc).join('|')+')\\b','ig');

const builds = $('Build questions').all();
const inputs = $input.all();
const out = [];

for(let idx=0; idx<inputs.length; idx++){
  const ctx = (builds[idx]&&builds[idx].json)?builds[idx].json:{};
  const payload = inputs[idx].json||{};
  const meta = payload.search_metadata||{};
  const text = answerText(payload);
  const md = payload.reconstructed_markdown??null;
  const references = refList(payload);
  const answer = text||(md||'');
  const createdAt = meta.created_at||null;
  const asOf = (createdAt&&/^\d{4}-\d{2}-\d{2}/.test(createdAt))?createdAt.slice(0,10)
             :new Date().toISOString().slice(0,10);
  const flags=[];
  if(!answer) flags.push('EMPTY_ANSWER');
  if(!references.length) flags.push('NO_CITATIONS');

  const low = answer.toLowerCase();
  const noVerifiable = low.includes('no verifiable data') || low.includes('no reliable data')
    || low.includes('could not find') || low.includes('no publicly available')
    || low.includes('does not operate') || low.includes('no presence')
    || low.includes('zero ') || low.includes('has no ')
    || low.includes('not currently operate') || low.includes('0 locations')
    || low.includes('does not have any');
  if(noVerifiable) flags.push('NO_VERIFIABLE_DATA');

  const raw = {
    job_id:ctx.job_id??null, merchant:ctx.merchant??null, brand_key:ctx.brand_key??null,
    country:ctx.country??null, enterprise_flag:ctx.enterprise_flag??null,
    question_kind:'TIER3_COUNTRY', question:ctx.question??null,
    engine:'google_ai_mode', answer_markdown:md, answer_text:text,
    references_json:JSON.stringify(references), citation_count:references.length,
    ai_mode_url:meta.google_ai_mode_url||null, search_id:meta.id||null,
    dq_flags:flags.length?flags.join('|'):null,
    raw_payload:JSON.stringify(payload).slice(0,1000000),
  };

  const ref0 = references[0]||null;
  const signals = [];

  if(noVerifiable){
    signals.push({
      job_id:ctx.job_id??null, merchant:ctx.merchant??null, brand_key:ctx.brand_key??null,
      country:ctx.country??null, signal_type:'FOOTPRINT_COUNT', product_family:null,
      signal_key:'ALL', value_number:0, value_text:'NO_VERIFIABLE_DATA', value_unit:'zero_or_no_data',
      source_url:ref0?ref0.url:null, citation_title:ref0?ref0.title:null,
      snippet:'No verifiable data / zero presence', confidence:0.7,
      method:'AI_MODE_SYNTHESIS', as_of_period:asOf, dq_flags:'NO_VERIFIABLE_DATA',
    });
  } else if(answer){
    // extract the best count
    let best=null;
    const countryLow = String(ctx.country||'').toLowerCase();
    const lines = answer.split(/\n/).map(s=>s.trim()).filter(Boolean);
    for(const line of lines){
      const mentions = line.toLowerCase().includes(countryLow);
      COUNT_RE.lastIndex=0; let m;
      while((m=COUNT_RE.exec(line))!==null){
        const v=toInt(m[1]); if(v===null||v>50000) continue;
        const cand=[mentions?1:0, v, line];
        if(best===null||cand[0]>best[0]||(cand[0]===best[0]&&cand[1]>best[1])) best=cand;
      }
    }
    // also try "Country: NUMBER" pattern
    if(!best){
      const cre = new RegExp(esc(ctx.country||'xxx')+'\\s*[:\\-—]\\s*([0-9][0-9,]*)', 'i');
      const cm = cre.exec(answer);
      if(cm){ const v=toInt(cm[1]); if(v!==null&&v<=50000) best=[1,v,cm[0]]; }
    }
    if(best){
      signals.push({
        job_id:ctx.job_id??null, merchant:ctx.merchant??null, brand_key:ctx.brand_key??null,
        country:ctx.country??null, signal_type:'FOOTPRINT_COUNT', product_family:null,
        signal_key:'ALL', value_number:best[1], value_text:null,
        value_unit:'verified_count', source_url:ref0?ref0.url:null,
        citation_title:ref0?ref0.title:null, snippet:String(best[2]).slice(0,500),
        confidence:ref0?0.6:0.3, method:'AI_MODE_SYNTHESIS', as_of_period:asOf, dq_flags:null,
      });
    } else {
      signals.push({
        job_id:ctx.job_id??null, merchant:ctx.merchant??null, brand_key:ctx.brand_key??null,
        country:ctx.country??null, signal_type:'FOOTPRINT_COUNT', product_family:null,
        signal_key:'ALL', value_number:null, value_text:'UNPARSEABLE',
        value_unit:null, source_url:ref0?ref0.url:null,
        citation_title:ref0?ref0.title:null, snippet:answer.slice(0,200),
        confidence:0.0, method:'AI_MODE_SYNTHESIS', as_of_period:asOf, dq_flags:'UNPARSEABLE',
      });
    }
  }
  out.push({ json: { raw, signals } });
}
return out;
"""

# ---------------------------------------------------------------------------
# Build RAW / SIGNAL MERGE — same as previous workflows
# ---------------------------------------------------------------------------
JS_BUILD_RAW_MERGE = (
    f"const target = '{RAW_TABLE}';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(RAW_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = $input.all().map(i=>i.json.raw)\n"
    "  .filter(r=>r && r.job_id!==null && r.job_id!==undefined && r.question_kind);\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', '); const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.ai_run_id=s.ai_run_id AND t.job_id=s.job_id AND t.question_kind=s.question_kind `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

JS_BUILD_SIGNAL_MERGE = (
    f"const target = '{SIGNAL_TABLE}';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(SIGNAL_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = [];\n"
    "for(const it of $input.all()){ for(const s of (it.json.signals||[])){ if(s) rows.push(s); } }\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+lit(runId)+', '+COLS.slice(1).map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', '); const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.ai_run_id=s.ai_run_id AND t.job_id=s.job_id AND t.signal_type=s.signal_type `\n"
    "  + `AND COALESCE(t.country,'')=COALESCE(s.country,'') AND t.signal_key=s.signal_key `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

RUN_ID_EXPR = "{{ $('Set run_id').first().json.run_id }}"
GET_JOBS_SQL = (
    f"SELECT job_id, merchant, country, region_code, enterprise_flag\n"
    f"FROM {JOBS_TABLE}\n"
    "WHERE country_basis = 'TIER3_EU' AND status = 'APPROVED'\n"
    "ORDER BY merchant, country"
)
START_RUN_SQL = (
    f"INSERT INTO {RUNS_TABLE} (ai_run_id, engine, jobs_requested, status)\n"
    f"VALUES ('{RUN_ID_EXPR}', 'google_ai_mode', "
    "{{ $('Get Approved Jobs').all().length }}, 'RUNNING')"
)
COMPLETE_RUN_SQL = (
    f"UPDATE {RUNS_TABLE} t SET t.jobs_processed=r.jp, t.questions_asked=r.qa, t.api_calls=r.ac,\n"
    f"  t.signals_grounded=COALESCE(g.sg,0), t.signals_withheld=r.sw, t.est_cost_usd=r.ec,\n"
    "  t.ended_at=CURRENT_TIMESTAMP(), t.status='COMPLETE'\n"
    f"FROM (SELECT COUNT(DISTINCT job_id) AS jp, COUNT(*) AS qa, COUNT(*) AS ac,\n"
    f"  SUM(IFF(dq_flags LIKE '%NO_CITATIONS%',1,0)) AS sw, COUNT(*)*0.02 AS ec\n"
    f"  FROM {RAW_TABLE} WHERE ai_run_id='{RUN_ID_EXPR}') r\n"
    f"CROSS JOIN (SELECT COUNT(*) AS sg FROM {SIGNAL_TABLE} WHERE ai_run_id='{RUN_ID_EXPR}') g\n"
    f"WHERE t.ai_run_id='{RUN_ID_EXPR}'"
)
MARK_DONE_SQL = (
    f"UPDATE {JOBS_TABLE} SET status='DONE', run_id='{RUN_ID_EXPR}'\n"
    "WHERE status='APPROVED' AND country_basis='TIER3_EU'"
)
CORTEX_EXTRACT_SQL = f"CALL {SCHEMA}.SP_AI_MODE_EXTRACT('{RUN_ID_EXPR}', 'claude-sonnet-4-6', 0, FALSE)"
CORTEX_COUNTBASIS_SQL = f"CALL {SCHEMA}.SP_AI_MODE_COUNT_BASIS('{RUN_ID_EXPR}', 'claude-sonnet-4-6', 0)"

SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}

def _node(nid, name, ntype, tv, pos, params, credentials=None, once=False):
    n = {"id":nid,"name":name,"type":ntype,"typeVersion":tv,"position":pos,"parameters":params}
    if credentials: n["credentials"] = credentials
    if once: n["executeOnce"] = True
    return n

def build():
    nodes = [
        _node("t_trigger","Manual Trigger","n8n-nodes-base.manualTrigger",1,[240,300],{}),
        _node("t_runid","Set run_id","n8n-nodes-base.set",3.4,[440,300],{
            "assignments":{"assignments":[{"id":"a","name":"run_id","type":"string",
            "value":"={{ 'tier3-eu-' + $now.format('yyyyLLdd-HHmmss') }}"}]},"options":{}}),
        _node("t_getjobs","Get Approved Jobs","n8n-nodes-base.snowflake",1,[640,300],{
            "operation":"executeQuery","query":GET_JOBS_SQL},credentials=SNOWFLAKE_CRED),
        _node("t_startrun","Start run","n8n-nodes-base.snowflake",1,[840,140],{
            "operation":"executeQuery","query":"="+START_RUN_SQL},credentials=SNOWFLAKE_CRED,once=True),
        _node("t_loop","Loop Over Jobs","n8n-nodes-base.splitInBatches",3,[1040,300],{
            "batchSize":1,"options":{}}),
        _node("t_buildq","Build questions","n8n-nodes-base.code",2,[1260,400],{
            "mode":"runOnceForAllItems","jsCode":JS_BUILD_QUESTIONS}),
        _node("t_http","SerpApi AI Mode","n8n-nodes-base.httpRequest",4.2,[1460,400],{
            "method":"GET","url":"https://serpapi.com/search.json","sendQuery":True,
            "queryParameters":{"parameters":[
                {"name":"engine","value":"google_ai_mode"},
                {"name":"q","value":"={{ $json.question }}"},
                {"name":"gl","value":"={{ $json.gl || undefined }}"},
                {"name":"hl","value":"={{ $json.hl || 'en' }}"},
            ]},"authentication":"genericCredentialType","genericAuthType":"httpQueryAuth",
            "options":{"response":{"response":{"responseFormat":"json"}}}},
            credentials={"httpQueryAuth":{"id":"REPLACE_ME","name":"SerpApi key (api_key query param)"}}),
        _node("t_parse","Parse + gate signals","n8n-nodes-base.code",2,[1660,400],{
            "mode":"runOnceForAllItems","jsCode":JS_PARSE_AND_GATE}),
        _node("t_rawsql","Build RAW MERGE","n8n-nodes-base.code",2,[1860,400],{
            "mode":"runOnceForAllItems","jsCode":JS_BUILD_RAW_MERGE}),
        _node("t_rawmerge","MERGE raw","n8n-nodes-base.snowflake",1,[2060,400],{
            "operation":"executeQuery","query":"={{ $json.sql }}"},credentials=SNOWFLAKE_CRED),
        _node("t_sigsql","Build SIGNAL MERGE","n8n-nodes-base.code",2,[2260,400],{
            "mode":"runOnceForAllItems","jsCode":JS_BUILD_SIGNAL_MERGE}),
        _node("t_sigmerge","MERGE signals","n8n-nodes-base.snowflake",1,[2460,400],{
            "operation":"executeQuery","query":"={{ $json.sql }}"},credentials=SNOWFLAKE_CRED),
        _node("t_complete","Complete run","n8n-nodes-base.snowflake",1,[1260,180],{
            "operation":"executeQuery","query":"="+COMPLETE_RUN_SQL},credentials=SNOWFLAKE_CRED,once=True),
        _node("t_done","Mark jobs DONE","n8n-nodes-base.snowflake",1,[1460,180],{
            "operation":"executeQuery","query":"="+MARK_DONE_SQL},credentials=SNOWFLAKE_CRED,once=True),
        _node("t_cortex","Cortex extract facts","n8n-nodes-base.snowflake",1,[1660,180],{
            "operation":"executeQuery","query":"="+CORTEX_EXTRACT_SQL},credentials=SNOWFLAKE_CRED,once=True),
        _node("t_cb","Cortex count_basis","n8n-nodes-base.snowflake",1,[1860,180],{
            "operation":"executeQuery","query":"="+CORTEX_COUNTBASIS_SQL},credentials=SNOWFLAKE_CRED,once=True),
    ]
    connections = {
        "Manual Trigger":{"main":[[{"node":"Set run_id","type":"main","index":0}]]},
        "Set run_id":{"main":[[{"node":"Get Approved Jobs","type":"main","index":0}]]},
        "Get Approved Jobs":{"main":[[
            {"node":"Loop Over Jobs","type":"main","index":0},
            {"node":"Start run","type":"main","index":0}]]},
        "Loop Over Jobs":{"main":[
            [{"node":"Complete run","type":"main","index":0}],
            [{"node":"Build questions","type":"main","index":0}]]},
        "Build questions":{"main":[[{"node":"SerpApi AI Mode","type":"main","index":0}]]},
        "SerpApi AI Mode":{"main":[[{"node":"Parse + gate signals","type":"main","index":0}]]},
        "Parse + gate signals":{"main":[[{"node":"Build RAW MERGE","type":"main","index":0}]]},
        "Build RAW MERGE":{"main":[[{"node":"MERGE raw","type":"main","index":0}]]},
        "MERGE raw":{"main":[[{"node":"Build SIGNAL MERGE","type":"main","index":0}]]},
        "Build SIGNAL MERGE":{"main":[[{"node":"MERGE signals","type":"main","index":0}]]},
        "MERGE signals":{"main":[[{"node":"Loop Over Jobs","type":"main","index":0}]]},
        "Complete run":{"main":[[{"node":"Mark jobs DONE","type":"main","index":0}]]},
        "Mark jobs DONE":{"main":[[{"node":"Cortex extract facts","type":"main","index":0}]]},
        "Cortex extract facts":{"main":[[{"node":"Cortex count_basis","type":"main","index":0}]]},
    }
    return {"name":"fp_tier3_eu_discovery","nodes":nodes,"connections":connections,
            "active":False,"settings":{"executionOrder":"v1"},"pinData":{},
            "meta":{"templateCredsSetupCompleted":False},
            "tags":[{"name":"footprint-option15"},{"name":"tier3-eu"}]}

def main():
    out = Path(__file__).with_name("fp_tier3_eu_discovery.json")
    out.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out}")

if __name__ == "__main__":
    main()
