-- ============================================================================
-- 02_enterprise_population.sql  —  Option 1.5 Enterprise population (run as DATA_SCIENTIST)
--
-- Loads the Enterprise book (external_docs/Enterprise_brands.xlsx) as the POPULATION
-- spine for Option 1.5: the universe of brands we pursue, with Planet's INTERNAL
-- signals (served store count, CCC revenue, enterprise flag, AE owner, SF mapping).
--
-- CONFIDENTIALITY: the workbook holds AE names, CCC revenue and SF account ids. It is
-- git-ignored and NEVER committed. The rows live ONLY here in Snowflake. The two RAW
-- tables are populated by src/footprint_opt15/enterprise/load_population.py (the only
-- place the xlsx is parsed); this script just defines the tables + the cleaned view.
--
-- TRUST: the workbook's revenue / store counts are INTERNAL REFERENCE figures (labelled
-- WORKBOOK_CCC_AGG), not ground truth. External sizing comes from Option A (totals) and
-- Google Places (candidate locations); see the opt15 marts.
-- ============================================================================
USE ROLE DATA_SCIENTIST;
USE WAREHOUSE DATA_SCIENCE;

-- Objects are fully qualified so the script runs statement-by-statement without a
-- current-schema context (and so the view body resolves correctly at CREATE time).

-- ----------------------------------------------------------------------------
-- Sheet "enterprise (S2R+BB)" — raw brand book: segment tab, brand, AE owner, revenue.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_BOOK_RAW (
    source_tab     VARCHAR        COMMENT 'Workbook tab: backbook (BB) or sell-to-renew (S2R)',
    brand          VARCHAR        COMMENT 'Brand label as written in the book',
    owner_ae       VARCHAR        COMMENT 'Account Executive / owner (CONFIDENTIAL)',
    total_revenue  FLOAT          COMMENT 'Workbook revenue total (CONFIDENTIAL, internal reference)',
    loaded_at      TIMESTAMP_NTZ  DEFAULT CURRENT_TIMESTAMP()
)
COMMENT = 'Enterprise_brands.xlsx sheet "enterprise (S2R+BB)". Confidential; loaded by load_population.py; never committed.';

-- ----------------------------------------------------------------------------
-- Sheet "gen_brand_enterprise" — brand -> SF mapping, internal served count, revenue, flags.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_BRAND_MAP_RAW (
    enterprise_brand     VARCHAR    COMMENT 'Enterprise brand label (#N/A where none)',
    enterprise_flag_yn   VARCHAR    COMMENT 'Y / N — is this an Enterprise brand',
    brand                VARCHAR    COMMENT 'Brand label',
    sf_account_id        VARCHAR    COMMENT 'Salesforce account id (CONFIDENTIAL; 001R...Qft3FIAR = GENERIC placeholder)',
    sf_account_name      VARCHAR    COMMENT 'Salesforce account name (CONFIDENTIAL)',
    ccc_revenue          FLOAT      COMMENT 'SUM(CCC_REV) — internal revenue (CONFIDENTIAL, reference)',
    internal_store_count NUMBER     COMMENT 'COUNT(*) — internal transacting locations (reference)',
    to_salesforce        VARCHAR    COMMENT 'GENERIC / mapped — SF linkage state',
    branded_flag         VARCHAR    COMMENT 'BRANDED and-or SALESFORCE marker',
    enterprise_flag_col  VARCHAR    COMMENT 'ENTERPRISE flag column',
    loaded_at            TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
)
COMMENT = 'Enterprise_brands.xlsx sheet "gen_brand_enterprise". Confidential; loaded by load_population.py; never committed.';

-- ----------------------------------------------------------------------------
-- Cleaned POPULATION view. Brand grain. Drops non-entities (N/A, Unknown Customer,
-- Other, blanks). brand_key is the normalized join key used by discovery + the marts
-- (uppercased, punctuation -> space, collapsed) so workbook brands line up with
-- Option A evidence and the HQ seed. Internal figures carried as reference only.
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_POPULATION
    COMMENT = 'Option 1.5 Enterprise population spine (brand grain). Internal figures = WORKBOOK_CCC_AGG reference, not ground truth. Non-sizing.'
AS
WITH book AS (
    SELECT
        trim(regexp_replace(upper(brand), '[^A-Z0-9]+', ' ')) AS brand_key,
        any_value(brand)         AS brand,
        any_value(owner_ae)      AS ae_owner,
        any_value(source_tab)    AS source_tab,
        sum(total_revenue)       AS book_total_revenue
    FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_BOOK_RAW
    WHERE brand IS NOT NULL
    GROUP BY 1
),
brand_map AS (
    SELECT
        trim(regexp_replace(upper(brand), '[^A-Z0-9]+', ' ')) AS brand_key,
        any_value(brand)                                              AS brand,
        max(iff(upper(coalesce(enterprise_flag_yn, 'N')) = 'Y', 1, 0)) AS is_enterprise,
        sum(coalesce(internal_store_count, 0))                        AS internal_store_count,
        sum(coalesce(ccc_revenue, 0))                                 AS internal_ccc_revenue,
        any_value(sf_account_id)                                      AS sf_account_id,
        any_value(sf_account_name)                                    AS sf_account_name,
        count(distinct sf_account_id)                                 AS sf_account_count
    FROM DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15.ENTERPRISE_BRAND_MAP_RAW
    WHERE brand IS NOT NULL
    GROUP BY 1
),
joined AS (
    SELECT
        coalesce(m.brand_key, b.brand_key)                 AS brand_key,
        coalesce(m.brand, b.brand)                         AS brand,
        iff(coalesce(m.is_enterprise, 0) = 1, 'Y', 'N')    AS enterprise_flag,
        b.ae_owner,
        b.source_tab,
        coalesce(m.internal_store_count, 0)                AS internal_store_count,
        coalesce(m.internal_ccc_revenue, 0)                AS internal_ccc_revenue,
        b.book_total_revenue,
        m.sf_account_id,
        m.sf_account_name,
        coalesce(m.sf_account_count, 0)                    AS sf_account_count
    FROM brand_map m
    FULL OUTER JOIN book b ON b.brand_key = m.brand_key
)
SELECT
    brand_key,
    brand,
    enterprise_flag,
    ae_owner,
    source_tab,
    internal_store_count,
    internal_ccc_revenue,
    book_total_revenue,
    sf_account_id,
    sf_account_name,
    sf_account_count,
    iff(internal_store_count > 0, 'COVERED', 'LISTED_NO_INTERNAL') AS coverage_status,
    'WORKBOOK_CCC_AGG'          AS internal_basis,
    'UNVERIFIED_ASSUMED_EUR'    AS currency_status
FROM joined
WHERE brand_key IS NOT NULL
  AND brand_key <> ''
  AND brand_key NOT IN ('N A', 'NA', 'UNKNOWN', 'UNKNOWN CUSTOMER', 'OTHER', 'OTHERS', 'MISC', 'MISCELLANEOUS');
