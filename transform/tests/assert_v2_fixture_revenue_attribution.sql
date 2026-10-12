-- FIXTURE TEST (hard fail): identifier collisions never duplicate economics.
-- Synthetic revenue + resolution rows run through the SAME macro as
-- int_revenue_uid_product_month (footprint_attribute_revenue):
--   * the same UID under different systems never transfers merchant identity;
--   * a UID shared by two PoC merchants is MULTI_MERCHANT_UNRESOLVED with
--     merchant NULL - never credited in full to both, never split equally;
--   * a UID outside the PoC resolution is out of scope (dropped, not zero-filled);
--   * total attributed + residual revenue equals the in-scope source revenue.
with revenue as (
    select * from (values
        ('3C',  'UID-1', 'Processing', '2025-01-01'::date, 100.0::float),
        ('DWH', 'UID-1', 'Acquiring',  '2025-01-01'::date,  40.0),
        ('DWH', 'UID-2', 'DCC',        '2025-01-01'::date,  60.0),
        ('TRS', 'UID-3', 'Tax Free',   '2025-01-01'::date,  25.0),
        ('DWH', 'UID-4', 'DCC',        '2025-01-01'::date,   7.0),
        ('3C',  'UID-9', 'Processing', '2025-01-01'::date, 999.0)
    ) as t(source_system, uid, product, datemonth, revenue_amount_eur)
),

resolution as (
    select * from (values
        ('UID-1', 'Starbucks', '3C'),
        ('UID-1', 'Starbucks', 'WFM'),
        ('UID-1', 'SSP',       'DWH'),
        ('UID-2', 'Starbucks', 'DWH'),
        ('UID-2', 'SSP',       'DWH'),
        ('UID-3', 'Subdued',   'TRS'),
        ('UID-4', 'Starbucks', 'Qlik/MAS')
    ) as t(uid, merchant, data_source)
),

attributed as (
    {{ footprint_attribute_revenue('revenue', 'resolution') }}
),

expected as (
    select * from (values
        ('3C',  'UID-1', 'Processing', 'UNIQUE_MERCHANT',           'Starbucks', 1),
        ('DWH', 'UID-1', 'Acquiring',  'UNIQUE_MERCHANT',           'SSP',       1),
        ('DWH', 'UID-2', 'DCC',        'MULTI_MERCHANT_UNRESOLVED', null,        2),
        ('TRS', 'UID-3', 'Tax Free',   'UNIQUE_MERCHANT',           'Subdued',   1),
        ('DWH', 'UID-4', 'DCC',        'UNMATCHED_SOURCE_KEY',      null,        0)
    ) as t(source_system, uid, product, attribution_status, merchant, candidate_merchant_count)
)

select 'attribution_mismatch' as failure, e.uid, e.product, a.attribution_status, a.merchant
from expected e
left join attributed a
    on a.source_system = e.source_system
   and a.uid = e.uid
   and a.product = e.product
where a.uid is null
   or a.attribution_status <> e.attribution_status
   or not equal_null(a.merchant, e.merchant)
   or a.candidate_merchant_count <> e.candidate_merchant_count

union all

select 'row_fan_out_or_out_of_scope_row', null, null, to_varchar(count(*)), null
from attributed
having count(*) <> 5 or count_if(uid = 'UID-9') > 0

union all

select 'economics_not_preserved', null, null, to_varchar(sum(revenue_amount_eur)), null
from attributed
having sum(revenue_amount_eur) <> 232
    or sum(iff(attribution_status = 'UNIQUE_MERCHANT', revenue_amount_eur, 0)) <> 165
    or sum(iff(attribution_status = 'MULTI_MERCHANT_UNRESOLVED', revenue_amount_eur, 0)) <> 60
    or sum(iff(attribution_status = 'UNMATCHED_SOURCE_KEY', revenue_amount_eur, 0)) <> 7
