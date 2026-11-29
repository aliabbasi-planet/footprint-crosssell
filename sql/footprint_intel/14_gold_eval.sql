-- ============================================================================
-- Footprint Intelligence (LIMITED) — 14: hand-labelled gold eval set
-- Ground truth for the Eval lane (src/footprint_intel/eval/harness.py): brand x
-- country site counts read straight off brand filings / annual reports / official
-- IR results documents. Option-A rules: primary issuer sources only, every row
-- carries its resolvable source_url + as_of; no estimates, no aggregators, no
-- inferred zeros except where the filing reconciles the whole network (FNAC ITALY).
--
-- Unit = what the Planner asks for ("how many <BRAND> hotels / stores are operating
-- in <country>"): the brand's own sites. Scope notes per row say what is counted
-- (e.g. FNAC = Fnac banner only, WHITBREAD = Premier Inn hotels, NH = group
-- portfolio). Cells whose filing scope diverges from the brand grain beyond the eval
-- tolerance were left OUT rather than approximated (Scandic Finland: includes
-- Hilton/Crowne Plaza/Holiday Inn hotels; NH Portugal/Ireland: Tivoli/Anantara).
--
-- Canonical, reviewable copy: src/footprint_intel/eval/gold_labels.csv. The MERGE
-- below mirrors it (keyed on brand x country) so a rebuild is idempotent, refreshes
-- a seed row when the CSV changes, and never deletes analyst-added labels.
-- Calibration (eval/calibration.py) stays inert until enough labels exist.
-- ============================================================================
CREATE TABLE IF NOT EXISTS DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.GOLD_EVAL_LABELS (
  brand          STRING,
  country        STRING,
  external_units INT,
  source_url     STRING,
  as_of          DATE,
  note           STRING
);

MERGE INTO DEV_CORE_AAB.FOOTPRINT_INTELLIGENCE.GOLD_EVAL_LABELS t
USING (
  SELECT column1 AS brand, column2 AS country, column3::INT AS external_units,
         column4 AS source_url, column5::DATE AS as_of, column6 AS note
  FROM VALUES
    ('SCANDIC HOTELS', 'SWEDEN', 88, 'https://www.scandichotelsgroup.com/files/Main/13379/4422204/scandic-q3-report-2026-en.pdf', '2026-09-30', 'Q3 2026 interim report p.13 segment Sweden: operating 88 hotels in the country'),
    ('SCANDIC HOTELS', 'NORWAY', 82, 'https://www.scandichotelsgroup.com/files/Main/13379/4422204/scandic-q3-report-2026-en.pdf', '2026-09-30', 'Q3 2026 interim report p.14 segment Norway: nationwide network of 82 hotels'),
    ('SCANDIC HOTELS', 'DENMARK', 27, 'https://www.scandichotelsgroup.com/files/Main/13379/4422204/scandic-q3-report-2026-en.pdf', '2026-09-30', 'Q3 2026 interim report p.16 segment Other Europe: 27 hotels in operation in Denmark'),
    ('SCANDIC HOTELS', 'GERMANY', 9, 'https://www.scandichotelsgroup.com/files/Main/13379/4422204/scandic-q3-report-2026-en.pdf', '2026-09-30', 'Q3 2026 interim report p.16 segment Other Europe: Scandic operates nine hotels in Germany'),
    ('SCANDIC HOTELS', 'POLAND', 2, 'https://www.scandichotelsgroup.com/files/Main/13379/4422204/scandic-q3-report-2026-en.pdf', '2026-09-30', 'Q3 2026 interim report p.16 segment Other Europe: Scandic operates two hotels in Poland'),
    ('NH HOTEL GROUP', 'SPAIN', 83, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'ITALY', 59, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'GERMANY', 47, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'NETHERLANDS', 27, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country (The Netherlands) - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'BELGIUM', 12, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'FRANCE', 9, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'AUSTRIA', 8, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'CZECH REPUBLIC', 4, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'DENMARK', 2, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'SWITZERLAND', 2, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'FINLAND', 1, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'LUXEMBOURG', 1, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'POLAND', 1, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('NH HOTEL GROUP', 'UNITED KINGDOM', 1, 'https://corporate.minor-hotels.com/assets/uploads/2026/02/16114051/WEBL-CCAACC-2025-MHEA-y-opinion-con-EINF-e-informe-de-verificacion-ingles.pdf', '2025-12-31', 'MHEA 2025 annual report p.147 hotels by country - group portfolio (NH / NH Collection / nhow plus Anantara / Tivoli / Avani)'),
    ('WHITBREAD', 'UNITED KINGDOM', 832, 'https://cdn.whitbread.co.uk/media/2026/10/Whitbread-FY27-Interim-Results.pdf', '2026-08-27', 'H1 FY27 results p.12: Premier Inn UK&I 842 hotels less footnoted 6 Ireland and 4 Crown Dependency sites (Guernsey 1 / Isle of Man 1 / Jersey 2) - Premier Inn hotels only'),
    ('WHITBREAD', 'IRELAND', 6, 'https://cdn.whitbread.co.uk/media/2026/10/Whitbread-FY27-Interim-Results.pdf', '2026-08-27', 'H1 FY27 results p.12 footnote 1: six sites in Ireland within Premier Inn UK&I'),
    ('WHITBREAD', 'GERMANY', 74, 'https://cdn.whitbread.co.uk/media/2026/10/Whitbread-FY27-Interim-Results.pdf', '2026-08-27', 'H1 FY27 results p.14: Premier Inn Germany 75 hotels less the footnoted one site in Austria'),
    ('WHITBREAD', 'AUSTRIA', 1, 'https://cdn.whitbread.co.uk/media/2026/10/Whitbread-FY27-Interim-Results.pdf', '2026-08-27', 'H1 FY27 results p.14 footnote 1: one site in Austria within Premier Inn Germany'),
    ('STARBUCKS', 'UNITED KINGDOM', 1424, 'https://www.sec.gov/Archives/edgar/data/829224/000082922426000162/sbux-20260927.htm', '2026-09-27', 'FY2026 Form 10-K coffeehouse data: U.K. 483 company-operated + 941 licensed open at 27 Sep 2026'),
    ('FNAC', 'FRANCE', 205, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 s.1.6.1 p.39: Fnac 219 stores in France incl. 14 outside France (footnote 1) = 205 - Fnac banner only (Darty excluded: 477 in France)'),
    ('FNAC', 'BELGIUM', 14, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 p.18 store network: Belgium 84 stores = 14 Fnac + 70 Vanden Borre - Fnac banner only'),
    ('FNAC', 'SPAIN', 36, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 p.18 store network: Fnac.es 33 owned + 3 franchised Fnac stores'),
    ('FNAC', 'PORTUGAL', 40, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 p.18 store network: Fnac.pt 36 owned + 4 franchised Fnac stores - Fnac banner only (Darty Portugal 9 excluded)'),
    ('FNAC', 'SWITZERLAND', 8, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 p.18 store network: Fnac.ch 8 Fnac stores'),
    ('FNAC', 'ITALY', 0, 'https://www.fnacdarty.com/wp-content/uploads/2026/03/fnac-darty-deu-2025-en-opti.pdf', '2025-12-31', 'URD 2025 p.18 / p.39: Italy network is Unieuro only (269 own + 242 affiliated) - Fnac banner total 317 = FR 219 + BE 14 + ES 36 + PT 40 + CH 8 leaves no Italian Fnac store'),
    ('SOHO HOUSE', 'UNITED KINGDOM', 14, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K table of Soho Houses by geographic location: 14 UK Houses - Houses only (no Soho Works / restaurants / The Ned) - most recent 10-K on EDGAR (no FY2025 10-K filed)'),
    ('SOHO HOUSE', 'SPAIN', 2, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Barcelona + Little Beach House Barcelona'),
    ('SOHO HOUSE', 'GERMANY', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Berlin'),
    ('SOHO HOUSE', 'NETHERLANDS', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Amsterdam'),
    ('SOHO HOUSE', 'GREECE', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho Roc House (Mykonos)'),
    ('SOHO HOUSE', 'FRANCE', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Paris'),
    ('SOHO HOUSE', 'ITALY', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Rome'),
    ('SOHO HOUSE', 'DENMARK', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Copenhagen'),
    ('SOHO HOUSE', 'SWEDEN', 1, 'https://www.sec.gov/Archives/edgar/data/1846510/000095017025047906/shco-20241229.htm', '2024-12-29', 'FY2024 Form 10-K Houses table: Soho House Stockholm')
) s
ON t.brand = s.brand AND t.country = s.country
WHEN MATCHED THEN UPDATE SET
  external_units = s.external_units, source_url = s.source_url, as_of = s.as_of, note = s.note
WHEN NOT MATCHED THEN INSERT (brand, country, external_units, source_url, as_of, note)
  VALUES (s.brand, s.country, s.external_units, s.source_url, s.as_of, s.note);
