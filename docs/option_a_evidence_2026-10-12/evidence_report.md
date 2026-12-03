# Option A evidence refresh: candidate evidence report

> **PRIVATE · CANDIDATE · NOT HUMAN-REVIEWED · DO NOT PROMOTE**
> Prepared 2026-10-12 for task `task-8246927f`, step `sb721` (plan Step 5, "Resolve the nine-merchant evidence backlog").
> Location: `docs/` is git-ignored (`.gitignore:40`). No seed, Snowflake object or Git-tracked file was changed.
> Every assertion below has human review **PENDING**. Nothing here is a qualified input.

## 1. Scope and rules applied

- Sources: Option A only, per `transform/seeds/external_source_registry.csv`. Enabled rows are `opt_a_filings` (A), `opt_a_registers` (B) and `opt_a_directories` (A). Disabled and not used: Google Places, Marketplace POI, store-locator scraping and third-party scraped feeds.
- No LLM recall was used. No figure below comes from model memory. Each figure is a verbatim snippet tied to a URL.
- Admissibility follows the plan's Step 2 policy:
  - **Primary:** brand IR filings, annual reports, official corporate press releases, official brand pages and directories.
  - **Operator-primary:** an operator's own publications. These are primary only for that operator's own estate and legal facts.
  - **Quarantined leads:** third-party press, compilations, wikis, aggregators and transcript hosts. These are never relabelled as primary.
- Priority order, per the step: BK / King Foods scope, then Starbucks, then Four Seasons and Subdued, then the other five as a short refresh check.
- No complete country list was inferred. Approximate and lower-bound wording is kept as stated. Regional groupings are not turned into country values.

## 2. Unavailable inputs and limitations

1. **No full document was opened.** `web_fetch` was denied in this subagent session because it needs approval that cannot be prompted here. Every quote is a search-engine snippet of the cited URL. A reviewer must open each URL and confirm the quote, its context and its date before any use.
2. **SEC EDGAR was not reachable.** `sec.gov` returned "Your request originates from an undeclared automated tool". No `SEC_EDGAR_UA` secret is stored (`cortex secret list` is empty). Where a snippet showed it, I cited the issuer-IR-hosted copy instead (for example `s203.q4cdn.com` for Starbucks, `rbi.com` and the IR filing CDN for RBI).
3. **No register checks were made.** There is no `COMPANIES_HOUSE_API_KEY`, and the Nordic and Italian registers (Brønnøysundregistrene, Bolagsverket, CVR, Registro Imprese) could not be queried without `web_fetch`. Section 7 lists every register check that is still needed.
4. **Discovery context was incomplete.** `cortex ctx discovery read` returned identical content (the revenue-method audit) for `msg-04aa0e3a`, `msg-1575fb52` and `msg-22d19291`. Merchant blockers held only in the other two discoveries were not available. The merchant list in plan Step 5 was used instead.
5. **Brand directories were not counted.** Without page access, no directory could be read even as a count-only publication. No directory figure in this report is new.
6. **Tool substitution.** The step asked for `apply_patch`, which is not available in this harness. The equivalent file-write tool was used, only under `docs/`.
7. **Concurrent seed changes.** Another workstream changed the seed schemas during this task (uncommitted; see section 6). Seeds were re-read after the change, and the candidates follow the draft layout. No tracked file was edited by this step. `git check-ignore` was not permitted in this session, so ignore status was confirmed with `git status --short --ignored docs`.

## 3. Status vocabulary

| Status | Meaning |
|---|---|
| `PRIMARY_CANDIDATE` | Brand- or issuer-published snippet captured. Needs open-and-verify. |
| `OPERATOR_PRIMARY_CANDIDATE` | Operator-published. Valid only for that operator's own estate and legal facts. |
| `LEAD_QUARANTINED` | Secondary source. Not admissible for qualified use. Names the primary that must be obtained. |
| `CONFLICT` | Admissible or lead sources disagree, or the definitions differ. |
| `UNRESOLVED` | No admissible evidence was found in this pass. |

Every row also carries human review = `PENDING`.

## 4. Nine-merchant readiness summary

| Merchant | Readiness after this pass | Strongest evidence found | Main blocker | Next action owner |
|---|---|---|---|---|
| Burger King / King Foods | **SCOPE_DECISION_REQUIRED** | King Food operator pages naming it master franchisee in DK, SE and NO. DK "over 50" restaurants plus 1 in the Faroe Islands; SE "över 100". RBI: BK China JV ownership. | Customer boundary (King Food vs worldwide BK). No dated King Food counts. Norway boilerplate conflicts. No BK-only 2025 total found. | Account owner (scope); evidence researcher (registers) |
| Starbucks | **PARTIAL_PRIMARY** | IR: 40,990 stores; U.S. 16,864; China 8,011 (2025-09-28). 10-K: "operating in 89 markets". Starbucks, AmRest and Alshaya operator country lists. | Per-market 10-K table not read. Q3 FY26 total seen only in third-party summaries. Greece/Cyprus date unknown. SSP overlap. | Evidence researcher |
| Four Seasons | **CONFLICT** | Issuer boilerplate: 140 hotels and resorts in 47 countries (2026-10-06). | Seed has 141 / 50 with directory rows not verified. Territory handling. Cruising-resort units. | Evidence researcher; data owner (property bridge) |
| Subdued | **LEADS_ONLY** | Press quoting Osit's FY2025 note: 125 stores (105 direct, 20 partnership) and new markets. | No primary dated country list. Definition conflicts (95 vs 125 vs "oltre 130"). Internal reconciliation (Italy, 15 vs 13). | Evidence researcher; Finance/data owners |
| SSP | **PRIMARY_CANDIDATE (aggregate)** | FY2025 results: "around 3,000 units across 38 countries" (year ended 2025-09-30). | Units are not physical sites. Overlap with operated brands (Starbucks, BK). | Evidence researcher; account owner |
| Accor | **PRIMARY_CANDIDATE (aggregate)** | FY2025: 5,836 hotels; "more than 110 countries". | Country breakdown PDF not read. Banner and managed/franchised scope. | Evidence researcher; account owner |
| Marriott | **PRIMARY_CANDIDATE (aggregate, lower bound)** | FY2025: "over 9,800 properties in 145 countries and territories". | Exact count and property list are in the 10-K (not opened). Sub-brand scope. | Evidence researcher |
| Luxottica | **UNRESOLVED** | 2025 URD located (AMF filing D.26-0067). Store counts not captured. | Sunglass Hut banner vs EssilorLuxottica group boundary. Seed relies on Wikipedia and Statista. | Account owner; evidence researcher |
| Dolce & Gabbana | **UNRESOLVED** | None primary. | Private company. No dated primary boutique count. | Evidence researcher |

