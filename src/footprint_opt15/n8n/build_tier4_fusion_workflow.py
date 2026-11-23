"""Tier 4 Fusion: Google search + Google Maps for 48 gap/contaminated brand×country pairs.

Run:  python src/footprint_opt15/n8n/build_tier4_fusion_workflow.py

Two SerpApi search strategies per target:
  A) Regular Google search targeting Wikipedia / brand sites for published counts
  B) Google Maps pin count (only for pairs with est. <20 stores)

Combined: ~70 SerpApi calls. Cost: ~$1.40 | Runtime: ~5 minutes
"""
from __future__ import annotations
import json
from pathlib import Path

SCHEMA = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"
SEARCH_RAW_TABLE = f"{SCHEMA}.LANDING_GOOGLE_SEARCH_RAW"
PLACES_TABLE = f"{SCHEMA}.LANDING_EXT_PLACES"
RUNS_TABLE = f"{SCHEMA}.AI_MODE_RUNS"

SEARCH_RAW_COLS = [
    "run_id", "brand", "country", "search_type", "query", "engine",
    "answer_box_text", "knowledge_graph_text", "organic_snippets",
    "extracted_count", "source_url", "source_title",
    "confidence", "dq_flags", "raw_payload",
]

# ---------------------------------------------------------------------------
# Country center coordinates for Google Maps searches
# ---------------------------------------------------------------------------
COUNTRY_COORDS = {
    "AUSTRIA": "@47.5,13.0,7z", "BELGIUM": "@50.8,4.3,8z",
    "CZECH REPUBLIC": "@49.8,15.5,7z", "DENMARK": "@56.0,10.0,7z",
    "FINLAND": "@64.0,26.0,5z", "FRANCE": "@46.6,2.0,6z",
    "GERMANY": "@51.2,10.4,6z", "GREECE": "@39.0,22.0,6z",
    "ICELAND": "@64.9,-18.5,6z", "IRELAND": "@53.4,-7.7,7z",
    "ITALY": "@42.5,12.5,6z", "LUXEMBOURG": "@49.8,6.1,10z",
    "MONACO": "@43.7,7.4,14z", "NETHERLANDS": "@52.2,5.3,8z",
    "NORWAY": "@62.0,10.0,5z", "POLAND": "@52.0,19.0,6z",
    "PORTUGAL": "@39.5,-8.0,7z", "SPAIN": "@40.0,-3.7,6z",
    "SWEDEN": "@62.0,15.0,5z", "SWITZERLAND": "@46.8,8.2,8z",
    "UNITED KINGDOM": "@54.0,-2.0,6z",
}

# Location type per brand (for Google Maps search terms)
LOC = {
    "MARRIOTT": "Marriott hotels",
    "IHG HOTELS": "IHG hotels",
    "RADISSON": "Radisson hotels",
    "SCANDIC HOTELS": "Scandic hotels",
    "NH HOTEL GROUP": "NH hotels",
    "STARBUCKS": "Starbucks",
    "BURGER KING": "Burger King",
    "SSP": "SSP food outlets airport",
    "DOLCE & GABBANA": "Dolce Gabbana store",
    "LUXOTTICA": "Sunglass Hut OR LensCrafters OR Ray-Ban store",
    "SUBDUED": "Subdued clothing store",
    "EUROPCAR": "Europcar",
}

LOC_NOUN = {
    "MARRIOTT": "hotels", "IHG HOTELS": "hotels", "RADISSON": "hotels",
    "SCANDIC HOTELS": "hotels", "NH HOTEL GROUP": "hotels",
    "STARBUCKS": "stores", "BURGER KING": "restaurants",
    "SSP": "outlets", "DOLCE & GABBANA": "stores",
    "LUXOTTICA": "stores", "SUBDUED": "stores", "EUROPCAR": "branches",
}

