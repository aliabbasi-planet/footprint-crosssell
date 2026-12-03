-- Grain guard: the cell-level marts must have exactly one row per brand x country.
-- The grid spine guarantees this, but an accidental fan-out in a join upstream
-- would duplicate cells and silently double-count gap value, so we assert it.

SELECT brand, country, COUNT(*) AS n_rows
FROM {{ ref('mart_gap_cell') }}
GROUP BY brand, country
HAVING COUNT(*) > 1

UNION ALL

SELECT brand, country, COUNT(*) AS n_rows
FROM {{ ref('mart_operator_intel') }}
GROUP BY brand, country
HAVING COUNT(*) > 1