No qualified total, coverage ratio or opportunity value can follow from this pass.

---

## 5. Merchant evidence

### 5.1 Burger King / King Foods (priority 1)

**Scope finding.** The merchant label `Burger King / King Foods` merges two different customer boundaries:

- **(a) King Food.** Master franchisee for Norway, Sweden, Denmark and (per BK-02) the Faroe Islands. It is the documented Planet relationship (BK-01).
- **(b) Worldwide Burger King under RBI.** Separate master franchisees per market, such as RBI's BK China JV (BK-08).

The current seeds hold 41 worldwide BK country rows (`ext_country_units.csv:15-55`) and 41 BK operator rows (`ext_operator_map.csv:24-64`), all cited to Wikipedia. Most of those countries are outside King Food's territory.

The plan's decision-register default applies: ambiguous scope is withheld. Worldwide BK country counts and whitespace should not be attributed to King Foods until the account owner decides the boundary.

**BK-01 · Planet relationship and territory (Planet-published)**
- Quote: "King Foods, the master franchise owner for Burger King in Scandinavia, were looking for the right partners as part of an overall digitalisation strategy…"
- Quote: "King Food chose to partner with Planet to provide the payment solutions to hundreds of Burger King restaurants in Sweden, Norway and Denmark."
- Source: https://www.weareplanet.com/case-studies/king-foods-scandinavia (Planet case study; undated).
- Supports: the relationship, and Sweden/Norway/Denmark as the territory. It does not give a count ("hundreds").
- Status: `PRIMARY_CANDIDATE` for the relationship only. Corroborate against internal contract data before setting `planet_existing_relationship`.

**BK-02 · Denmark estate (operator-published, lower bound, undated)**
- Quote: "I dag er King Food A/S master franchisetager i Danmark og er ansvarlig for brandet og dets franchisetagere."
- Quote: "Siden da har vi udvidet til over 50 restauranter i Danmark og en enkelt på Færøerne."
- Source: https://burgerking.dk/om-os (official BK Denmark site).
- Supports: King Food is master franchisee in Denmark; more than 50 restaurants in Denmark; 1 in the Faroe Islands.
- Does not support: an exact or dated count, or the split between own-operated and sub-franchised restaurants.
- Note: the entity name varies. The LinkedIn page "Burger King Danmark" says "King Food Danmark A/S". Check on CVR.
- Status: `OPERATOR_PRIMARY_CANDIDATE`. The Faroe Islands are listed separately by the source and must stay separate from DENMARK; check the country-dimension mapping.

**BK-03 · Sweden (operator-published, lower bound, undated boilerplate)**
- Quote: "King Food Sverige AB är masterfranchisetagare i Sverige idag och ansvarar för varumärket franchisetagare."
  - From the release "Burger King firar 50 år i Sverige". The release says the first Swedish restaurant opened in 1976 "exakt 50 år sedan", so it is from 2026; the exact date is unverified.
  - https://www.mynewsdesk.com/se/burger-king/pressreleases/burger-king-firar-50-aar-i-sverige-lanserar-gourmetburgare-med-vaesterbottensost-r-och-svenskt-noetkoett-3453112
- Quote: "Sedan dess har vi expanderat till över 100 restauranger runtom i Sverige."
  - Newsroom boilerplate, not tied to a specific dated release: https://www.mynewsdesk.com/se/burger-king/latest_media
- Status: `OPERATOR_PRIMARY_CANDIDATE` (lower bound).
- Lead: an aggregator lists "King Food AB" in Huddinge. Whether that is the same legal entity as "King Food Sverige AB" is unverified. Check on Bolagsverket.

**BK-04 · Norway (operator-published; counts CONFLICT)**
- Master-franchisee statement: "I dag er King Food A/S masterfranchisee i Norge og har ansvaret for brandet og dets franchisetagere."
  - Source: https://burgerkingno.teamtailor.com/no (operator careers site). The newsroom is titled "Burger King Norge / King Food AS".
- Count conflict within the operator's own newsroom (https://www.mynewsdesk.com/no/burger-king/):
  - Sandefjord release: "Onsdag 5. juni åpnet Burger King sin 97. restaurant i Norge". Its boilerplate in the same release says "I Norge er det 93 Burger King restauranter, og 276 i Skandinavia samlet" (…-3328059).
  - Other releases' boilerplate gives 92/275, 90/275, 88/275 and 86/275. The newsroom landing page says "I Norge er det 97 Burger King-restauranter".
- Supports: King Food is master franchisee in Norway.
- Does not support: any current Norway count. The boilerplate is evidently stale.
- Status: master-franchisee claim `OPERATOR_PRIMARY_CANDIDATE`; counts `CONFLICT`. No Norway count candidate is proposed.

**BK-05 · Scandinavia total (lead)**
- Quote: "we've expanded to over 270 restaurants across Sweden, Denmark and Norway".
- Quote: "King Food AS(N)/AB(S)/AS(DK) is the master franchisee in Scandinavia and is responsible for the brand and its' franchisees."
- Source: https://dk.linkedin.com/company/burgerkingscandi (operator-authored but platform-hosted; undated).
- Status: `LEAD_QUARANTINED`.

