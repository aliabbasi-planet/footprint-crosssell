-- Cross-mart reconciliation: the illustrative gap value must agree brand-for-brand
-- between the share-of-wallet mart and the next-best-action mart. Both round the
-- same per-brand sum of cell-level gap values, so any divergence means the two
-- marts drifted out of sync (a real regression, not a rounding artifact).

SELECT
    s.brand,
    s.gap_value_illustrative_eur AS sow_gap_eur,
    n.gap_value_illustrative_eur AS nba_gap_eur
FROM {{ ref('mart_brand_sow') }} s
JOIN {{ ref('mart_next_best_action') }} n ON n.brand = s.brand
WHERE COALESCE(s.gap_value_illustrative_eur, 0) <> COALESCE(n.gap_value_illustrative_eur, 0)
