"""Reproducible builder for the importable n8n workflow `fp_lead_enrichment.json`.

Run:  python src/footprint_opt15/n8n/build_enrichment_workflow.py
Writes fp_lead_enrichment.json next to this file. Keeping the JS in a generator
guarantees valid JSON and keeps the Code-node logic readable + in version control.

This is the Apollo lead-gen sibling of build_ai_mode_workflow.py / build_workflow.py.
It enriches our seed brands entirely INSIDE DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15:

  Set run_id -> Fetch FX (USD->EUR, ECB via Frankfurter) -> MERGE fx
            -> Get Brands (population x a resolved domain: AI-Mode DOMAIN fact / Places)
            -> Loop (batch 1):
                 Build org request -> Apollo organizations/enrich (firmographics + USD revenue)
               -> Build people body -> Apollo mixed_people/api_search (net-new people, 0 credits)
               -> Pick contact      -> Apollo people/match (work email + status, 1 credit)
               -> Build record (provenance-wrapped fields_json; USD->EUR via the dated FX rate)
               -> MERGE LANDING_APOLLO_RAW (audit) -> MERGE LEAD_ENRICHMENT (structured)
            -> Complete run (LEAD_ENRICHMENT_RUNS)

Mirrors footprint_opt15.enrichment.schema / extract / run_enrichment: every field is a
provenance-wrapped {value, source_url, as_of, confidence, method, grounded}; an uncited
value is WITHHELD, never guessed. Contact name/title/email are PERSONAL DATA, admitted
ONLY from the verified provider (method = APOLLO_VERIFIED) under a recorded lawful basis
(LEGITIMATE_INTEREST_B2B) and kept in fields_json. Everything is Tier B / UNREVIEWED /
qualifies_for_sizing = FALSE: revenue / store-count are LEAD HINTS, never a sizing input.
The Apollo key lives in an n8n credential (Header Auth, x-api-key), never in this JSON.
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA = "DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15"
APOLLO_RAW_TABLE = f"{SCHEMA}.LANDING_APOLLO_RAW"
LEAD_TABLE = f"{SCHEMA}.LEAD_ENRICHMENT"
RUNS_TABLE = f"{SCHEMA}.LEAD_ENRICHMENT_RUNS"
FX_TABLE = f"{SCHEMA}.FX_RATES"
POP_TABLE = f"{SCHEMA}.ENTERPRISE_POPULATION"
AI_FACT_TABLE = f"{SCHEMA}.LANDING_AI_MODE_FACT"
PLACES_TABLE = f"{SCHEMA}.LANDING_EXT_PLACES"

# Column order mirrors the LEAD_ENRICHMENT / LANDING_APOLLO_RAW tables. Governance
# columns (source_tier/kind, review_state, qualifies_for_sizing, timestamps) are NOT
# written here: table DEFAULTs fill them, so a MERGE can never relabel a row as sizing.
LEAD_COLS = [
    "enrichment_run_id", "brand", "brand_key", "legal_name", "hq_country", "hq_city",
    "website", "primary_vertical", "operating_model", "revenue_band", "store_count_hint",
    "fields_json", "fields_grounded", "fields_withheld", "has_contact_pii",
    "pii_lawful_basis", "source_id", "source_name",
]
APOLLO_RAW_COLS = [
    "enrichment_run_id", "brand", "brand_key", "domain", "domain_source", "domain_source_url",
    "org_json", "people_json", "match_json", "annual_revenue_usd", "employees",
    "founded_year", "technologies",
    "people_found", "contact_admitted", "api_calls", "dq_flags",
]

RUN_ID_EXPR = "{{ $('Set run_id').first().json.run_id }}"

# Shared SQL-literal helper injected into every MERGE-builder Code node.
JS_LIT = (
    "function lit(v){ if(v===null||v===undefined) return 'NULL'; if(typeof v==='number') return String(v);\n"
    "  if(typeof v==='boolean') return v?'TRUE':'FALSE'; return \"'\"+String(v).replace(/'/g,\"''\")+\"'\"; }\n"
)

# --- Brand source: population x best resolved domain (AI-Mode DOMAIN fact, else Places).
# We only enrich brands with a RESOLVED, cited domain — Apollo org-enrich needs a domain
# (name alone is unsupported) and a guessed domain would be fabrication.
GET_BRANDS_SQL = (
    "WITH dom_ai AS (\n"
    "  SELECT brand_key, value_text AS domain, source_url AS domain_source_url\n"
    f"  FROM {AI_FACT_TABLE}\n"
    "  WHERE fact_type = 'DOMAIN' AND value_text IS NOT NULL\n"
    "  QUALIFY ROW_NUMBER() OVER (PARTITION BY brand_key ORDER BY retrieval_timestamp DESC) = 1\n"
    "),\n"
    "dom_places AS (\n"
    "  SELECT TRIM(REGEXP_REPLACE(UPPER(requested_merchant), '[^A-Z0-9]+', ' ')) AS brand_key,\n"
    "         ANY_VALUE(website) AS website, ANY_VALUE(source_url) AS website_src\n"
    f"  FROM {PLACES_TABLE}\n"
    "  WHERE website IS NOT NULL\n"
    "  GROUP BY 1\n"
    ")\n"
    "SELECT p.brand, p.brand_key,\n"
    "       COALESCE(da.domain, dp.website)                       AS raw_domain,\n"
    "       CASE WHEN da.domain IS NOT NULL THEN 'AI_MODE_DOMAIN_FACT'\n"
    "            WHEN dp.website IS NOT NULL THEN 'PLACES_WEBSITE' END AS domain_source,\n"
    "       COALESCE(da.domain_source_url, dp.website_src)        AS domain_source_url\n"
    f"FROM {POP_TABLE} p\n"
    "LEFT JOIN dom_ai da     ON da.brand_key = p.brand_key\n"
    "LEFT JOIN dom_places dp ON dp.brand_key = p.brand_key\n"
    "WHERE COALESCE(da.domain, dp.website) IS NOT NULL\n"
    "ORDER BY (p.enterprise_flag = 'Y') DESC, p.brand"
)

START_RUN_SQL = (
    f"INSERT INTO {RUNS_TABLE} (enrichment_run_id, model, grounding_enabled, apollo_enabled, brands_requested, status)\n"
    f"VALUES ('{RUN_ID_EXPR}', 'apollo', FALSE, TRUE, "
    "{{ $('Get Brands').all().length }}, 'RUNNING')"
)
COMPLETE_RUN_SQL = (
    f"UPDATE {RUNS_TABLE}\n"
    f"SET brands_processed      = (SELECT COUNT(*) FROM {LEAD_TABLE} WHERE enrichment_run_id = '{RUN_ID_EXPR}'),\n"
    f"    fields_grounded_total = (SELECT COALESCE(SUM(fields_grounded),0) FROM {LEAD_TABLE} WHERE enrichment_run_id = '{RUN_ID_EXPR}'),\n"
    f"    fields_withheld_total = (SELECT COALESCE(SUM(fields_withheld),0) FROM {LEAD_TABLE} WHERE enrichment_run_id = '{RUN_ID_EXPR}'),\n"
    f"    contacts_admitted     = (SELECT COUNT(*) FROM {LEAD_TABLE} WHERE enrichment_run_id = '{RUN_ID_EXPR}' AND has_contact_pii),\n"
    f"    api_calls             = (SELECT COALESCE(SUM(api_calls),0) FROM {APOLLO_RAW_TABLE} WHERE enrichment_run_id = '{RUN_ID_EXPR}'),\n"
    "    ended_at = CURRENT_TIMESTAMP(), status = 'COMPLETE'\n"
    f"WHERE enrichment_run_id = '{RUN_ID_EXPR}'"
)

# --- Code node: land the dated FX rate (ECB via Frankfurter) for auditable USD->EUR. ----
JS_BUILD_FX_MERGE = (
    "// MERGE the fetched USD->EUR reference rate into FX_RATES (dated, with provenance).\n"
    f"const target = '{FX_TABLE}';\n"
    "const fx = $('Fetch FX').first().json || {};\n"
    "const base = fx.base || 'USD';\n"
    "const date = fx.date || null;\n"
    "const rate = (fx.rates && fx.rates.EUR) || null;\n"
    "const src  = 'https://api.frankfurter.app/latest?from=' + base + '&to=EUR';\n"
    "if(!rate || !date){ return [{ json: { sql: 'SELECT 1 /* no fx rate */', rate: null, date: null, src } }]; }\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT '${base}' AS base_ccy, 'EUR' AS quote_ccy, `\n"
    "  + `${rate} AS rate, '${date}'::date AS rate_date, '${src}' AS source_url) AS s `\n"
    "  + `ON t.base_ccy=s.base_ccy AND t.quote_ccy=s.quote_ccy AND t.rate_date=s.rate_date `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (base_ccy, quote_ccy, rate, rate_date, source_url) `\n"
    "  + `VALUES (s.base_ccy, s.quote_ccy, s.rate, s.rate_date, s.source_url);`;\n"
    "return [{ json: { sql, rate, date, src } }];\n"
)

# --- Code node: normalise the resolved domain for the Apollo org-enrich call. -----------
JS_BUILD_ORG_REQUEST = r"""// Clean the resolved company domain (strip scheme/www/path) for Apollo org enrich.
const j = $json;
function cleanDomain(d){
  if(!d) return null;
  let h = String(d).trim().toLowerCase()
    .replace(/^https?:\/\//,'').replace(/^www\./,'').replace(/^@/,'').split('/')[0].split('?')[0];
  return h || null;
}
return { json: {
  run_id: $('Set run_id').first().json.run_id,
  brand: j.BRAND ?? j.brand ?? null,
  brand_key: j.BRAND_KEY ?? j.brand_key ?? null,
  clean_domain: cleanDomain(j.RAW_DOMAIN ?? j.raw_domain),
  domain_source: j.DOMAIN_SOURCE ?? j.domain_source ?? null,
  domain_source_url: j.DOMAIN_SOURCE_URL ?? j.domain_source_url ?? null,
}};
"""

# --- Code node: build the mixed_people/api_search body (decision-makers at this domain). -
JS_BUILD_PEOPLE_BODY = r"""// api_search body: decision-makers at the brand's domain. 0 credits; no emails here.
const ctx = $('Build org request').first().json;
const domain = ctx.clean_domain;
const body = {
  q_organization_domains_list: domain ? [domain] : [],
  person_titles: ["CFO","Chief Financial Officer","VP Finance","Finance Director","Head of Finance",
    "Head of Payments","VP Payments","Director of Payments","Head of Treasury","Treasury",
    "Head of Retail Operations","Head of Store Operations","Head of Retail","Head of Ecommerce",
    "Chief Commercial Officer","Chief Digital Officer","CEO"],
  person_seniorities: ["owner","founder","c_suite","vp","head","director"],
  include_similar_titles: true,
  per_page: 25,
  page: 1
};
return { json: { people_body: body } };
"""

# --- Code node: pick the top decision-maker (prefer someone Apollo can email). -----------
JS_PICK_CONTACT = r"""// Rank api_search people; prefer a reachable, senior contact. Emit the match body.
const resp = $input.first().json || {};
const people = resp.people || [];
const ORDER = { owner:6, founder:6, c_suite:5, partner:4, vp:4, head:3, director:2, manager:1 };
function rank(p){
  const s = String(p.seniority||'').toLowerCase();
  const reachable = (p.email_status && p.email_status !== 'unavailable') ? 10 : 0;
  return reachable + (ORDER[s] || 0);
}
people.sort((a,b)=>rank(b)-rank(a));
const top = people[0] || null;
const name = top ? (top.name || [top.first_name, top.last_name].filter(Boolean).join(' ') || null) : null;
return [{ json: {
  person_id: top ? (top.id || null) : null,
  person_name: name,
  person_title: top ? (top.title || null) : null,
  person_linkedin: top ? (top.linkedin_url || null) : null,
  people_found: people.length,
  match_body: { id: top ? (top.id || null) : null }
}}];
"""

# --- Code node: assemble the provenance-wrapped record (mirrors enrichment.schema/extract).
JS_BUILD_RECORD = r"""// Assemble LEAD_ENRICHMENT + LANDING_APOLLO_RAW rows with per-field provenance.
const today = new Date().toISOString().slice(0,10);
const ctx = $('Build org request').first().json;
const orgResp = $('Apollo org enrich').first().json || {};
const org = orgResp.organization || {};
const peopleResp = $('Apollo people search').first().json || {};
const pick = $('Pick contact').first().json || {};
const matchResp = $('Apollo people match').first().json || {};
const person = matchResp.person || {};
const fxNode = $('Build FX merge').first().json || {};
const fxRate = fxNode.rate || null, fxSrc = fxNode.src || null, fxDate = fxNode.date || null;

const domain = ctx.clean_domain;
const orgProfile = org.linkedin_url
  || (domain ? ('https://api.apollo.io/api/v1/organizations/enrich?domain=' + domain) : null);

function fld(value, src, method, conf, extra){
  if(value===null || value===undefined || value==='' || (Array.isArray(value) && !value.length)){
    return { value:null, source_url:null, as_of:today, confidence:null, method:'WITHHELD', grounded:false };
  }
  return Object.assign({ value, source_url:src||null, as_of:today,
    confidence: (conf==null?0.7:conf), method: method||'APOLLO', grounded: !!src }, extra||{});
}
function empBand(n){ if(!n) return null;
  if(n<50) return '1-49'; if(n<250) return '50-249'; if(n<1000) return '250-999';
  if(n<5000) return '1000-4999'; if(n<10000) return '5000-9999'; return '10000+'; }

const revUsd = (typeof org.annual_revenue === 'number') ? org.annual_revenue : null;
const revEur = (revUsd != null && fxRate) ? Math.round(revUsd * fxRate) : null;
const emailOk = person.email && !/not_unlocked|email_not_unlocked|^email_/.test(String(person.email));
const techNames = Array.isArray(org.technology_names) ? org.technology_names.filter(Boolean)
  : (Array.isArray(org.current_technologies) ? org.current_technologies.map(t=>t&&t.name).filter(Boolean) : []);

const fields = {
  legal_name:      fld(org.name, orgProfile, 'APOLLO'),
  hq_country:      fld(org.country, orgProfile, 'APOLLO'),
  hq_city:         fld(org.city, orgProfile, 'APOLLO'),
  hq_address:      fld(org.street_address || org.raw_address, orgProfile, 'APOLLO'),
  website:         fld(org.website_url || (org.primary_domain ? ('https://'+org.primary_domain) : null), orgProfile, 'APOLLO'),
  parent_company:  fld(org.owned_by_organization && org.owned_by_organization.name, orgProfile, 'APOLLO'),
  ownership_type:  fld(null),
  operating_model: fld(null),   // Apollo has none; the AI-Mode OPERATING_MODEL fact feeds this in dbt
  primary_vertical:fld(org.industry, orgProfile, 'APOLLO'),
  founded_year:    fld(org.founded_year, orgProfile, 'APOLLO'),
  technologies:    fld(techNames.length ? techNames.join(', ') : null, orgProfile, 'APOLLO', 0.7, { note:'payment/commerce tech in use; competitor-displacement signal' }),
  employee_band:   fld(empBand(org.estimated_num_employees), orgProfile, 'APOLLO'),
  revenue_band:    fld(org.annual_revenue_printed, orgProfile, 'APOLLO'),
  store_count_hint:fld(org.retail_location_count != null ? String(org.retail_location_count) : null, orgProfile, 'APOLLO'),
  revenue_usd:     fld(revUsd != null ? String(revUsd) : null, orgProfile, 'APOLLO', 0.7, { currency:'USD', unit:'annual_revenue' }),
  revenue_eur:     (revEur != null)
                     ? { value:String(revEur), source_url:fxSrc, as_of:fxDate, confidence:0.6,
                         method:'FX_CONVERTED_FROM_USD', grounded:!!fxSrc, currency:'EUR',
                         basis:'Apollo annual_revenue (USD) x ECB reference rate on ' + fxDate }
                     : fld(null),
  contact_name:  fld(person.name || pick.person_name, person.linkedin_url || pick.person_linkedin, 'APOLLO_VERIFIED', 0.8, { lawful_basis:'LEGITIMATE_INTEREST_B2B' }),
  contact_title: fld(person.title || pick.person_title, person.linkedin_url || pick.person_linkedin, 'APOLLO_VERIFIED', 0.8, { lawful_basis:'LEGITIMATE_INTEREST_B2B' }),
  contact_email: emailOk
                   ? { value:person.email, source_url:(person.linkedin_url || pick.person_linkedin || orgProfile),
                       as_of:today, confidence:(person.email_status==='verified'?0.9:0.6), method:'APOLLO_VERIFIED',
                       grounded:true, lawful_basis:'LEGITIMATE_INTEREST_B2B', email_status:(person.email_status||null) }
                   : fld(null),
};

let grounded = 0, total = 0;
for(const k in fields){ total++; if(fields[k].value !== null && fields[k].source_url) grounded++; }
const hasPii = ['contact_name','contact_title','contact_email']
  .some(k => fields[k].value !== null && fields[k].source_url);
const lawful = hasPii ? 'LEGITIMATE_INTEREST_B2B' : null;

const flags = [];
if(!domain) flags.push('NO_DOMAIN');
if(!org || !org.name) flags.push('ORG_NOT_FOUND');
if(!(peopleResp.people || []).length) flags.push('NO_PEOPLE');
if(!fields.contact_email.value) flags.push('NO_EMAIL');

const lead = {
  enrichment_run_id: ctx.run_id, brand: ctx.brand, brand_key: ctx.brand_key,
  legal_name: fields.legal_name.value, hq_country: fields.hq_country.value, hq_city: fields.hq_city.value,
  website: fields.website.value, primary_vertical: fields.primary_vertical.value,
  operating_model: fields.operating_model.value, revenue_band: fields.revenue_band.value,
  store_count_hint: fields.store_count_hint.value, fields_json: JSON.stringify(fields),
  fields_grounded: grounded, fields_withheld: total - grounded,
  has_contact_pii: hasPii, pii_lawful_basis: lawful,
  source_id: 'opt_b_apollo',
  source_name: 'Apollo.io (organizations/enrich + mixed_people/api_search + people/match)',
};
const apollo_raw = {
  enrichment_run_id: ctx.run_id, brand: ctx.brand, brand_key: ctx.brand_key,
  domain: domain, domain_source: ctx.domain_source, domain_source_url: ctx.domain_source_url,
  org_json: JSON.stringify(org).slice(0, 900000),
  people_json: JSON.stringify(peopleResp.people || []).slice(0, 900000),
  match_json: JSON.stringify(person).slice(0, 400000),
  annual_revenue_usd: revUsd, employees: org.estimated_num_employees || null,
  founded_year: (typeof org.founded_year === 'number') ? org.founded_year : null,
  technologies: techNames.length ? techNames.slice(0, 80).join(', ') : null,
  people_found: (peopleResp.people || []).length, contact_admitted: hasPii, api_calls: 3,
  dq_flags: flags.length ? flags.join('|') : null,
};
return [{ json: { lead, apollo_raw } }];
"""

# --- Code node: one idempotent MERGE for this brand's LANDING_APOLLO_RAW row. -----------
JS_BUILD_APOLLO_MERGE = (
    "// One idempotent MERGE for this brand's raw Apollo audit row.\n"
    f"const target = '{APOLLO_RAW_TABLE}';\n"
    f"const COLS = {json.dumps(APOLLO_RAW_COLS)};\n"
    + JS_LIT +
    "const rows = $('Build record').all().map(i=>i.json.apollo_raw).filter(r=>r && r.brand_key);\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no apollo rows */', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+COLS.map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', ');\n"
    "const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.enrichment_run_id=s.enrichment_run_id AND t.brand_key=s.brand_key `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

# --- Code node: one idempotent MERGE for this brand's LEAD_ENRICHMENT row. --------------
JS_BUILD_LEAD_MERGE = (
    "// One idempotent MERGE for this brand's structured LEAD_ENRICHMENT row.\n"
    f"const target = '{LEAD_TABLE}';\n"
    f"const COLS = {json.dumps(LEAD_COLS)};\n"
    + JS_LIT +
    "const rows = $('Build record').all().map(i=>i.json.lead).filter(r=>r && r.brand_key);\n"
    "if(!rows.length){ return [{ json: { sql: 'SELECT 1 /* no lead rows */', rows: 0 } }]; }\n"
    "const values = rows.map(r => '('+COLS.map(c=>lit(r[c])).join(', ')+')').join(',\\n');\n"
    "const cols = COLS.join(', ');\n"
    "const src = COLS.map(c=>'s.'+c).join(', ');\n"
    "const sql = `MERGE INTO ${target} AS t USING (SELECT * FROM VALUES\\n${values}\\nAS s(${cols})) AS s `\n"
    "  + `ON t.enrichment_run_id=s.enrichment_run_id AND t.brand_key=s.brand_key `\n"
    "  + `WHEN NOT MATCHED THEN INSERT (${cols}) VALUES (${src});`;\n"
    "return [{ json: { sql, rows: rows.length } }];\n"
)

SNOWFLAKE_CRED = {"snowflakeApi": {"id": "REPLACE_ME", "name": "Snowflake OPT15 (service)"}}
APOLLO_CRED = {"httpHeaderAuth": {"id": "REPLACE_ME", "name": "Apollo API key (x-api-key header)"}}


def _node(node_id, name, node_type, type_version, position, parameters,
          credentials=None, execute_once=False, on_error=None):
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
    if on_error:
        # Apollo lookups may legitimately return nothing for a brand; keep the item
        # flowing so Build record can WITHHOLD the missing fields instead of aborting.
        node["onError"] = on_error
        node["alwaysOutputData"] = True
    return node


def _apollo_http(node_id, name, position, method, url, *, send_query=None, json_body=None):
    params = {
        "method": method,
        "url": url,
        "authentication": "genericCredentialType",
        "genericAuthType": "httpHeaderAuth",
        "options": {"response": {"response": {"responseFormat": "json"}}},
    }
    if send_query:
        params["sendQuery"] = True
        params["queryParameters"] = {"parameters": send_query}
    if json_body is not None:
        params["sendBody"] = True
        params["specifyBody"] = "json"
        params["jsonBody"] = json_body
    return _node(node_id, name, "n8n-nodes-base.httpRequest", 4.2, position, params,
                 credentials=APOLLO_CRED, on_error="continueRegularOutput")


def build() -> dict:
    nodes = [
        _node("n_trigger", "Manual Trigger", "n8n-nodes-base.manualTrigger", 1, [240, 300], {}),
        _node("n_runid", "Set run_id", "n8n-nodes-base.set", 3.4, [420, 300], {
            "assignments": {"assignments": [{
                "id": "a_runid", "name": "run_id", "type": "string",
                "value": "={{ 'enr-' + $now.format('yyyyLLdd-HHmmss') }}",
            }]},
            "options": {},
        }),
        _node("n_fetchfx", "Fetch FX", "n8n-nodes-base.httpRequest", 4.2, [600, 300], {
            "method": "GET",
            "url": "https://api.frankfurter.app/latest",
            "sendQuery": True,
            "queryParameters": {"parameters": [
                {"name": "from", "value": "USD"},
                {"name": "to", "value": "EUR"},
            ]},
            "options": {"response": {"response": {"responseFormat": "json"}}},
        }, on_error="continueRegularOutput"),
        _node("n_fxsql", "Build FX merge", "n8n-nodes-base.code", 2, [780, 300], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_FX_MERGE,
        }),
        _node("n_fxmerge", "MERGE fx", "n8n-nodes-base.snowflake", 1, [960, 300], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_getbrands", "Get Brands", "n8n-nodes-base.snowflake", 1, [1140, 300], {
            "operation": "executeQuery", "query": GET_BRANDS_SQL,
        }, credentials=SNOWFLAKE_CRED),
        _node("n_startrun", "Start run", "n8n-nodes-base.snowflake", 1, [1320, 140], {
            "operation": "executeQuery", "query": "=" + START_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
        _node("n_loop", "Loop Over Brands", "n8n-nodes-base.splitInBatches", 3, [1320, 300], {
            "batchSize": 1, "options": {},
        }),
        _node("n_orgreq", "Build org request", "n8n-nodes-base.code", 2, [1540, 420], {
            "mode": "runOnceForEachItem", "jsCode": JS_BUILD_ORG_REQUEST,
        }),
        _apollo_http("n_org", "Apollo org enrich", [1720, 420], "GET",
                     "https://api.apollo.io/api/v1/organizations/enrich",
                     send_query=[{"name": "domain", "value": "={{ $json.clean_domain }}"}]),
        _node("n_peoplebody", "Build people body", "n8n-nodes-base.code", 2, [1900, 420], {
            "mode": "runOnceForEachItem", "jsCode": JS_BUILD_PEOPLE_BODY,
        }),
        _apollo_http("n_people", "Apollo people search", [2080, 420], "POST",
                     "https://api.apollo.io/api/v1/mixed_people/api_search",
                     json_body="={{ $json.people_body }}"),
        _node("n_pick", "Pick contact", "n8n-nodes-base.code", 2, [2260, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_PICK_CONTACT,
        }),
        _apollo_http("n_match", "Apollo people match", [2440, 420], "POST",
                     "https://api.apollo.io/api/v1/people/match",
                     send_query=[
                         {"name": "reveal_personal_emails", "value": "false"},
                         {"name": "reveal_phone_number", "value": "false"},
                     ],
                     json_body="={{ $json.match_body }}"),
        _node("n_record", "Build record", "n8n-nodes-base.code", 2, [2620, 420], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_RECORD,
        }),
        _node("n_apollosql", "Build APOLLO_RAW merge", "n8n-nodes-base.code", 2, [2800, 520], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_APOLLO_MERGE,
        }),
        _node("n_apollomerge", "MERGE apollo raw", "n8n-nodes-base.snowflake", 1, [2980, 520], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_leadsql", "Build LEAD merge", "n8n-nodes-base.code", 2, [2800, 320], {
            "mode": "runOnceForAllItems", "jsCode": JS_BUILD_LEAD_MERGE,
        }),
        _node("n_leadmerge", "MERGE lead enrichment", "n8n-nodes-base.snowflake", 1, [2980, 320], {
            "operation": "executeQuery", "query": "={{ $json.sql }}",
        }, credentials=SNOWFLAKE_CRED),
        _node("n_complete", "Complete run", "n8n-nodes-base.snowflake", 1, [1540, 180], {
            "operation": "executeQuery", "query": "=" + COMPLETE_RUN_SQL,
        }, credentials=SNOWFLAKE_CRED, execute_once=True),
    ]

    # splitInBatches v3: output 0 = 'done', output 1 = 'loop'.
    connections = {
        "Manual Trigger": {"main": [[{"node": "Set run_id", "type": "main", "index": 0}]]},
        "Set run_id": {"main": [[{"node": "Fetch FX", "type": "main", "index": 0}]]},
        "Fetch FX": {"main": [[{"node": "Build FX merge", "type": "main", "index": 0}]]},
        "Build FX merge": {"main": [[{"node": "MERGE fx", "type": "main", "index": 0}]]},
        "MERGE fx": {"main": [[{"node": "Get Brands", "type": "main", "index": 0}]]},
        "Get Brands": {"main": [[
            {"node": "Loop Over Brands", "type": "main", "index": 0},  # brand rows drive the loop
            {"node": "Start run", "type": "main", "index": 0},         # side branch: run-log only
        ]]},
        "Loop Over Brands": {"main": [
            [{"node": "Complete run", "type": "main", "index": 0}],        # output 0 = done
            [{"node": "Build org request", "type": "main", "index": 0}],   # output 1 = loop
        ]},
        "Build org request": {"main": [[{"node": "Apollo org enrich", "type": "main", "index": 0}]]},
        "Apollo org enrich": {"main": [[{"node": "Build people body", "type": "main", "index": 0}]]},
        "Build people body": {"main": [[{"node": "Apollo people search", "type": "main", "index": 0}]]},
        "Apollo people search": {"main": [[{"node": "Pick contact", "type": "main", "index": 0}]]},
        "Pick contact": {"main": [[{"node": "Apollo people match", "type": "main", "index": 0}]]},
        "Apollo people match": {"main": [[{"node": "Build record", "type": "main", "index": 0}]]},
        "Build record": {"main": [[
            {"node": "Build LEAD merge", "type": "main", "index": 0},
            {"node": "Build APOLLO_RAW merge", "type": "main", "index": 0},
        ]]},
        "Build LEAD merge": {"main": [[{"node": "MERGE lead enrichment", "type": "main", "index": 0}]]},
        "MERGE lead enrichment": {"main": [[{"node": "Loop Over Brands", "type": "main", "index": 0}]]},
        "Build APOLLO_RAW merge": {"main": [[{"node": "MERGE apollo raw", "type": "main", "index": 0}]]},
        # MERGE apollo raw dead-ends: the LEAD branch returns to the loop so the batch advances once.
    }

    return {
        "name": "fp_lead_enrichment",
        "nodes": nodes,
        "connections": connections,
        "active": False,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": False},
        "tags": [{"name": "footprint-option15"}],
    }


def main() -> None:
    out_path = Path(__file__).with_name("fp_lead_enrichment.json")
    out_path.write_text(json.dumps(build(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