# ---------------------------------------------------------------------------
# JS: Build Google search queries
# ---------------------------------------------------------------------------
JS_BUILD_SEARCHES = r"""
const runId = $('Set run_id').first().json.run_id;

const LOC_NOUN = {
  'MARRIOTT':'hotels','IHG HOTELS':'hotels','RADISSON':'hotels',
  'SCANDIC HOTELS':'hotels','NH HOTEL GROUP':'hotels',
  'STARBUCKS':'coffee shops','BURGER KING':'restaurants',
  'SSP':'food outlets','DOLCE & GABBANA':'boutiques',
  'LUXOTTICA':'optical stores','SUBDUED':'stores','EUROPCAR':'branches',
};

const MAPS_QUERY = {
  'MARRIOTT':'Marriott hotels','SCANDIC HOTELS':'Scandic hotels',
  'STARBUCKS':'Starbucks','BURGER KING':'Burger King',
  'SSP':'SSP airport food','DOLCE & GABBANA':'Dolce Gabbana',
  'LUXOTTICA':'Sunglass Hut','SUBDUED':'Subdued',
  'EUROPCAR':'Europcar rental','RADISSON':'Radisson hotels',
  'IHG HOTELS':'IHG hotels','NH HOTEL GROUP':'NH hotels',
};

const COORDS = {
  'AUSTRIA':'@47.5,13.0,7z','BELGIUM':'@50.8,4.3,8z',
  'CZECH REPUBLIC':'@49.8,15.5,7z','DENMARK':'@56.0,10.0,7z',
  'FINLAND':'@64.0,26.0,5z','FRANCE':'@46.6,2.0,6z',
  'GERMANY':'@51.2,10.4,6z','GREECE':'@39.0,22.0,6z',
  'ICELAND':'@64.9,-18.5,6z','IRELAND':'@53.4,-7.7,7z',
  'ITALY':'@42.5,12.5,6z','LUXEMBOURG':'@49.8,6.1,10z',
  'MONACO':'@43.7,7.4,14z','NETHERLANDS':'@52.2,5.3,8z',
  'NORWAY':'@62.0,10.0,5z','POLAND':'@52.0,19.0,6z',
  'PORTUGAL':'@39.5,-8.0,7z','SPAIN':'@40.0,-3.7,6z',
  'SWEDEN':'@62.0,15.0,5z','SWITZERLAND':'@46.8,8.2,8z',
  'UNITED KINGDOM':'@54.0,-2.0,6z',
};

function bk(name){ return String(name||'').toUpperCase().replace(/[^A-Z0-9]+/g,' ').trim(); }

const out = [];
for(const item of $input.all()){
  const j = item.json;
  const brand = String(j.BRAND||j.brand||'').trim();
  const country = String(j.COUNTRY||j.country||'').trim();
  const est = j.EST_STORES || j.est_stores || 999;
  const key = bk(brand);
  const noun = LOC_NOUN[key] || 'locations';

  // Strategy A: Regular Google search for published counts
  const gQuery = `"${brand}" "${country}" number of ${noun} site:wikipedia.org OR site:${brand.toLowerCase().replace(/[^a-z]/g,'')}.com`;
  out.push({ json: {
    run_id: runId, brand: key, country: country.toUpperCase(),
    search_type: 'GOOGLE_SEARCH', engine: 'google',
    query: gQuery, gl: null, hl: 'en',
    maps_ll: null, est_stores: est,
  }});

  // Strategy B: Google Maps (only if estimated stores < 25)
  if(est < 25){
    const mq = MAPS_QUERY[key] || brand;
    const ll = COORDS[country.toUpperCase()] || null;
    if(ll){
      out.push({ json: {
        run_id: runId, brand: key, country: country.toUpperCase(),
        search_type: 'GOOGLE_MAPS', engine: 'google_maps',
        query: mq, gl: null, hl: 'en',
        maps_ll: ll, est_stores: est,
      }});
    }
  }
}
return out;
"""

