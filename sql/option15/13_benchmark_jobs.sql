/*  13_benchmark_jobs.sql  –  Seed BENCHMARK_BRANDS and BENCHMARK discovery jobs.
    Run once.  Safe to re-run (TRUNCATE + re-INSERT for brands; idempotent INSERT
    for jobs via NOT EXISTS guard).
    Schema: DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15
*/
USE SCHEMA DEV_PRESENTATION_AAB.CROSSSELL_FOOTPRINT_OPT15;

-- 1. Reference table: the 20 benchmark brands with priority markets and comparison data
CREATE TABLE IF NOT EXISTS BENCHMARK_BRANDS (
    brand                    VARCHAR NOT NULL,
    priority_country         VARCHAR NOT NULL,
    region_code              VARCHAR(2),
    location_type            VARCHAR NOT NULL,
    domain                   VARCHAR,
    benchmark_planet_active  NUMBER,
    benchmark_opt1           NUMBER,
    benchmark_opt15          NUMBER,
    benchmark_unserved       NUMBER,
    inserted_at              TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

TRUNCATE TABLE IF EXISTS BENCHMARK_BRANDS;

INSERT INTO BENCHMARK_BRANDS
    (brand, priority_country, region_code, location_type, domain,
     benchmark_planet_active, benchmark_opt1, benchmark_opt15, benchmark_unserved)
VALUES
    ('Accor',              'France',         'FR', 'hotels and resorts',                      'accor.com',                186, 412, 398, 212),
    ('Marriott',           'United Kingdom',  'GB', 'hotels and resorts',                      'marriott.com',              74, 158, 164,  90),
    ('Radisson',           'Germany',         'DE', 'hotels and resorts',                      'radissonhotels.com',        43,  81,  78,  35),
    ('IHG Hotels',         'United Kingdom',  'GB', 'hotels and resorts',                      'ihg.com',                  109, 286, 271, 162),
    ('Hilton',             'France',          'FR', 'hotels and resorts',                      'hilton.com',                24,  61,  64,  40),
    ('Four Seasons Hotels','United States',   'US', 'hotels and resorts',                      'fourseasons.com',            9,  28,  26,  17),
    ('Soho House',         'United Kingdom',  'GB', 'members clubs and hotels',                'sohohouse.com',             11,  17,  18,   7),
    ('NH Hotel Group',     'Spain',           'ES', 'hotels and resorts',                      'nh-hotels.com',             38,  92,  88,  50),
    ('Rosewood Hotels',    'United Kingdom',  'GB', 'hotels and resorts',                      'rosewoodhotels.com',         5,   9,  10,   5),
    ('Scandic Hotels',     'Sweden',          'SE', 'hotels',                                  'scandichotels.com',         61,  93,  91,  30),
    ('Starbucks',          'United Kingdom',  'GB', 'stores, cafes, and coffee shops',         'starbucks.com',            148, 376, 392, 244),
    ('Burger King',        'Spain',           'ES', 'restaurants',                             'burgerking.com',            57, 231, 218, 161),
    ('Pret A Manger',      'United Kingdom',  'GB', 'stores, cafes, and restaurants',          'pret.co.uk',               93, 184, 179,  86),
    ('Caffè Nero',         'United Kingdom',  'GB', 'cafes and coffee shops',                  'caffenero.com',            126, 311, 302, 176),
    ('SSP',                'United Kingdom',  'GB', 'food and beverage outlets',               'foodtravelexperts.com',     72, 196, 207, 135),
    ('Gucci',              'Italy',           'IT', 'stores and boutiques',                    'gucci.com',                 58,  86,  82,  24),
    ('Chanel',             'France',          'FR', 'stores and boutiques',                    'chanel.com',                41,  69,  67,  26),
    ('Dolce & Gabbana',    'Italy',           'IT', 'stores and boutiques',                    'dolcegabbana.com',          29,  52,  49,  20),
    ('Sephora',            'France',          'FR', 'stores',                                  'sephora.com',              118, 283, 276, 158),
    ('Avolta',             'Spain',           'ES', 'duty-free shops and travel retail outlets','avoltaworld.com',           47, 136, 142, NULL);

-- 2. Seed 20 discovery jobs (one per brand), country_basis = 'BENCHMARK'.
--    The Build questions node in n8n generates 3 questions per job using BENCHMARK_BRANDS metadata.
INSERT INTO FOOTPRINT_DISCOVERY_JOBS
    (job_id, merchant, country, region_code, status, enterprise_flag, country_basis)
SELECT 2000 + ROW_NUMBER() OVER (ORDER BY brand),
       brand,
       priority_country,
       region_code,
       'APPROVED',
       'Y',
       'BENCHMARK'
FROM BENCHMARK_BRANDS
WHERE NOT EXISTS (
    SELECT 1 FROM FOOTPRINT_DISCOVERY_JOBS WHERE country_basis = 'BENCHMARK'
)
ORDER BY brand;
