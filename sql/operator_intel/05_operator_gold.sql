-- ============================================================================
-- Operator Intelligence — 05: GOLD_OPERATOR_LABELS (eval ground truth)
-- Hand-verified operator truth per brand x country, each with a primary source_url
-- (Option-A discipline: a label is admissible only with a resolvable source + as_of).
-- Seeded with web-verified anchors; EXPAND with hand-verified labels to strengthen the
-- operator-match eval (precision/recall of INT_BRAND_OPERATOR vs these labels).
-- ============================================================================
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.GOLD_OPERATOR_LABELS (
    brand             VARCHAR NOT NULL,
    country           VARCHAR NOT NULL,
    operator_name     VARCHAR NOT NULL COMMENT 'The verified operating company / franchisee',
    relationship_type VARCHAR          COMMENT 'COMPANY_OWNED | MASTER_FRANCHISEE | FRANCHISED | JOINT_VENTURE | LICENSEE',
    parent_group      VARCHAR          COMMENT 'Ultimate parent / holding group',
    source_url        VARCHAR NOT NULL COMMENT 'Primary / official source (Option-A)',
    as_of             DATE,
    note              VARCHAR,
    CONSTRAINT pk_gold_operator_labels PRIMARY KEY (brand, country)
);

-- Web-verified anchors (this session). Groupe Bertrand holds the Burger King master
-- franchise for BOTH France and Belgium (bertrand-franchise.com; fr.wikipedia Groupe Bertrand).
MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.GOLD_OPERATOR_LABELS t
USING (
  SELECT * FROM VALUES
    ('BURGER KING','FRANCE','Groupe Bertrand','MASTER_FRANCHISEE','Groupe Bertrand',
     'https://bertrand-franchise.com/franchises/burger-king', '2024-01-01'::DATE,
     'Exclusive BK France master franchise since 2013; ~640 restaurants (2024-25)'),
    ('BURGER KING','BELGIUM','Groupe Bertrand','MASTER_FRANCHISEE','Groupe Bertrand',
     'https://fr.wikipedia.org/wiki/Groupe_Bertrand', '2024-01-01'::DATE,
     'Groupe Bertrand holds the BK master franchise for Belgium and France')
  AS s(brand,country,operator_name,relationship_type,parent_group,source_url,as_of,note)
) s
ON t.brand = s.brand AND t.country = s.country
WHEN NOT MATCHED THEN INSERT (brand,country,operator_name,relationship_type,parent_group,source_url,as_of,note)
  VALUES (s.brand,s.country,s.operator_name,s.relationship_type,s.parent_group,s.source_url,s.as_of,s.note);