**BK-06 · Own-operated vs franchised in Denmark (secondary press citing a register filing)**
- Quote: "Det bekræfter årsregnskabet fra King Food Danmark, der ejer og driver 31 af kædens restauranter her i landet."
- Sources: TV 2 Fyn (https://www.tv2fyn.dk/fyn/hojere-ravarepriser-gor-ondt-pa-burger-kings-danske-restauranter-f6d1a); also Kristeligt Dagblad and Finans.
- Significance: if confirmed, King Food directly operates only part of the Danish estate (compare BK-02's "over 50"). The rest would be sub-franchisee-operated. That matters for which entity is Planet's contracting counterparty at each site.
- Status: `LEAD_QUARANTINED`. The primary is King Food Danmark A/S's 2025 annual report on CVR / Erhvervsstyrelsen (Tier B register).

**BK-07 · Ownership of King Food (CONFLICT, leads only)**
- Store norske leksikon: "Umoe AS solgte i 2020 til østerrikske Ring Holding, som nå er hovedeier av Burger King Scandinavia AS." (https://snl.no/Burger_King)
- Older Danish trade press: "King Food er ejet af den norske restaurantkoncern UMOE Restaurant Group…" (https://byensejendom.dk/article/burger-king-fastholder-ambition-om-50-procent-flere-restauranter-i-danmark-16514; https://franchisehub.dk/nyheder/burger-king-har-sat-turbo-paa-sin-vaekst-i-danmark/)
- Status: `CONFLICT` / `LEAD_QUARANTINED`. Confirm the current owner of King Food AS and Burger King Scandinavia AS on Brønnøysundregistrene.

**BK-08 · BK China operator (issuer-published; worldwide-BK scope only)**
- Quote (RBI FY2025 results, published 2026-02-12): "Subsequent to the transaction, which closed January 30, 2026, CPE owns approximately 83% of the BK China JV, while we own approximately 17% and have a seat on its board of directors."
  - Source: https://www.rbi.com/English/news/news-details/2026/Restaurant-Brands-International-Inc--Reports-Fourth-Quarter-and-Full-Year-2025-Results/default.aspx
- Corroboration (RBI 2025 Form 10-K copy): "In connection with the closing of the Burger King China JV, we entered into a master franchise agreement with the joint venture".
  - https://d18rn0p25nwr6d.cloudfront.net/CIK-0001618756/dde23758-9960-40cd-9e82-3ea4a66a34d7.pdf. This is an IR filing CDN; verify via rbi.com "SEC Filings".
- Status: `PRIMARY_CANDIDATE`. It would replace the Wikipedia citation for `CHINA / CPE (Burger King China)`, but only if worldwide BK is in scope.

**BK-09 · Brand-level totals (UNRESOLVED for 2025)**
- The seed brand total (19,732 restaurants, 125 countries, 2024-12-31; `ext_brand_totals.csv:5`) cites the RBI 2024 10-K on the IR CDN. It was not re-opened.
- For 2025, RBI's IR text gives only an **RBI-wide** figure, which must not be used as a BK total: "over 33,000 restaurants in more than 120 countries and territories as of December 31, 2025".
- No BK-only 2025 restaurant or country count was found in a primary snippet. Wikipedia and blog figures are excluded.
- Lead: Fast Company reports that BK's franchise disclosure document gives "6,650 locations across the United States at the end of fiscal year 2025" (https://www.fastcompany.com/91606879/…). The FDD itself would be the primary.
- Status: `UNRESOLVED`. Primary to open: the RBI 2025 Form 10-K restaurant counts by brand, or the RBI trending schedules on rbi.com "Financial Information".

### 5.2 Starbucks (priority 2)

**SBX-01 · Global store total (issuer IR, exact)**
- Quote: "The company had 107 net store closures in Q4, ending the period with 40,990 stores."
- Source: Starbucks Q4 and full fiscal year 2025 results, period ended 2025-09-28, published 2025-10-29.
  - https://investor.starbucks.com/news/financial-releases/news-details/2025/Starbucks-Reports-Q4-and-Full-Fiscal-Year-2025-Results/default.aspx
  - IR PDF: https://s203.q4cdn.com/326826266/files/doc_financials/2025/q4/SBUX-09-28-2025-Exhibit-99-1.pdf
- Status: `PRIMARY_CANDIDATE`. It supersedes the seed's 40,199 (2024-09-29; `ext_brand_totals.csv:2`).

**SBX-02 · U.S. and China (issuer IR, exact)**
- Quote: "At the end of Q4, stores in the U.S. and China comprised 61% of the company's global portfolio, with 16,864 and 8,011 stores in the U.S. and China, respectively".
- Source: same as SBX-01.
- Status: `PRIMARY_CANDIDATE`. It would replace the compilation-sourced seed rows (World Population Review, 2024-09; `ext_country_units.csv:2-3`).
- Caveat: the China count predates the 2026 conversion of China retail to a licensed JV (SBX-04). The brand footprint is unchanged, but the operator changed after the as-of date.

**SBX-03 · Markets and the per-market table (issuer filing; table not read)**
- Quote: "Starbucks is the premier roaster, marketer, and retailer of specialty coffee in the world, operating in 89 markets."
- The same document contains "Company-operated and Licensed Store Summary as of September 28, 2025". Its table contents were not captured.
- Source: FY2025 Form 10-K, IR copy: https://s203.q4cdn.com/326826266/files/doc_financials/2025/q4/SBUX-9-28-2025-10-K-FINAL.pdf
- Status: "89 markets" is `PRIMARY_CANDIDATE`. The seed has 87 (FY2024). The unit is "markets", not "countries"; keep that unit. Per-market counts are `UNRESOLVED`, and that table is the primary needed to replace the remaining compilation-sourced Starbucks country rows (`ext_country_units.csv:4-14`).

**SBX-04 · China JV (issuer IR)**
- Quote: "In April, Starbucks completed the previously announced transaction with funds managed by Boyu Capital to operate Starbucks retail business in China … Starbucks retains a 40% ownership interest in the joint venture and continues to own and license the Starbucks brand and intellectual property."
- Source: Q3 FY2026 release: https://investor.starbucks.com/news/financial-releases/news-details/2026/Starbucks-Reports-Q3-Fiscal-Year-2026-Results/default.aspx
- Status: `PRIMARY_CANDIDATE`. It corroborates the existing CHINA operator row (`ext_operator_map.csv:23`), which already cites a Starbucks press release.

**SBX-05 · Q3 FY2026 global total (lead only)**
- Third-party summaries (Quartr, Global Coffee Report, BriefGlance, a Webull call transcript) report "ending the period with 41,304 stores" at 2026-06-28.
- No Starbucks-hosted snippet showing the figure was captured.
- Status: `LEAD_QUARANTINED`. Open the issuer PDF to confirm: https://s203.q4cdn.com/326826266/files/doc_financials/2026/q3/3Q26-Earnings-Release-2026-07-29-FINAL.pdf. Earlier releases use the template "ending the period with N stores: X% company-operated and Y% licensed".

**SBX-06 · Alshaya, MENA operator list (brand-published)**
- Quote: "We partner with Alshaya Group to operate Starbucks stores in Bahrain, Egypt, Jordan, Kuwait, Lebanon, Morocco, Oman, Qatar, Saudi Arabia, Turkey and United Arab Emirates in the Middle East and North Africa region."
- Quote: "…operates more than 1,900* Starbucks stores spanning from North Africa through the Middle East and Turkey, to Central Asia."
- Source: https://about.starbucks.com/press/2023/facts-about-starbucks-in-the-middle-east/ (2023, from the URL path).
- The same sentence appears on live Starbucks market pages (undated, retrieved 2026-10-12): https://www.starbucks.ae/en/starbucks-uae, https://www.starbucks.sa/en/starbucks-saudi-arabia, https://www.starbucks.com.kw/en/starbucks-kuwait.
  - Those pages also say "86 markets" and "more than 1,900", so their text is stale against SBX-03.
  - Whether these market sites are licensee-operated is not verified. The draft policy treats the similar `starbucks.com.tr` as an operator site. Use them as corroboration only.
- Licensee role (Starbucks MENA newsroom): "Starbucks stores have been operating in the Middle East since 1999 through a licensing agreement with trading partner and licensee M.H. Alshaya WLL, a private Kuwait family business." (https://mena.starbucks.com/MENA/en/newsroomarticle/sections/about-starbucks/starbucks-mena.html)
- Status: `PRIMARY_CANDIDATE` for the 11 named operator-country pairs.
- Kazakhstan and Azerbaijan (seed rows `ext_operator_map.csv:13-14`) are covered only as "Central Asia", without names. They are `UNRESOLVED`.

**SBX-07 · Alshaya, Greece and Cyprus (operator-published; date unknown)**
- Quote: "Alshaya Group acquires the Starbucks franchise in Greece and Cyprus and becomes the new exclusive owner and operator".
- Quote: "Alshaya Group now operates over 2,000 stores in 13 countries".
- Quote (Starbucks EMEA president, inside the same release): "We are looking forward to working with Alshaya Group to bring Starbucks to even more coffee lovers across Greece and Cyprus."
- Source: https://www.alshaya.com/en/media-centre/alshaya-news/alshaya-group-acquires-the-starbucks-franchise-in-greece-and-cyprus-and-becomes-the-new-exclusive-owner-and-operator/
- Status: `OPERATOR_PRIMARY_CANDIDATE` for two new keys (GREECE, CYPRUS), but the release date and the deal closing must be confirmed.
- `CONFLICT`: Alshaya's "13 countries" cannot be reconciled from snippets with Starbucks' 11 named MENA markets plus "Central Asia" plus Greece and Cyprus.

**SBX-08 · AmRest (operator-published; current operation not confirmed)**
- Quote: "AmRest began its partnership with Starbucks in 2008, when it opened its first café in the Czech Republic. Since then, we have developed Starbucks stores in Czech Republic, Poland, Hungary, Bulgaria, Romania, Slovakia, Germany and Serbia."
- Source: https://www.amrest.eu/en/our-brands/starbucks (undated).
- Status: `OPERATOR_PRIMARY_CANDIDATE`. It would replace the Wikipedia citations (`ext_operator_map.csv:15-21`) and adds **SLOVAKIA** (not in the seed).
- Caveat: "have developed" does not by itself prove current operation (for example Germany). Confirm in AmRest's latest annual report store table by brand and country.
- Role nuance from an older AmRest non-financial statement (title says 2018, filename says 2019): "Starbucks restaurants in Poland, the Czech Republic and Hungary are opened by the companies of AmRest Coffee (owned 82% by AmRest and 18% by Starbucks)… Starbucks restaurants in Romania, Bulgaria, Germany, Slovakia and Serbia are operated by the Group on a franchise basis." (https://www.amrest.eu/sites/default/files/2021-09/Non-financial%20Information%20Statement%20of%20AmRest%20Holdings%20SE%202019.pdf)

**SBX-09 · SSP-operated Starbucks units (UNRESOLVED)**
- No primary snippet established where SSP operates Starbucks units.
- Rule to keep: a unit operated by SSP under the Starbucks brand must not be counted in both the SSP and Starbucks opportunities.
- Primary needed: SSP Annual Report 2025 brand-partner disclosures.

### 5.3 Four Seasons (priority 3)

**FS-01 · Portfolio boilerplate (issuer press releases distributed via PR Newswire)**

All four releases say "Four Seasons currently operates …":

| Release date | Hotels and resorts | Residential properties | Countries |
|---|---|---|---|
| 2025-12-02 | 135 | 59 | 47 |
| 2026-05-11 | 136 | 61 | 47 |
| 2026-05-14 | 136 | 61 | 47 |
| 2026-10-06 | 140 | 61 | 47 |

- 2025-12-02: https://www.prnewswire.com/news-releases/four-seasons-announces-highly-anticipated-opening-in-germany-with-luxury-hotel-in-berlin-302629914.html
- 2026-05-11: https://www.prnewswire.com/news-releases/now-accepting-reservations-four-seasons-hotel-mykonos-introduces-a-luxurious-new-style-for-the-greek-summer-season-302767243.html
- 2026-05-14: https://www.prnewswire.com/news-releases/four-seasons-appoints-robert-fritz-to-executive-chairman-302772688.html
- 2026-10-06: https://www.prnewswire.com/news-releases/step-into-the-holiday-season-four-seasons-celebrates-festive-connection-with-new-traditions-and-meaningful-moments-302898919.html. Quote: "Four Seasons currently operates 140 hotels and resorts and 61 residential properties in major city centres and resort destinations in 47 countries."

Status: `PRIMARY_CANDIDATE`. Confirm the same text on press.fourseasons.com. Residential properties are a separate unit and must not be counted as hotels.

**FS-02 · CONFLICT with the current seed**
- The seed has 141 hotels and resorts in **50** countries ("official property directory", 2026-10-01; `ext_brand_totals.csv:6`) with 50 country rows (`ext_country_units.csv:56-105`).
- The issuer says 140 in **47** countries five days later.
- A likely contributor is that the seed lists territories as separate countries (for example HONG KONG, MACAU, PUERTO RICO, ANGUILLA and FRENCH POLYNESIA appear as rows). This is not established; reconcile property by property.
- Status: `CONFLICT`.

**FS-03 · Physical-unit grain: cruising resort**
- Quote: "Four Seasons Explorer is a 39-metre (129-foot) catamaran that offers 10 staterooms and one Explorer suite." (https://www.fourseasons.com/explorerpalau/accommodations/)
- Four Seasons calls it a "luxury cruising resort in Palau with daily embarkations & disembarkations" (https://www.fourseasons.com/explorerpalau/).
- The seed's `PALAU, 1` row (`ext_country_units.csv:102`) may therefore be a vessel, not a fixed property. Whether such units belong in a physical-site denominator is a grain decision for the plan's Step 3 gate.
- Status: `CONFLICT` (definition). Check whether any other country row includes a vessel; this was not determined here.

**FS-04 · Provenance risk on the existing Four Seasons rows**
- `transform/seeds/poc_merchant_store_finders.csv:7` records the Four Seasons method as `CORTEX_INTEL`, with the note "Cortex knows them well". That is LLM recall, which is excluded.
- The 50 seed rows claim "official property directory" provenance. This pass could not confirm that each row was read from the directory.
- Status: treat every Four Seasons country row as unverified until a reviewer re-checks it against the official directory as a count-only publication. Primary counts alone do not qualify value; the property bridge and comparable revenue remain data-owner work.

### 5.4 Subdued (priority 3)

**SUB-01 · FY2025 store network (secondary press quoting the issuer's note)**
- Quote: "(Il Sole 24 Ore Radiocor) - Roma, 11 mag - Osit … ha approvato il bilancio d'esercizio 2025."
- Quote: "Il numero complessivo dei negozi Subdued nel 2025 ha raggiunto 125 punti vendita (rispetto ai 95 del 2024), di cui 105 a gestione diretta e 20 in partnership. Significativo, aggiunge la nota, il piano di espansione internazionale con l'ingresso in nuovi mercati strategici, tra cui Medio Oriente, Thailandia, Cina, Corea del Sud e il recente ingresso negli Stati Uniti."
- Source: https://www.borsaitaliana.it/borsa/notizie/radiocor/finanza/dettaglio/subdued-nel-2025-ricavi-a-1965-mln-199-trainati-anche-da-estero-nRC_11052026_1636_465101011.html (2026-05-11).
- Corroborated by Teleborsa, FashionUnited IT, MilanoFinanza, Pambianco and FashionNetwork.
- Status: `LEAD_QUARANTINED`. Primary needed: Osit S.p.A.'s own press release, or the bilancio 2025 filed at Registro Imprese.

**SUB-02 · Market entries (chairman quotes in press; leads)**
- Teleborsa (2026-05-11): "Siamo entrati nel mercato mediorientale con la prima apertura a Dubai e abbiamo avviato lo sviluppo nel Sud-Est asiatico con il debutto in Thailandia, consolidando al contempo la nostra presenza in Cina con le aperture di Guangzhou e Hong Kong … l'ingresso nel mercato statunitense, con il flagship di New York a Soho e il punto vendita a Long Island" (https://www.teleborsa.it/News/2026/05/11/subdued-nel-2025-ricavi-record-a-196-5-milioni-di-euro-trainati-dall-estero-79.html)
- Pambianco (2026-05-12): "Nel Sud-Est asiatico, l'espansione avviene attraverso il distributore Gill Capital Group" and "In Cina, dove il brand opera in distribuzione diretta con negozi a Shanghai, Chengdu e Guangzhou, la roadmap prevede nuove aperture a Shenzhen e Hong Kong, mentre in Corea è atteso il secondo punto vendita a Seoul." (https://www.pambianconews.com/2026/05/12/subdued-chiude-il-2025-a-1965-milioni-20-sconciaforni-gli-stati-uniti-saranno-il-nostro-secondo-mercato-estero-483828/)
- FashionUnited (2025-11-19): "…aprendo una nuova boutique a Hong Kong, quarto punto vendita in Cina." (https://fashionunited.it/news/retail/subdued-fa-rotta-su-dubai-e-su-hong-kong/2025111928721)
- `CONFLICT`: Hong Kong is described as opened (Teleborsa, FashionUnited) and as planned (Pambianco).
- Territory handling: the company counts Hong Kong inside "Cina". The seed must keep the territory definition explicit.
- Operator boundary: Thailand runs through a distributor (Gill Capital Group). Partnership stores (20 of the 125 per SUB-01) are operated by partners, so Planet's counterparty differs there.

**SUB-03 · Definition conflicts in the 2024 baseline**
- FashionNetwork IT on 2024: "portando a 95 il numero complessivo dei propri negozi diretti (tra Italia, Spagna, Regno Unito, Francia, Irlanda, Germania, Austria, Svizzera, Paesi nordici, Benelux e Cina)… in Italia (dove i monomarca Subdued sono 43)…" (https://it.fashionnetwork.com/news/Subdued-e-approdato-in-norvegia-svezia-e-irlanda-e-registra-un-fatturato-record,1727095.html)
- The 2024 "95" is described as **direct** stores, yet SUB-01 compares it with a 2025 **total** of 125 (direct plus partnership). The growth figure may not be like-for-like.
- The 2024 list groups markets regionally ("Paesi nordici", "Benelux"). A complete dated country list cannot be derived without inference, so the seed's "13 countries named" (`ext_brand_totals.csv:10`) cannot be verified from this text.
- A summary of Osit's first sustainability report (2024) says "con oltre 130 punti vendita dislocati in più Paesi nel mondo" (https://www.osservatoriobilancisostenibilita.it/bilancio-di-sostenibilita-osit-impresa-subdued-2024/). That conflicts with both 95 and 125.
- The primary report is brand-hosted at https://subdued.com/media/Bilancio_sostenibilita_Osit_Impresa_Subdued_20250709_EN.pdf. It was not readable in this session.
- Status: `CONFLICT`.

**SUB-04 · Consequences for the plan's regression gates**
- The current seed rows (ITALY 43 and CHINA 2, 2024-12-31, FashionNetwork, tier B; `ext_country_units.csv:106-107`) are stale and secondary.
- With no complete, dated primary country list, Subdued's global coverage stays **NOT AVAILABLE**. It is neither 115.4% nor 12/13.
- The Italy revenue reconciliation, the 15-vs-13 country mismatch and the store-vs-UID mismatch are internal Finance/data questions. External evidence cannot resolve them.

### 5.5 SSP (refresh check)

**SSP-01 · FY2025 aggregate (issuer regulatory announcement)**
- RNS copy: "SSP Group plc (LSE:SSPG) is a global leading operator of food and beverage outlets in travel locations employing around 49,000 colleagues in around 3,000 units across 38 countries." (https://www.investegate.co.uk/announcement/rns/ssp-group--sspg/2025-full-year-results-announcement/9274666)
- Issuer PDF: "…food and beverage outlets in travel locations across 38 countries, issues its financial results for the year ended 30 September 2025." (https://webcasts.foodtravelexperts.com/results/2025preliminaryresults/files/fy25-ssp-group-preliminary-results.pdf)
- Published 2025-12-04, per SSP's own "Posting of 2025 Annual Report" notice. The Annual Report 2025 (https://www.foodtravelexperts.com/media/q11pqu5h/ssp-group-plc_annual-report-and-accounts_2025.pdf) also shows "38 countries".
- Status: `PRIMARY_CANDIDATE`. It supersedes the seed's "over 3000 units across 37 countries" (2024-12-31; `ext_brand_totals.csv:8`). Units are approximate.
- Caveat: units are concessions/outlets, not physical sites. SSP operates franchised brands (see SBX-09), so overlap rules apply.

### 5.6 Accor (refresh check)

**ACC-01 · FY2025 aggregate (issuer press release)**
- Quote: "At the end of December 2025, the Group had a hotel portfolio of 881,427 rooms (5,836 hotels) and a pipeline of more than 257,000 rooms (1,527 hotels)."
- Quote (boilerplate): "…across more than 110 countries with over 5,800 hotels and resorts…"
- Source: https://press.accor.com/full-year-2025-results-solid-results-above-2025-guidance/?lang=eng (February 2026).
- Status: `PRIMARY_CANDIDATE`. It supersedes the seed's 5,682 hotels / 110 countries (FY2024; `ext_brand_totals.csv:4`). The draft seed already marks the countries `LOWER_BOUND`; keep that qualifier.
- The country, brand and managed/franchised breakdown is likely in "Hotel portfolio as of December 31, 2025" (PDF listed 19.02.2026 at https://group.accor.com/en/finance/periodic-information). It was not opened, so that breakdown is `UNRESOLVED`.

### 5.7 Marriott (refresh check)

**MAR-01 · FY2025 aggregate (issuer press release)**
- Quote: "…with over 9,800 properties in 145 countries and territories, as of December 31, 2025."
- Source: https://news.marriott.com/news/2026/02/10/marriott-international-reports-fourth-quarter-and-full-year-2025-results (2026-02-10).
- The IR PDF adds: "At the end of the year, Marriott's global system totaled over 9,800 properties, with nearly 1,780,000 rooms." (https://marriott.gcs-web.com/static-files/21e7e566-2b39-4072-adf6-9209fe4c07d9)
- Status: `PRIMARY_CANDIDATE`. The property count is a lower bound; the geography unit is "countries and territories". The seed has 9,361 / 144 (2024 10-K; `ext_brand_totals.csv:3`). The exact 2025 count and property list are in the 2025 Form 10-K, which was not opened (SEC block).
- Minor issuer inconsistency: the IR copy says "net rooms grew over 4.3 percent from year-end 2024"; the news.marriott.com copy says "over 3 percent". It does not affect property counts, but note it for review.

### 5.8 Luxottica / EssilorLuxottica (refresh check)

**LUX-01 · Primary document located; counts not captured**
- Quote: "…2025 Universal Registration Document … was filed with the Autorité des Marchés Financiers (AMF, the French market regulator) on March 6, 2026 under the reference D.26-0067." (https://www.essilorluxottica.com/en/newsroom/press-releases/2025-universal-registration-document-filed/)
- URD copy: https://www.essilorluxottica.com/api/getCapContent/?id=284320&download=false. The snippet describes the direct-to-consumer store network but shows no counts.
- Status: `UNRESOLVED`. The seed brand total cites Wikipedia (`ext_brand_totals.csv:7`). The NORTH AMERICA row cites Statista at **region** grain (`ext_country_units.csv:108`); it is a compilation and cannot become country values.
- Scope: the account owner must confirm whether the customer is the Sunglass Hut banner (as the seed notes indicate) or EssilorLuxottica retail as a whole. The two boundaries need different counts.

### 5.9 Dolce & Gabbana (refresh check)

**DG-01 · No primary footprint disclosure found**
- D&G is privately held. Trade press reports revenue for the fiscal year ended 2025-03-31 but no boutique count.
- The brand corporate page (https://world.dolcegabbana.com/corporate) appeared in search results, but no footprint figure was visible.
- The seed's 222 boutiques / 41 countries cites an undated Business of Fashion article tagged tier "C" (`ext_brand_totals.csv:9`). That is a lead only.
- Status: `UNRESOLVED`. Options: the official boutique directory read as a count-only publication, or the Registro Imprese filings.

---

## 6. Current-seed provenance observations (for the plan's Step 2 evidence owner)

None of these files were modified.

**Context: the working tree changed mid-task.** It now contains another workstream's **uncommitted** Step 2 changes:
- new seed columns (`value_qualifier` / `units_qualifier`, `source_id`, `source_kind`, `as_of_basis`, `review_state`);
- `source_publisher_policy.csv` and `merchant_scope.csv`;
- an `opt_a_secondary_leads` registry row;
- `macros/footprint_evidence.sql`.

That work already re-tags the compilation and press rows as `opt_a_secondary_leads` / `THIRD_PARTY_*`. The line numbers below are unchanged by the re-tagging. The observations are relative to that draft state:

1. **Secondary sources still back most country and operator rows.** They are now labelled quarantined, but no primary replacement exists yet:
   - `ext_country_units.csv`: rows 2-12 (World Population Review), 13-14 (World Coffee Portal), 15-55 (Wikipedia), 106-107 (FashionNetwork), 108 (Statista; region grain).
   - `ext_brand_totals.csv`: rows 7 (Wikipedia), 9 (Business of Fashion, undated) and 10 (FashionNetwork).
   - `ext_operator_map.csv`: rows 15-21 (Wikipedia AmRest), 24-64 (Wikipedia BK list) and 66-67 (Wikipedia EssilorLuxottica).
   - Section 5 names the primary replacement or the request for each.
2. **Two seed rows combine assertions under one URL.**
   - `ext_brand_totals.csv:2` (Starbucks) cites the Q4 FY2024 release for stores and the FY2024 10-K for markets, under the release URL only.
   - `ext_brand_totals.csv:7` (Luxottica) cites Wikipedia for stores and "group footprint page" for countries, with no URL for the latter.
   - The plan's rule is one applicable assertion per row with an intact citation.
3. **Internal figures in a tracked seed.** The `evidence` column of `ext_operator_map.csv` contains Planet-internal active-location counts (rows 2, 15, 29, 65 and 67) in a Git-tracked file. `.gitignore:39` describes the repo as public. Values are not repeated here. Raise with the release/evidence owner.
4. **Parked methods in a seed.** `poc_merchant_store_finders.csv:2-10` records store-locator API endpoints, HTML-scrape methods and `CORTEX_INTEL` (model recall). These conflict with the disabled `opt_d_scraping` registry row and with the anti-recall rule. They were not used here.
5. **Tier vocabulary.** The seeds' `source_tier` letters (A/B/C; the D&G row is "C") still have no defined meaning next to the registry's `option_tier`, where C is Marketplace POI (disabled).
6. **Publisher-policy gaps.** These domains are used by primary or operator candidates in this report but are absent from the draft `source_publisher_policy.csv`, so they would classify `REQUIRES_REVIEW`:
   - `burgerking.dk`, `rbi.com`, `alshaya.com`, `amrest.eu`, `marriott.com` (news.marriott.com) / `gcs-web.com` (Marriott IR), `essilorluxottica.com`, `weareplanet.com`;
   - generic hosts: `mynewsdesk.com`, `teamtailor.com`, `prnewswire.com`, `cloudfront.net`;
   - Starbucks market sites `starbucks.ae`, `starbucks.sa`, `starbucks.com.kw`. These do not suffix-match `starbucks.com`. The draft policy treats the similar `starbucks.com.tr` as a licensee-operated OPERATOR site.
   - `q4cdn.com` is already `REQUIRES_REVIEW`.
   - Each publisher needs an explicit approval decision. Operator publishers should be `OPERATOR_SCOPE_ONLY`, which fits the King Food estate.
7. **Vocabulary the evidence needs but the draft lacks.** These are proposals, used only in the private candidates and flagged `PROPOSED_VOCABULARY`:
   - qualifier `APPROXIMATE` (SSP "around 3,000 units"; must not collapse into `AS_PUBLISHED` or `LOWER_BOUND`);
   - as-of basis `PUBLICATION_DATE` (for "currently operates…" boilerplate);
   - country definition `COUNTRIES_AND_TERRITORIES` (Marriott);
   - granularity `territory` (Faroe Islands).
8. **Scope contract agrees.** The draft `merchant_scope.csv:4` records BK as `MIXED` / `AMBIGUOUS` ("Operator (King Food) vs worldwide brand scope"), consistent with BK-R1. `merchant_scope.csv:10` (Subdued: "Directly operated stores vs franchise or wholesale points; dated primary country list") is consistent with SUB-03.

## 7. Owned evidence requests (missing evidence is a request, not a value)

| ID | Merchant | Request | Proposed owner | Blocks |
|---|---|---|---|---|
| BK-R1 | Burger King / King Foods | Decide the customer boundary: King Food (NO/SE/DK/Faroe Islands) or worldwide BK. | Account owner | Any BK footprint outside King Food territory; use of BK brand totals |
| BK-R2 | Burger King / King Foods | Register checks for entity, ownership and own-operated estate: Brønnøysund (King Food AS, Burger King Scandinavia AS), Bolagsverket (King Food Sverige AB), CVR (King Food Danmark A/S, 2025 årsrapport). | Evidence researcher | Operator rows; own-operated vs sub-franchised split |
| BK-R3 | Burger King / King Foods | Current, dated King Food restaurant counts per country (Norway conflict; SE and DK lower bounds undated). | Evidence researcher / account owner | Country counts |
| BK-R4 | Burger King / King Foods | BK-only 2025 restaurant and country counts from the RBI 2025 10-K or trending schedules. | Evidence researcher | BK brand total (only if worldwide scope is chosen) |
| SBX-R1 | Starbucks | Open the FY2025 10-K store summary table (per-market counts) and the Q3 FY26 release (41,304 lead). | Evidence researcher | Remaining Starbucks country rows |
| SBX-R2 | Starbucks | Alshaya Greece/Cyprus release date and closing; named Central Asia markets (KZ, AZ). | Evidence researcher | GREECE, CYPRUS, KAZAKHSTAN, AZERBAIJAN operator rows |
| SBX-R3 | Starbucks | AmRest's current Starbucks countries and stores from its latest annual report. | Evidence researcher | AmRest operator rows, including SLOVAKIA |
| SBX-R4 | Starbucks / SSP | Which Starbucks units SSP operates (SSP AR 2025). | Evidence researcher; account owners | Overlap-free opportunity |
| FS-R1 | Four Seasons | Reconcile the seed's 141 / 50 directory rows with the issuer's 140 / 47; classify territories and cruising resorts; exclude residences. | Evidence researcher | Any Four Seasons coverage metric |
| FS-R2 | Four Seasons | Physical-property bridge pilot and comparable revenue (plan Step 5). | Data owner; Finance | Qualified value |
| SUB-R1 | Subdued | Osit primary FY2025 press release or bilancio (Registro Imprese); open the brand-hosted sustainability report; build a dated country list with direct vs partnership definitions. | Evidence researcher | Subdued coverage (stays NOT AVAILABLE) |
| SUB-R2 | Subdued | Italy revenue reconciliation; 15-vs-13 and store-vs-UID mismatch. | Finance/data owners | Subdued observed revenue label |
| SSP-R1 | SSP | Unit definition and brand-partner list (AR 2025). | Evidence researcher; account owner | SSP physical-unit comparability |
| ACC-R1 | Accor | Open "Hotel portfolio as of December 31, 2025"; decide banner and managed/franchised scope. | Evidence researcher; account owner | Accor country rows |
| MAR-R1 | Marriott | 2025 10-K property tables (exact count, country/territory list, sub-brands). | Evidence researcher | Marriott country rows |
| LUX-R1 | Luxottica | Decide the boundary (Sunglass Hut vs group); open the URD 2025 store-network section. | Account owner; evidence researcher | Luxottica totals and country rows |
| DG-R1 | Dolce & Gabbana | Dated primary boutique count (official directory, count-only, or Registro Imprese); match/site reconciliation. | Evidence researcher; account owner | D&G totals |

## 8. Candidate files in this folder

| File | Rows | Content |
|---|---|---|
| `candidates_country_units.csv` | 5 | Starbucks U.S. and China (SBX-02); King Food DK lower bound, Faroe Islands, SE lower bound (BK-02, BK-03) |
| `candidates_brand_totals.csv` | 5 | Starbucks stores (SBX-01), Accor (ACC-01), Marriott (MAR-01), SSP (SSP-01), Four Seasons (FS-01, flagged `CONFLICT_WITH_SEED`) |
| `candidates_operator_map.csv` | 25 | King Food DK/SE/NO (BK-02, BK-03, BK-04) and BK China (BK-08); Alshaya: 11 MENA rows plus 2 new keys GREECE and CYPRUS (SBX-06, SBX-07); AmRest: 7 existing keys plus new SLOVAKIA (SBX-08) |

- **Only primary or operator-primary assertions** from section 5 are included, each with its stated qualifier. Leads and pure conflicts are kept out on purpose. Subdued, Luxottica and D&G have no candidate rows because no admissible assertion was captured. Norway counts are excluded (BK-04 conflict).
- **Column layout.** The leading columns follow the draft (uncommitted) seed layout and vocabulary: `source_id`, `source_kind`, qualifiers, `as_of_basis`, `review_state=UNREVIEWED`. Review columns are appended: `assertion_id`, `publisher_note`, `expected_policy_result`, publication and retrieval dates, `retrieval_method`, `evidence_quote`, `review_flags`, `scope_note`.
- **`expected_policy_result` is a manual reading** of `source_publisher_policy.csv` domain matching. It was not executed through dbt; no dbt build or Snowflake write was part of this step.
- **Accidental-merge guard.** The appended columns are not in the seeds, so `merge_seed.py` refuses these files (verified in section 9). Promotion needs human review of every quote and URL, publisher approvals (section 6, item 6), and removal of the review columns by the evidence owner.
- **Undated sources.** Where a source is undated, `as_of_period` holds the retrieval month and `as_of_basis=RETRIEVAL_DATE`. That value is not a source date.

## 9. Verification run (2026-10-12)

All commands were run from the repo root with Python 3.11.6.

| Command | Result |
|---|---|
| `python agent/option_a_discovery/validate_candidates.py --schema country_units docs/option_a_evidence_2026-10-12/candidates_country_units.csv` | `Validated 5 candidate row(s)` … `PASS.` |
| `python agent/option_a_discovery/validate_candidates.py --schema brand_totals docs/option_a_evidence_2026-10-12/candidates_brand_totals.csv` | `Validated 5 candidate row(s)` … `PASS.` |
| `python agent/option_a_discovery/validate_candidates.py --schema operator_map docs/option_a_evidence_2026-10-12/candidates_operator_map.csv` | `Validated 25 candidate row(s)` … `PASS.` |
| `python agent/option_a_discovery/merge_seed.py --schema <each> --candidates <candidate> --seed transform/seeds/<seed>.csv --out docs/…/_merge_guard_check_*.csv` (all three schemas) | `FAIL: candidate has columns not in the seed: […]`, exit 1. Refused before writing; no output file was created and no seed was touched. |
| `git status --short --ignored docs` | `!! docs/` (ignored) |
| `git status --short` | No `docs/` entry. All modified or untracked entries belong to other workstreams; none were created by this step. |

The validator checks format only: required columns, merchant scope, URL shape, as-of format, tier letter and integer units. Passing it does **not** establish admissibility, freshness, scope or the accuracy of any quote. Those still need the human review above.

## 10. Main-session retrieval follow-up (2026-10-12)

This follow-up made exactly three direct fetches. No candidate was promoted and
human review remains pending. It supersedes the snippet-only limitation only for
the two successful page bodies below.

- **Accor: retrieved body, HTTP 200.** The release page is dated February 19, 2026
  and says: "At the end of December 2025, the Group had a hotel portfolio of
  881,427 rooms (5,836 hotels) and a pipeline of more than 257,000 rooms
  (1,527 hotels)." The boilerplate says "across more than 110 countries".
  These support the dated hotel count and lower-bound country assertion, not a
  complete country list, Planet-addressable estate, or revenue estimate.
  Source: https://press.accor.com/full-year-2025-results-solid-results-above-2025-guidance/?lang=eng
- **Four Seasons: retrieved directory body, HTTP 200.** The heading says
  "All Hotels & Resorts 144 hotels and resorts". The same list explicitly includes
  "Dominican Republic at Tropicalia - Opening Mid 2027", "Gstaad - Opening Mid 2027"
  and "Madinah - Opening Mid 2027", as well as "Palau Explorer (Cruising Resort)".
  Therefore the heading must not be used as the number of open physical hotels.
  No country count, historical as-of date, or complete open-property reconciliation
  was established. Do not infer an approved open count merely by subtracting the
  visible future-opening entries. The 140/47 press-snippet claim remains separately
  unverified and uses potentially different scope.
  Source: https://www.fourseasons.com/find_a_hotel_or_resort/
- **Starbucks FY2025 release: HTTP 403.** The body could not be retrieved. The
  earlier snippets remain unverified; no alternate access path or bypass was tried.
  Source: https://investor.starbucks.com/news/financial-releases/news-details/2025/Starbucks-Reports-Q4-and-Full-Fiscal-Year-2025-Results/default.aspx