# ---------------------------------------------------------------------------
# JS: Parse results from both search types
# ---------------------------------------------------------------------------
JS_PARSE_RESULTS = r"""
function toInt(raw){
  const d = String(raw||'').replace(/[,\s]/g,'');
  if(/^\d+$/.test(d) && d.length <= 6) return parseInt(d, 10);
  const m = String(raw||'').match(/(\d[\d,]*)/);
  if(m){ const v = m[1].replace(/,/g,''); if(/^\d+$/.test(v) && v.length <= 6) return parseInt(v,10); }
  return null;
}

const NOUNS = ['locations','location','stores','store','hotels','hotel','restaurants','restaurant',
  'branches','branch','outlets','outlet','shops','shop','boutiques','boutique','cafes','cafe',
  'properties','property','sites','site','resorts','resort','clubs','club'];
const NOUN_RE = new RegExp('([0-9][0-9,\\.\\s]{0,9})\\s*\\+?\\s*(?:'+NOUNS.join('|')+')\\b','ig');

const builds = $('Build searches').all();
const inputs = $input.all();
const out = [];

for(let idx = 0; idx < inputs.length; idx++){
  const ctx = (builds[idx] && builds[idx].json) ? builds[idx].json : {};
  const payload = inputs[idx].json || {};
  const meta = payload.search_metadata || {};
  const engine = ctx.engine || 'google';
  const flags = [];

  if(engine === 'google_maps'){
    // Google Maps: count local_results — force array
    const raw_lr = payload.local_results;
    const results = Array.isArray(raw_lr) ? raw_lr : (raw_lr && raw_lr.places ? raw_lr.places : []);
    const count = results.length;
    const firstUrl = (count > 0 && results[0].place_id)
      ? 'https://www.google.com/maps/place/?q=place_id:' + results[0].place_id
      : (meta.google_maps_url || null);
    
    out.push({ json: {
      run_id: ctx.run_id, brand: ctx.brand, country: ctx.country,
      search_type: 'GOOGLE_MAPS', query: ctx.query, engine: 'google_maps',
      answer_box_text: null, knowledge_graph_text: null,
      organic_snippets: JSON.stringify((results || []).slice(0,5).map(r=>(r && r.title)||'')),
      extracted_count: count > 0 ? count : null,
      source_url: firstUrl,
      source_title: 'Google Maps pin count',
      confidence: count > 0 ? 0.85 : 0.0,
      dq_flags: count === 0 ? 'NO_RESULTS' : (count >= 20 ? 'CAPPED_AT_20' : null),
      raw_payload: JSON.stringify(payload).slice(0, 500000),
    }});
  } else {
    // Regular Google: extract from answer_box, knowledge_graph, organic_results
    const ab = payload.answer_box || {};
    const kg = payload.knowledge_graph || {};
    const raw_org = payload.organic_results;
    const organic = Array.isArray(raw_org) ? raw_org : [];
    
    const abText = ab.snippet || ab.answer || ab.result || '';
    const kgText = kg.description || '';
    const snippets = organic.slice(0,5).map(r => r.snippet || '').join('\n');
    const allText = [abText, kgText, snippets].join('\n');
    
    // Try to extract a count
    let best = null;
    const countryLow = String(ctx.country||'').toLowerCase();
    const lines = allText.split(/\n/).map(s=>s.trim()).filter(Boolean);
    for(const line of lines){
      NOUN_RE.lastIndex = 0;
      let m;
      while((m = NOUN_RE.exec(line)) !== null){
        const v = toInt(m[1]);
        if(v === null || v > 50000 || v === 0) continue;
        const mentions = line.toLowerCase().includes(countryLow);
        const cand = [mentions ? 1 : 0, v, line];
        if(best === null || cand[0] > best[0] || (cand[0] === best[0] && cand[1] > best[1])) best = cand;
      }
    }
    
    // Get best source URL (prefer Wikipedia)
    let srcUrl = null, srcTitle = null;
    for(const r of organic){
      if(r.link && r.link.includes('wikipedia.org')){ srcUrl = r.link; srcTitle = r.title; break; }
    }
    if(!srcUrl && organic[0]){ srcUrl = organic[0].link; srcTitle = organic[0].title; }
    
    if(!allText.trim()) flags.push('EMPTY_RESULTS');
    
    out.push({ json: {
      run_id: ctx.run_id, brand: ctx.brand, country: ctx.country,
      search_type: 'GOOGLE_SEARCH', query: ctx.query, engine: 'google',
      answer_box_text: abText || null,
      knowledge_graph_text: kgText || null,
      organic_snippets: snippets.slice(0, 2000) || null,
      extracted_count: best ? best[1] : null,
      source_url: srcUrl,
      source_title: srcTitle,
      confidence: best ? (srcUrl && srcUrl.includes('wikipedia') ? 0.8 : 0.6) : 0.0,
      dq_flags: flags.length ? flags.join('|') : (best ? null : 'NO_COUNT_EXTRACTED'),
      raw_payload: JSON.stringify(payload).slice(0, 500000),
    }});
  }
}
return out;
"""

