{{ config(alias="DIM_OPERATOR_RESOLUTION") }}

-- One row per served operator (the Salesforce account name on each CCL row),
-- resolved to a canonical operating entity and an ultimate parent group using
-- Planet's own Salesforce account hierarchy. This is the honest substitute for a
-- Dun & Bradstreet match: no D&B licence or DUNS field exists anywhere upstream,
-- so `duns` is always NULL and reserved for a future licensed match. (The
-- public-register enrichment path -- SEC EDGAR / UK Companies House -- is
-- documented in docs/methodology.md; it is intentionally not built.)
--
-- parent_group feeds the warm-intro rollups: one parent relationship spanning
-- several brands/countries is the lever the commercial team pulls. The grain is
-- the operator NAME, so a name shared by several SF accounts takes the parent
-- that holds the most served sites, and parent_groups_seen > 1 flags the
-- ambiguity honestly. Payment/administrative umbrellas (acquirers, banks, till
-- providers, frame agreements) are not operators: non_operator flags them and an
-- umbrella ultimate parent is ignored so it can never become a warm intro.

WITH served AS (
    -- OPERATOR_MAP's exact universe, re-keyed to carry the representative SF account.
    SELECT
        m.operator              AS operator_raw,
        c.sf_account_id,
        COUNT(DISTINCT c.address) AS sites,
        COUNT(DISTINCT c.uid)     AS terminals
    FROM {{ ref('stg_ccl_customer') }} c
    JOIN {{ ref('operator_map') }} m
        ON m.brand = c.brand AND m.country = c.country AND m.operator = c.operator
    GROUP BY m.operator, c.sf_account_id
),

sfa AS (
    SELECT account_id, account_name, type, parent_id, ultimate_parent_id_c, ultimate_parent_c
    FROM {{ source('ccl_curated', 'curated_salesforce_account') }}
    WHERE NOT COALESCE(is_deleted, FALSE)
),

has_children AS (
    SELECT DISTINCT parent_id AS account_id FROM sfa WHERE parent_id IS NOT NULL
),

linked AS (
    SELECT
        s.operator_raw, s.sf_account_id, s.sites, s.terminals,
        a.account_id, a.account_name, a.parent_id,
        p.account_name AS parent_name,
        COALESCE(a.ultimate_parent_id_c, a.account_id)                 AS up_id,
        COALESCE(a.ultimate_parent_c, up.account_name, a.account_name) AS up_name,
        (k.account_id IS NOT NULL)                                     AS has_children,
        -- Planet's own tax-free / payment umbrella accounts are not operator groups.
        REGEXP_LIKE(
            UPPER(COALESCE(a.ultimate_parent_c, up.account_name, '')),
            '^(SAS )?PLANET (PAYMENT|TAX FREE|ACQUIRING|HEADQUARTERS|LIVE DEMO).*|^PREMIER TAX FREE.*|^FINTRAX.*'
        ) AS planet_parent,
        -- Payment/administrative umbrellas as the account itself -> non_operator.
        COALESCE(UPPER(TRIM(a.type)) IN ('ACQUIRER', 'BANK', 'TILL PROVIDER'), FALSE)
            OR REGEXP_LIKE(UPPER(COALESCE(a.account_name, s.operator_raw)), '.*FRAME(WORK)? AGREEMENT.*') AS acct_umbrella,
        -- ... and as a different ultimate parent -> ignored as a group.
        COALESCE(a.ultimate_parent_id_c, a.account_id) <> a.account_id
            AND (
                COALESCE(UPPER(TRIM(up.type)) IN ('ACQUIRER', 'BANK', 'TILL PROVIDER'), FALSE)
                OR REGEXP_LIKE(UPPER(COALESCE(a.ultimate_parent_c, up.account_name, '')), '.*FRAME(WORK)? AGREEMENT.*')
            ) AS umbrella_parent
    FROM served s
    LEFT JOIN sfa a  ON a.account_id  = s.sf_account_id
    LEFT JOIN sfa p  ON p.account_id  = a.parent_id
    LEFT JOIN sfa up ON up.account_id = a.ultimate_parent_id_c
    LEFT JOIN has_children k ON k.account_id = a.account_id
),

resolved AS (
    SELECT
        operator_raw, sf_account_id, sites, terminals, acct_umbrella,
        CASE WHEN account_id IS NULL THEN 'UNRESOLVED'
             WHEN planet_parent      THEN 'SF_SELF_PLANET_PARENT_IGNORED'
             WHEN umbrella_parent    THEN 'SF_SELF_UMBRELLA_PARENT_IGNORED'
             WHEN up_id = account_id THEN 'SF_SELF'
             ELSE 'SF_PARENT' END AS resolution_basis,
        CASE WHEN account_id IS NULL THEN NULL
             WHEN planet_parent OR umbrella_parent THEN account_id
             ELSE up_id END AS parent_group_sf_id,
        UPPER(REGEXP_REPLACE(TRIM(
            CASE WHEN account_id IS NULL THEN operator_raw
                 WHEN planet_parent OR umbrella_parent THEN account_name
                 ELSE up_name END), '\\s+', ' ')) AS parent_group,
        UPPER(REGEXP_REPLACE(TRIM(
            CASE WHEN account_id IS NULL THEN operator_raw
                 WHEN planet_parent OR umbrella_parent OR has_children OR parent_id IS NULL OR parent_name IS NULL
                     THEN account_name
                 ELSE parent_name END), '\\s+', ' ')) AS canonical_operator
    FROM linked
),

ranked AS (
    SELECT
        r.*,
        SUM(sites)     OVER (PARTITION BY operator_raw, parent_group) AS grp_sites,
        SUM(terminals) OVER (PARTITION BY operator_raw, parent_group) AS grp_terminals,
        COUNT(*)       OVER (PARTITION BY operator_raw)               AS sf_accounts,
        COUNT(DISTINCT parent_group) OVER (PARTITION BY operator_raw) AS parent_groups_seen,
        -- any umbrella account behind the name flags it (abstain over a false warm intro)
        BOOLOR_AGG(acct_umbrella) OVER (PARTITION BY operator_raw)    AS non_operator
    FROM resolved r
)

SELECT
    operator_raw,
    canonical_operator,
    parent_group,
    CAST(NULL AS VARCHAR) AS duns,
    IFF(resolution_basis = 'UNRESOLVED', 'OPERATOR_MAP.OPERATOR',
        'SALESFORCE.ULTIMATE_PARENT_ID_C') AS source,
    parent_group_sf_id,
    sf_account_id,
    sf_accounts,
    parent_groups_seen,
    (parent_group <> UPPER(REGEXP_REPLACE(TRIM(operator_raw), '\\s+', ' '))) AS rolls_up_to_other,
    resolution_basis,
    CURRENT_TIMESTAMP() AS resolved_at,
    non_operator
FROM ranked
-- Dominant parent group by served sites; inside it, prefer a real SF-hierarchy
-- row over a fallback so parent_group_sf_id is the true root.
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY operator_raw
    ORDER BY grp_sites DESC, grp_terminals DESC, parent_group,
             IFF(resolution_basis IN ('SF_PARENT', 'SF_SELF'), 0, 1),
             sites DESC, terminals DESC, sf_account_id
) = 1
