"""Reproducible builder for the importable n8n workflow `fp_places_discovery.json`.

Run:  python src/footprint_opt15/n8n/build_workflow.py
Writes fp_places_discovery.json next to this file. Keeping the JS in a generator
guarantees valid JSON and keeps the Code-node logic readable + in version control.

The Code nodes mirror footprint_opt15.validation.checks (brand alias + fuzzy
Jaro-Winkler, country resolution, location classification, dq_flags). Operator-map
resolution + canonical merchant_id refinement happen later in dbt / the Python
re-validation, not in n8n (n8n has no seed access).

Completeness: the Places HTTP node uses n8n's native pagination (Update a Parameter
in Each Request -> body.pageToken from $response.body.nextPageToken) to pull up to 3
pages (~60 stores) per job, with a 2.5s interval because a Places nextPageToken only
becomes valid a moment after the previous response. Breadth beyond that comes from
TILING: seed one job per city via FOOTPRINT_DISCOVERY_JOBS.search_area (the request
builder already appends ", {search_area}" to the query). The Normalize node folds all
pages/items together, so no wiring change is needed.
"""
from __future__ import annotations

import json
from pathlib import Path

JS_BUILD_REQUEST = r"""// Build the Places (New) Text Search body for this enterprise-brand job.
const j = $json;
const area = j.search_area ? `${j.text_query} in ${j.search_area}, ${j.country}`
                           : `${j.text_query} in ${j.country}`;
const body = { textQuery: area, pageSize: 20 };
if (j.region_code) body.regionCode = j.region_code;
if (j.included_type) { body.includedType = j.included_type; body.strictTypeFiltering = true; }
return { json: { ...j, places_body: body } };
"""

JS_NORMALIZE = r"""// Flatten Places results, confirm brand (alias + fuzzy Jaro-Winkler), classify,
// resolve country, derive dq_flags. Mirrors footprint_opt15.validation.checks.
const job = $('Build Places request').first().json;
const runId = $('Set run_id').first().json.run_id;
const aliases = String(job.brand_aliases || job.text_query || '')
  .toLowerCase().split('|').map(s => s.trim()).filter(Boolean);
const THRESHOLD = 0.85;

function stripAccents(s){ return (s||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,''); }
function norm(s){ return stripAccents(String(s||'')).toLowerCase().replace(/[^a-z0-9]+/g,' ').trim(); }
function jaro(a,b){ if(a===b) return a?1:0; const al=a.length, bl=b.length; if(!al||!bl) return 0;
  const md=Math.max(0, Math.floor(Math.max(al,bl)/2)-1);
  const am=new Array(al).fill(false), bm=new Array(bl).fill(false); let m=0;
  for(let i=0;i<al;i++){ const s=Math.max(0,i-md), e=Math.min(i+md+1,bl);
    for(let j=s;j<e;j++){ if(bm[j]||a[i]!==b[j]) continue; am[i]=bm[j]=true; m++; break; } }
  if(!m) return 0; let t=0,k=0;
  for(let i=0;i<al;i++){ if(!am[i]) continue; while(!bm[k]) k++; if(a[i]!==b[k]) t++; k++; }
  t=Math.floor(t/2); return (m/al + m/bl + (m-t)/m)/3; }
function jw(a,b){ const j=jaro(a,b); let p=0;
  for(let i=0;i<Math.min(4,a.length,b.length);i++){ if(a[i]===b[i]) p++; else break; }
  return j + p*0.1*(1-j); }
function matchBrand(name){ const n=norm(name);
  for(const al of aliases){ const a=norm(al); if(a && n.includes(a)) return {score:1.0, method:'alias_substring'}; }
  let best=0; for(const al of aliases){ best=Math.max(best, jw(n, norm(al))); }
  if(best>=THRESHOLD) return {score:Math.round(best*1e4)/1e4, method:'fuzzy_jaro_winkler'};
  return {score:Math.round(best*1e4)/1e4, method:'no_match'}; }

const COUNTRY_ALIASES={USA:'UNITED STATES',US:'UNITED STATES','UNITED STATES OF AMERICA':'UNITED STATES',
  UK:'UNITED KINGDOM','GREAT BRITAIN':'UNITED KINGDOM',TURKIYE:'TURKEY','T\u00dcRKIYE':'TURKEY',
  UAE:'UNITED ARAB EMIRATES',CZECHIA:'CZECH REPUBLIC',KOREA:'SOUTH KOREA'};
function canonCountry(s){ const k=stripAccents(String(s||'')).trim().toUpperCase(); return COUNTRY_ALIASES[k]||k; }
function comp(p,t){ for(const c of (p.addressComponents||[])){ if((c.types||[]).includes(t)) return c.longText||c.shortText; } return null; }
function cityOf(p){ return comp(p,'locality')||comp(p,'postal_town')||comp(p,'administrative_area_level_2'); }
const AIRPORT=['airport','aeroport','terminal','duty free','duty-free'];
const CONC=['mall','shopping','department store','concession','station','service area'];
function classify(name,types){ const h=(norm(name)+' '+(types||[]).join(' '));
  if(AIRPORT.some(x=>h.includes(x))) return 'airport';
  if(CONC.some(x=>h.includes(x))) return 'concession'; return 'own_store'; }

const reqCountry = canonCountry(job.country);
const out=[]; const seen=new Set();
for(const item of $input.all()){
  const places = (item.json.places)||[];
  for(const p of places){
    const name = p.displayName ? p.displayName.text : null;
    const pid = p.id; if(!pid || seen.has(pid)) continue; seen.add(pid);
    const bm = matchBrand(name||'');
    const resolved = bm.method!=='no_match';
    const rc = canonCountry(comp(p,'country')||'');
    const loc = p.location||{}; const flags=[];
    if(!resolved) flags.push('MATCH_UNRESOLVED');
    if(bm.score<THRESHOLD && bm.method!=='operator_map') flags.push('BRAND_MATCH_LOW');
    if(rc && reqCountry && rc!==reqCountry) flags.push('COUNTRY_MISMATCH');
    if(loc.latitude==null||loc.longitude==null) flags.push('NO_GEO');
    if(p.businessStatus && p.businessStatus!=='OPERATIONAL') flags.push('NOT_OPERATIONAL');
    out.push({ json: {
      discovery_run_id: runId, requested_merchant: job.merchant, requested_country: reqCountry,
      search_area: job.search_area || null, place_id: pid, matched_name: name,
      brand_match_score: bm.score, brand_match_method: bm.method,
      merchant_id: resolved ? job.merchant : null, formatted_address: p.formattedAddress || null,
      resolved_country: rc || null, resolved_city: cityOf(p),
      latitude: loc.latitude ?? null, longitude: loc.longitude ?? null,
      location_kind: classify(name, p.types), business_status: p.businessStatus || null,
      place_types: (p.types||[]).join(', '), website: p.websiteUri || null,
      source_url: p.googleMapsUri || null, review_state: 'UNREVIEWED', qualifies_for_sizing: false,
      dq_flags: flags.join('|') || null, raw_payload: JSON.stringify(p)
    }});
  }
}
return out;
"""