# ---------------------------------------------------------------------------
# JS: Build MERGE for search results
# ---------------------------------------------------------------------------
JS_BUILD_SEARCH_MERGE = (
    f"const target = '{SEARCH_RAW_TABLE}';\n"
    "const runId = $('Set run_id').first().json.run_id;\n"
    f"const COLS = {json.dumps(SEARCH_RAW_COLS)};\n"
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
    "const rows = $input.all().map(i=>i.json).filter(r=>r && r.brand);\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+COLS.map(c=>lit(c==='run_id'?runId:r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', '); const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.run_id=s.run_id AND t.brand=s.brand AND t.country=s.country AND t.search_type=s.search_type `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

# ---------------------------------------------------------------------------
# SQL statements
# ---------------------------------------------------------------------------
RUN_ID_EXPR = "{{ $('Set run_id').first().json.run_id }}"

GET_TARGETS_SQL = f"""
WITH gaps AS (
    SELECT UPPER(TRIM(r.merchant)) AS brand, UPPER(TRIM(r.country)) AS country,
           p.internal_stores AS planet_pts,
           CASE WHEN UPPER(TRIM(r.merchant)) IN ('MARRIOTT','SCANDIC HOTELS','RADISSON','IHG HOTELS','NH HOTEL GROUP')
                  THEN ROUND(p.internal_stores / 1.5)
                WHEN UPPER(TRIM(r.merchant)) IN ('LUXOTTICA','DOLCE & GABBANA','SUBDUED')
                  THEN ROUND(p.internal_stores / 5.0)
                ELSE ROUND(p.internal_stores / 3.0) END AS est_stores
    FROM {SCHEMA}.LANDING_AI_MODE_RAW r
    INNER JOIN {SCHEMA}.INT_INTERNAL_FOOTPRINT p
      ON (CASE WHEN UPPER(TRIM(p.merchant))='BURGER KING / KING FOODS' THEN 'BURGER KING' ELSE UPPER(TRIM(p.merchant)) END) = UPPER(TRIM(r.merchant))
      AND UPPER(TRIM(p.country)) = UPPER(TRIM(r.country)) AND p.internal_stores > 0
    WHERE r.ai_run_id LIKE 'tier3-eu-%' AND r.dq_flags LIKE '%NO_VERIFIABLE_DATA%'
),
contaminated AS (
    SELECT column1 AS brand, column2 AS country, 50 AS planet_pts, 25 AS est_stores FROM VALUES
      ('SCANDIC HOTELS','NORWAY'),('MARRIOTT','AUSTRIA'),('MARRIOTT','GREECE'),
      ('MARRIOTT','NETHERLANDS'),('EUROPCAR','ICELAND'),('EUROPCAR','SWEDEN')
)
SELECT brand, country, planet_pts, est_stores FROM gaps
UNION ALL
SELECT c.brand, c.country, c.planet_pts, c.est_stores FROM contaminated c
WHERE NOT EXISTS (SELECT 1 FROM gaps g WHERE g.brand=c.brand AND g.country=c.country)
ORDER BY brand, country
"""

START_RUN_SQL = (
    f"INSERT INTO {RUNS_TABLE} (ai_run_id, engine, jobs_requested, status)\n"
    f"VALUES ('{RUN_ID_EXPR}', 'google+google_maps', "
    "{{ $('Get targets').all().length }}, 'RUNNING')"
)

COMPLETE_RUN_SQL = (
    f"UPDATE {RUNS_TABLE} t SET t.jobs_processed = r.cnt, t.questions_asked = r.cnt,\n"
    f"  t.api_calls = r.cnt, t.est_cost_usd = r.cnt * 0.02,\n"
    "  t.ended_at = CURRENT_TIMESTAMP(), t.status = 'COMPLETE'\n"
    f"FROM (SELECT COUNT(*) AS cnt FROM {SEARCH_RAW_TABLE} WHERE run_id = '{RUN_ID_EXPR}') r\n"
    f"WHERE t.ai_run_id = '{RUN_ID_EXPR}'"
)

SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}

