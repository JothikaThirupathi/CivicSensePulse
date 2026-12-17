-- Table: dim_category | Holds VUVL in-scope complaint categories and regulatory SoP resolution limits (hours).
-- Grain: One row per canonical complaint category (category_key).

CREATE OR REPLACE TABLE dim_category AS
SELECT
    nature_canonical AS category_key,
    urban_hrs AS urban_target_hours,
    rural_hrs AS rural_target_hours,
    (nature_canonical = 'NO SUPPLY') AS is_feeder_groupable,
    TRUE AS in_scope
FROM raw_targets
ORDER BY urban_hrs, nature_canonical;