JS_BUILD_MERGE = r"""// Build one idempotent MERGE for this job's validated rows.
const target = 'DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.LANDING_EXT_PLACES';
const COLS = ['discovery_run_id','requested_merchant','requested_country','search_area','place_id',
  'matched_name','brand_match_score','brand_match_method','merchant_id','formatted_address',
  'resolved_country','resolved_city','latitude','longitude','location_kind','business_status',
  'place_types','website','source_url','review_state','qualifies_for_sizing','dq_flags','raw_payload'];
function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);
  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return "'"+String(v).replace(/'/g,"''")+"'"; }
const rows = $input.all().map(i=>i.json).filter(r=>r.place_id);
if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no rows */', rows: 0 } }]; }
const values = rows.map(r => '('+COLS.map(c=>lit(r[c])).join(', ')+', CURRENT_TIMESTAMP())').join(',\n');
const cols = COLS.join(', ')+', retrieval_timestamp';
const src = COLS.map(c=>'s.'+c).join(', ')+', s.retrieval_timestamp';
const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\n${values}\nAS s(${cols})) AS s `
  + `ON t.discovery_run_id=s.discovery_run_id AND t.place_id=s.place_id `
  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;
return [{ json: { sql, rows: rows.length } }];
"""

GET_JOBS_SQL = (
    "SELECT merchant, brand_aliases, text_query, country, region_code, search_area, included_type\n"
    "FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS\n"
    "WHERE status = 'APPROVED'"
)
MARK_DONE_SQL = (
    "UPDATE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.FOOTPRINT_DISCOVERY_JOBS\n"
    "SET status = 'DONE', run_id = '{{ $('Set run_id').first().json.run_id }}'\n"
    "WHERE status = 'APPROVED'"
)