def _node(nid, name, ntype, tv, pos, params, credentials=None, once=False):
    n = {"id": nid, "name": name, "type": ntype, "typeVersion": tv, "position": pos, "parameters": params}
    if credentials:
        n["credentials"] = credentials
    if once:
        n["executeOnce"] = True
    return n


def build():
    nodes = [
        _node("f_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("f_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [440, 300], {
            "assignments": {"assignments": [{"id": "a", "name": "run_id", "type": "string",
             "value": "={{ 'fusion-' + $now.format('yyyyLLdd-HHmmss') }}"}]}, "options": {}}),
        _node("f_targets", "Get targets", "n8n-nodes-base.snowflake", 1, [640, 300], {
            "operation": "executeQuery", "query": GET_TARGETS_SQL}, credentials=SNOWFLAKE_CRED),
        _node("f_startrun", "Start run", "n8n-nodes-base.snowflake", 1, [840, 140], {
            "operation": "executeQuery", "query": "=" + START_RUN_SQL}, credentials=SNOWFLAKE_CRED, once=True),
        _node("f_loop", "Loop Over Targets", "n8n-nodes-base.splitInBatches", 3, [1040, 300], {
            "batchSize": 1, "options": {}}),
        _node("f_build", "Build searches", "n8n-nodes-base.code", 2, [1260, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_SEARCHES}),
        # SerpApi HTTP — engine is dynamic per item
        _node("f_http", "SerpApi search", "n8n-nodes-base.httpRequest", 4.2, [1460, 400], {
            "method": "GET", "url": "https://serpapi.com/search.json", "sendQuery": True,
            "queryParameters": {"parameters": [
                {"name": "engine", "value": "={{ $json.engine }}"},
                {"name": "q", "value": "={{ $json.query }}"},
                {"name": "gl", "value": "={{ $json.gl || undefined }}"},
                {"name": "hl", "value": "={{ $json.hl || 'en' }}"},
                {"name": "ll", "value": "={{ $json.maps_ll || undefined }}"},
            ]}, "authentication": "genericCredentialType", "genericAuthType": "httpQueryAuth",
            "options": {"response": {"response": {"responseFormat": "json"}}}},
            credentials={"httpQueryAuth": {"id": "REPLACE_ME", "name": "SerpApi key (api_key query param)"}}),
        _node("f_parse", "Parse results", "n8n-nodes-base.code", 2, [1660, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_PARSE_RESULTS}),
        _node("f_mergesql", "Build MERGE SQL", "n8n-nodes-base.code", 2, [1860, 400], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_SEARCH_MERGE}),
        _node("f_merge", "MERGE results", "n8n-nodes-base.snowflake", 1, [2060, 400], {
            "operation": "executeQuery", "query": "={{ $json.sql }}"}, credentials=SNOWFLAKE_CRED),
        _node("f_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1260, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL}, credentials=SNOWFLAKE_CRED, once=True),
    ]
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get targets", "type": "main", "index": 0}]]},
        "Get targets": {"main": [[
            {"node": "Loop Over Targets", "type": "main", "index": 0},
            {"node": "Start run", "type": "main", "index": 0}]]},
        "Loop Over Targets": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],
            [{"node": "Build searches", "type": "main", "index": 0}]]},
        "Build searches": {"main": [[{"node": "SerpApi search", "type": "main", "index": 0}]]},
        "SerpApi search": {"main": [[{"node": "Parse results", "type": "main", "index": 0}]]},
        "Parse results": {"main": [[{"node": "Build MERGE SQL", "type": "main", "index": 0}]]},
        "Build MERGE SQL": {"main": [[{"node": "MERGE results", "type": "main", "index": 0}]]},
        "MERGE results": {"main": [[{"node": "Loop Over Targets", "type": "main", "index": 0}]]},
    }
    return {
        "name": "fp_tier4_fusion",
        "nodes": nodes, "connections": connections,
        "active": False, "settings": {"executionOrder": "v1"}, "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "footprint-option15"}, {"name": "tier4-fusion"}],
    }


def main():
    out = Path(__file__).with_name("fp_tier4_fusion.json")
    out.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
