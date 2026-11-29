-- ============================================================================
-- Footprint Intelligence (LIMITED) — 12: operator entity resolution (D&B substitute)
-- DIM_OPERATOR_RESOLUTION: one row per served operator (OPERATOR_MAP.operator, i.e.
-- the SF account name on DIM_CCL_CUSTOMER) -> canonical operating entity -> parent
-- group, resolved from Planet's OWN Salesforce account hierarchy:
--   DIM_CCL_CUSTOMER.SF_ACCOUNT_ID = CURATED_SALESFORCE_ACCOUNT.ACCOUNT_ID
--   -> ULTIMATE_PARENT_ID_C (root account id) / ULTIMATE_PARENT_C (root name).
-- This is the honest substitute for D&B: there is no D&B licence, share or secret
-- and no DUNS column anywhere in PROD_PRESENTATION, so duns stays NULL. The SF
-- hierarchy is internally consistent (walking PARENT_ID reaches ULTIMATE_PARENT_ID_C
-- for every served account, max depth 4, no orphans) and links all ~2.5k operators
-- to ~600 parent groups — ~80% roll up to a different entity.
-- parent_group feeds the warm-intro rollups in 09 (one parent relationship ->
-- several brands/countries). Grain is the operator NAME (OPERATOR_MAP's key): a name
-- shared by several SF accounts takes its dominant parent by served sites, and
-- parent_groups_seen > 1 flags that ambiguity honestly.
-- Payment/administrative umbrella accounts (SF TYPE Acquirer / Bank / Till Provider,
-- or a "frame agreement" container — e.g. UNICRE, REDE POS) are not operators:
-- non_operator flags them, and an umbrella ultimate parent is ignored (the account
-- stands as its own group, like Planet's own parents) so it never becomes a group.
-- Persistent state: CREATE TABLE IF NOT EXISTS + MERGE. A rebuild refreshes the
-- SF-derived columns and NEVER overwrites duns (reserved for a licensed D&B match).
-- Needs OPERATOR_MAP (03); must run before 09 (config.SQL_FILES).
-- ============================================================================

CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION (
    operator_raw        VARCHAR NOT NULL COMMENT 'OPERATOR_MAP.operator = TRIM(DIM_CCL_CUSTOMER.sf_account_name); join key',
    canonical_operator  VARCHAR COMMENT 'Operating entity (upper-case): the account itself if it has child accounts or no parent, else its immediate SF parent (store row -> franchisee/operating company)',
    parent_group        VARCHAR COMMENT 'SF ultimate parent name (upper-case, whitespace-collapsed); warm-intro rollup key',
    duns                VARCHAR COMMENT 'NULL: no D&B source available. Reserved for a licensed D&B match; never written by this file',
    source              VARCHAR COMMENT 'Provenance of parent_group (the SF field it was read from)',
    parent_group_sf_id  VARCHAR COMMENT 'SF ULTIMATE_PARENT_ID_C of the chosen parent (stable id; a few names map to 2 ids)',
    sf_account_id       VARCHAR COMMENT 'Representative SF account for operator_raw (most served sites)',
    sf_accounts         NUMBER  COMMENT 'In-scope SF accounts sharing this operator name',
    parent_groups_seen  NUMBER  COMMENT 'Distinct parent groups across those accounts; > 1 = ambiguous name, dominant (by sites) kept',
    rolls_up_to_other   BOOLEAN COMMENT 'TRUE when parent_group is a different entity than operator_raw itself',
    resolution_basis    VARCHAR COMMENT 'SF_PARENT | SF_SELF | SF_SELF_PLANET_PARENT_IGNORED | SF_SELF_UMBRELLA_PARENT_IGNORED | UNRESOLVED',
    resolved_at         TIMESTAMP_NTZ COMMENT 'When the SF-derived columns were last refreshed',
    non_operator        BOOLEAN COMMENT 'TRUE = payment/administrative umbrella account (SF TYPE Acquirer/Bank/Till Provider or a frame agreement), not an operator; never a warm intro',
    CONSTRAINT pk_dim_operator_resolution PRIMARY KEY (operator_raw)
);

-- Existing builds predate non_operator; add it in place (persistent table, never replaced).
ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION
  ADD COLUMN IF NOT EXISTS non_operator BOOLEAN
  COMMENT 'TRUE = payment/administrative umbrella account (SF TYPE Acquirer/Bank/Till Provider or a frame agreement), not an operator; never a warm intro';

-- Retire operators no longer served (gone from OPERATOR_MAP) unless they carry an
-- identifier a later source added — those are never deleted by a rebuild.
DELETE FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION t
WHERE t.duns IS NULL
  AND NOT EXISTS (SELECT 1 FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
                  WHERE m.operator = t.operator_raw);

-- Upsert one resolution per OPERATOR_MAP operator from the SF hierarchy.
MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION t
USING (
  WITH served AS (
    -- OPERATOR_MAP's exact universe (same CCL rows as 03), now carrying the SF account id.
    SELECT m.operator AS operator_raw, c.sf_account_id,
           COUNT(DISTINCT c.address) AS sites,
           COUNT(DISTINCT c.uid)     AS terminals
    FROM (
      SELECT DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.FP_RESOLVE_BRAND25(brand,customer_name,sf_account_name) AS brand,
             UPPER(TRIM(country)) AS country,
             TRIM(sf_account_name) AS operator,
             sf_account_id, address, uid
      FROM PROD_PRESENTATION.DATAMART.DIM_CCL_CUSTOMER
      WHERE UPPER(TRIM(country)) IN (SELECT country FROM DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_COUNTRY)
    ) c
    JOIN DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.OPERATOR_MAP m
      ON m.brand = c.brand AND m.country = c.country AND m.operator = c.operator
    GROUP BY m.operator, c.sf_account_id
  ),
  sfa AS (
    SELECT account_id, account_name, type, parent_id, ultimate_parent_id_c, ultimate_parent_c
    FROM PROD_PRESENTATION.CURATED.CURATED_SALESFORCE_ACCOUNT
    WHERE NOT COALESCE(is_deleted, FALSE)
  ),
  has_children AS (
    SELECT DISTINCT parent_id AS account_id FROM sfa WHERE parent_id IS NOT NULL
  ),
  linked AS (
    SELECT s.operator_raw, s.sf_account_id, s.sites, s.terminals,
           a.account_id, a.account_name, a.parent_id,
           p.account_name AS parent_name,
           COALESCE(a.ultimate_parent_id_c, a.account_id)                      AS up_id,
           COALESCE(a.ultimate_parent_c, up.account_name, a.account_name)      AS up_name,
           (k.account_id IS NOT NULL)                                          AS has_children,
           -- Planet's own tax-free/payment umbrella accounts are not operator groups.
           REGEXP_LIKE(UPPER(COALESCE(a.ultimate_parent_c, up.account_name, '')),
                       '^(SAS )?PLANET (PAYMENT|TAX FREE|ACQUIRING|HEADQUARTERS|LIVE DEMO).*|^PREMIER TAX FREE.*|^FINTRAX.*') AS planet_parent,
           -- Payment/administrative umbrellas (acquirers, banks, till providers, frame
           -- agreements) are not operators either: as the account -> non_operator, as a
           -- different ultimate parent -> ignored as a group. PSP is not on the list (SF
           -- types RADISSON HOTELS GROUP as PSP).
           COALESCE(UPPER(TRIM(a.type)) IN ('ACQUIRER', 'BANK', 'TILL PROVIDER'), FALSE)
             OR REGEXP_LIKE(UPPER(COALESCE(a.account_name, s.operator_raw)), '.*FRAME(WORK)? AGREEMENT.*') AS acct_umbrella,
           COALESCE(a.ultimate_parent_id_c, a.account_id) <> a.account_id
             AND (COALESCE(UPPER(TRIM(up.type)) IN ('ACQUIRER', 'BANK', 'TILL PROVIDER'), FALSE)
                  OR REGEXP_LIKE(UPPER(COALESCE(a.ultimate_parent_c, up.account_name, '')), '.*FRAME(WORK)? AGREEMENT.*')) AS umbrella_parent
    FROM served s
    LEFT JOIN sfa a  ON a.account_id  = s.sf_account_id
    LEFT JOIN sfa p  ON p.account_id  = a.parent_id
    LEFT JOIN sfa up ON up.account_id = a.ultimate_parent_id_c
    LEFT JOIN has_children k ON k.account_id = a.account_id
  ),
  resolved AS (
    SELECT operator_raw, sf_account_id, sites, terminals, acct_umbrella,
           CASE WHEN account_id IS NULL THEN 'UNRESOLVED'
                WHEN planet_parent      THEN 'SF_SELF_PLANET_PARENT_IGNORED'
                WHEN umbrella_parent    THEN 'SF_SELF_UMBRELLA_PARENT_IGNORED'
                WHEN up_id = account_id THEN 'SF_SELF'
                ELSE 'SF_PARENT' END                                           AS resolution_basis,
           CASE WHEN account_id IS NULL THEN NULL
                WHEN planet_parent OR umbrella_parent THEN account_id
                ELSE up_id END                                                 AS parent_group_sf_id,
           UPPER(REGEXP_REPLACE(TRIM(
             CASE WHEN account_id IS NULL THEN operator_raw
                  WHEN planet_parent OR umbrella_parent THEN account_name
                  ELSE up_name END), '\\s+', ' '))                             AS parent_group,
           UPPER(REGEXP_REPLACE(TRIM(
             CASE WHEN account_id IS NULL THEN operator_raw
                  WHEN planet_parent OR umbrella_parent OR has_children OR parent_id IS NULL OR parent_name IS NULL THEN account_name
                  ELSE parent_name END), '\\s+', ' '))                         AS canonical_operator
    FROM linked
  ),
  ranked AS (
    SELECT r.*,
           SUM(sites)     OVER (PARTITION BY operator_raw, parent_group) AS grp_sites,
           SUM(terminals) OVER (PARTITION BY operator_raw, parent_group) AS grp_terminals,
           COUNT(*)       OVER (PARTITION BY operator_raw)               AS sf_accounts,
           COUNT(DISTINCT parent_group) OVER (PARTITION BY operator_raw) AS parent_groups_seen,
           -- any umbrella account behind the name flags it (abstain over a false warm intro)
           BOOLOR_AGG(acct_umbrella) OVER (PARTITION BY operator_raw)    AS non_operator
    FROM resolved r
  )
  SELECT operator_raw, canonical_operator, parent_group, parent_group_sf_id, sf_account_id,
         sf_accounts, parent_groups_seen, resolution_basis, non_operator,
         (parent_group <> UPPER(REGEXP_REPLACE(TRIM(operator_raw), '\\s+', ' '))) AS rolls_up_to_other,
         IFF(resolution_basis = 'UNRESOLVED', 'OPERATOR_MAP.OPERATOR',
             'PROD_PRESENTATION.CURATED.CURATED_SALESFORCE_ACCOUNT.ULTIMATE_PARENT_ID_C') AS source
  FROM ranked
  -- Dominant parent group by served sites; inside it, prefer a real SF-hierarchy row
  -- over a fallback (Planet/umbrella-parent-ignored / unresolved) so parent_group_sf_id is the root.
  QUALIFY ROW_NUMBER() OVER (PARTITION BY operator_raw
                             ORDER BY grp_sites DESC, grp_terminals DESC, parent_group,
                                      IFF(resolution_basis IN ('SF_PARENT', 'SF_SELF'), 0, 1),
                                      sites DESC, terminals DESC, sf_account_id) = 1
) s
ON t.operator_raw = s.operator_raw
WHEN MATCHED THEN UPDATE SET
    canonical_operator = s.canonical_operator,
    parent_group       = s.parent_group,
    source             = s.source,
    parent_group_sf_id = s.parent_group_sf_id,
    sf_account_id      = s.sf_account_id,
    sf_accounts        = s.sf_accounts,
    parent_groups_seen = s.parent_groups_seen,
    rolls_up_to_other  = s.rolls_up_to_other,
    resolution_basis   = s.resolution_basis,
    non_operator       = s.non_operator,
    resolved_at        = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT
    (operator_raw, canonical_operator, parent_group, duns, source, parent_group_sf_id,
     sf_account_id, sf_accounts, parent_groups_seen, rolls_up_to_other, resolution_basis, resolved_at,
     non_operator)
  VALUES
    (s.operator_raw, s.canonical_operator, s.parent_group, NULL, s.source, s.parent_group_sf_id,
     s.sf_account_id, s.sf_accounts, s.parent_groups_seen, s.rolls_up_to_other, s.resolution_basis,
     CURRENT_TIMESTAMP(), s.non_operator);

-- ----------------------------------------------------------------------------
-- DISABLED: public-register identifier adapter (SEC EDGAR / UK Companies House)
-- ----------------------------------------------------------------------------
-- Status: NOT BUILT, NOT ENABLED — nothing in this block runs. It documents the
-- Option-A (official public register) path for adding legal-entity identifiers to
-- DIM_OPERATOR_RESOLUTION once its prerequisites exist. Checked 2026-11-23: no
-- SEC_EDGAR_UA / COMPANIES_HOUSE_API_KEY secret (cortex secret store empty, no
-- SECRET objects in this schema), no EXTERNAL ACCESS INTEGRATION visible to
-- DATA_SCIENTIST, and DATA_SCIENTIST has no direct account-level grant (so no
-- CREATE INTEGRATION).
--
-- What it would call (free registers built for programmatic access):
--   * UK entities -> Companies House REST API, api.company-information.service.gov.uk
--       GET /search/companies?q=<name>        name -> company number
--       GET /company/<number>                 legal name, status, registered office
--       GET /company/<number>/persons-with-significant-control
--                                             corporate PSC = registered parent,
--                                             i.e. an independent check of parent_group
--     Auth: HTTP Basic with the API key as user name (secret COMPANIES_HOUSE_API_KEY;
--     free key from developer.company-information.service.gov.uk). Limit 600 req / 5 min.
--   * US-listed parents (Marriott, Starbucks, RBI, ...) -> SEC EDGAR
--       GET www.sec.gov/files/company_tickers.json          name/ticker -> CIK
--       GET data.sec.gov/submissions/CIK<10-digit>.json      entity + filing index
--     SEC blocks undeclared automated clients: every request must send a
--     descriptive User-Agent (secret SEC_EDGAR_UA, e.g. "Planet PoC <contact email>").
--     Fair-access limit 10 req/s.
-- These registers issue CIKs and company numbers, NOT DUNS (DUNS is proprietary to
-- Dun & Bradstreet). The adapter therefore adds its own columns and leaves duns NULL:
--   ALTER TABLE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.DIM_OPERATOR_RESOLUTION
--     ADD COLUMN IF NOT EXISTS register_id VARCHAR, register_source VARCHAR,
--                              register_url VARCHAR, register_as_of DATE;
--   (and extends the DELETE guard above to keep rows WHERE register_id IS NOT NULL).
--
-- Prerequisites — run by a role holding CREATE INTEGRATION (e.g. ACCOUNTADMIN):
--   CREATE NETWORK RULE DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.NR_FI_REGISTERS
--     MODE = EGRESS TYPE = HOST_PORT
--     VALUE_LIST = ('api.company-information.service.gov.uk', 'data.sec.gov', 'www.sec.gov');
--   CREATE SECRET DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.COMPANIES_HOUSE_API_KEY
--     TYPE = GENERIC_STRING SECRET_STRING = '<api key>';
--   CREATE SECRET DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SEC_EDGAR_UA
--     TYPE = GENERIC_STRING SECRET_STRING = '<org name> <contact email>';
--   CREATE EXTERNAL ACCESS INTEGRATION FI_REGISTERS_EAI
--     ALLOWED_NETWORK_RULES = (DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.NR_FI_REGISTERS)
--     ALLOWED_AUTHENTICATION_SECRETS = (DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.COMPANIES_HOUSE_API_KEY,
--                                       DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SEC_EDGAR_UA)
--     ENABLED = TRUE;
--   GRANT USAGE ON INTEGRATION FI_REGISTERS_EAI TO ROLE DATA_SCIENTIST;
--   GRANT READ ON SECRET DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.COMPANIES_HOUSE_API_KEY TO ROLE DATA_SCIENTIST;
--   GRANT READ ON SECRET DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.SEC_EDGAR_UA TO ROLE DATA_SCIENTIST;
-- Then: a Python UDF FP_REGISTER_LOOKUP(name VARCHAR, country VARCHAR) RETURNS VARIANT
--   with EXTERNAL_ACCESS_INTEGRATIONS = (FI_REGISTERS_EAI) and
--   SECRETS = ('ch' = ...COMPANIES_HOUSE_API_KEY, 'ua' = ...SEC_EDGAR_UA) (read in the
--   handler via _snowflake.get_generic_secret_string), called once per distinct
--   parent_group / canonical_operator (hundreds of calls, not one per store row) and
--   MERGEd into the register_* columns. Match must be exact-name + country;
--   anything weaker stays unresolved (verify-or-abstain).
-- Governance: register data identifies the legal entity only — it is never a
-- footprint count and never qualifies_for_sizing.
-- ============================================================================