# n8n httpRequest v4.2 native pagination: feed Places' nextPageToken back into the
# request body on each subsequent call, stop when no token, cap at 3 pages (~60
# stores). 2.5s interval: a Places pageToken is only valid a moment after issue.
PLACES_PAGINATION = {
    "pagination": {
        "paginationMode": "updateAParameterInEachRequest",
        "parameters": {"parameters": [
            {"type": "body", "name": "pageToken", "value": "={{ $response.body.nextPageToken }}"},
        ]},
        "paginationCompleteWhen": "other",
        "completeExpression": "={{ !$response.body.nextPageToken }}",
        "limitPagesFetched": True,
        "maxRequests": 3,
        "requestInterval": 2500,
    }
}


def _node(node_id, name, node_type, type_version, position, parameters, credentials=None):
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
    return node


def build() -> dict:
    nodes = [
        _node("n_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("n_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [440, 300], {
            "assignments": {"assignments": [{
                "id": "a_runid", "name": "run_id", "type": "string",
                "value": "={{ 'run-' + $now.format('yyyyLLdd-HHmmss') }}",
            }]},
            "options": {},
        }),
        _node("n_getjobs", "Get Approved Jobs", "n8n-nodes-base.snowflake", 1, [640, 300], {
            "operation": "executeQuery", "query": GET_JOBS_SQL,
        }, credentials={"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}),
        _node("n_loop", "Loop Over Jobs", "n8n-nodes-base.splitInBatches", 3, [840, 300], {
            "batchSize": 1, "options": {},
        }),
        _node("n_buildreq", "Build Places request", "n8n-nodes-base.code", 2, [1060, 380], {
            "mode": "runOnceForEachItem", "jsCode": JS_BUILD_REQUEST,
        }),
        _node("n_http", "Places searchText", "n8n-nodes-base.httpRequest", 4.2, [1260, 380], {
            "method": "POST",
            "url": "https://places.googleapis.com/v1/places:searchText",
            "sendHeaders": True,
            "headerParameters": {"parameters": [
                {"name": "Content-Type", "value": "application/json"},
                {"name": "X-Goog-FieldMask",
                 "value": "places.id,places.displayName,places.formattedAddress,places.addressComponents,places.location,places.primaryType,places.types,places.businessStatus,places.websiteUri,places.googleMapsUri,nextPageToken"},
            ]},
            "sendBody": True, "specifyBody": "json", "jsonBody": "={{ $json.places_body }}",
            "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
            "options": PLACES_PAGINATION,
        }, credentials={"httpHeaderAuth": {"id": "REPLACE_ME", "name": "Google Places API key (X-Goog-Api-Key)"}}),
        _node("n_norm", "Normalize + validate", "n8n-nodes-base.code", 2, [1460, 380], {
            "mode": "runOnceForAllItems", "jsCode": JS_NORMALIZE,
        }),
        _node("n_merge_sql", "Build MERGE SQL", "n8n-nodes-base.code", 2, [1660, 380], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_MERGE,
        }),
        _node("n_merge", "MERGE into landing", "n8n-nodes-base.snowflake", 1, [1860, 380], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials={"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}),
        _node("n_done", "Mark jobs DONE", "n8n-nodes-base.snowflake", 1, [1060, 200], {
            "operation": "executeQuery", "query": MARK_DONE_SQL,
        }, credentials={"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}),
    ]

    # splitInBatches v3: output 0 = 'done', output 1 = 'loop'.
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Get Approved Jobs", "type": "main", "index": 0}]]},
        "Get Approved Jobs": {"main": [[{"node": "Loop Over Jobs", "type": "main", "index": 0}]]},
        "Loop Over Jobs": {"main": [
            [{"node": "Mark jobs DONE", "type": "main", "index": 0}],          # output 0 = done
            [{"node": "Build Places request", "type": "main", "index": 0}],    # output 1 = loop
        ]},
        "Build Places request": {"main": [[{"node": "Places searchText", "type": "main", "index": 0}]]},
        "Places searchText": {"main": [[{"node": "Normalize + validate", "type": "main", "index": 0}]]},
        "Normalize + validate": {"main": [[{"node": "Build MERGE SQL", "type": "main", "index": 0}]]},
        "Build MERGE SQL": {"main": [[{"node": "MERGE into landing", "type": "main", "index": 0}]]},
        "MERGE into landing": {"main": [[{"node": "Loop Over Jobs", "type": "main", "index": 0}]]},
    }

    return {
        "name": "fp_places_discovery",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "footprint-option15"}],
    }


def main() -> None:
    out_path = Path(__file__).with_name("fp_places_discovery.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
