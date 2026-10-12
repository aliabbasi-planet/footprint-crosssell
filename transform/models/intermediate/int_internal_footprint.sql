-- Internal footprint at merchant x canonical-country grain: how many locations,
-- cities and accounts Planet actually serves for each PoC merchant. Built on the
-- corrected int_brand_resolution (not the legacy BRAND-only match).
--
-- GRAIN: every "store" count here is a PAYMENT POINT = a distinct source-native
-- CCL UID (3C / MAS / TRS / ... terminals and merchant ids). It is NOT a physical
-- shop or hotel: one site can carry several UIDs, and no approved UID-to-site
-- bridge exists yet, so these counts must never be compared with brand-published
-- store / property counts as if they were the same unit.
--
-- internal_stores counts ACTIVE payment points only. Decommissioned / test
-- terminals are reported separately (former_stores) so a country Planet used to
-- serve shows up as a win-back rather than as served or as never-served.
-- internal_stores_mas matches the MAS acquiring feed as it is actually labelled
-- in DIM_CCL_CUSTOMER ('Qlik/MAS'); the earlier 'MAS'-only filter returned 0.
select
    merchant,
    vertical,
    country,
    count(distinct iff(not is_decommissioned, uid, null))                              as internal_stores,
    count(distinct iff(is_decommissioned, uid, null))                                  as former_stores,
    count(distinct iff(not is_decommissioned, city, null))                             as internal_cities,
    count(distinct iff(not is_decommissioned, sf_account_id, null))                    as internal_accounts,
    count(distinct iff(not is_decommissioned and data_source = '3C', uid, null))       as internal_stores_3c,
    count(distinct iff(not is_decommissioned and data_source in ('MAS', 'Qlik/MAS'), uid, null)) as internal_stores_mas,
    count(distinct iff(not is_decommissioned and data_source = 'TRS', uid, null))      as internal_stores_trs,
    count(distinct iff(not is_decommissioned and sf_opportunity_id is not null, uid, null)) as stores_in_open_opportunity,
    count(distinct iff(not is_decommissioned and is_shared_location, uid, null))       as shared_location_stores,
    -- Explicitly-labelled payment-point measures (same count as internal_stores).
    count(distinct iff(not is_decommissioned, uid, null))                              as active_payment_points,
    count(distinct iff(not is_decommissioned, data_source || '|' || uid, null))        as active_source_identifiers,
    'SOURCE_UID'                                                                       as payment_point_grain
from {{ ref('int_brand_resolution') }}
where country is not null
group by 1, 2, 3
