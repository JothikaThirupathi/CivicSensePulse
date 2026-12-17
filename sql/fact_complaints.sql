-- Table: fact_complaints | Authoritative docket-level fact table with SoP targets, restoration hours, and feeder event linkage.
-- Grain: One row per unique valid in-scope complaint docket (docket_no).

CREATE OR REPLACE TABLE fact_complaints AS
WITH no_supply_event_map AS (
    SELECT
        docket_no,
        feeder_code || '_' || LPAD(CAST(
            SUM(is_new_event) OVER (
                PARTITION BY feeder_code
                ORDER BY logged_at, docket_no
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS VARCHAR
        ), 4, '0') AS feeder_event_id
    FROM (
        SELECT
            docket_no,
            feeder_code,
            logged_at,
            CASE
                WHEN LAG(logged_at) OVER (PARTITION BY feeder_code ORDER BY logged_at, docket_no) IS NULL
                  OR EPOCH(logged_at - LAG(logged_at) OVER (PARTITION BY feeder_code ORDER BY logged_at, docket_no)) > 1800
                THEN 1
                ELSE 0
            END AS is_new_event
        FROM stg_dockets
        WHERE nature_canonical = 'NO SUPPLY'
          AND feeder_code IS NOT NULL
          AND NOT is_planned_shutdown
    ) sub
)
SELECT
    s.docket_no,
    s.logged_at,
    s.closed_at,
    s.logged_date,
    CAST(s.closed_at AS DATE) AS closed_date,
    s.logged_month,
    s.nature_canonical AS category_key,
    s.subdivision_canonical AS subdivision_key,
    sub.area_type,
    sub.sop_area_class,
    s.status,
    s.mode,
    s.feeder_code,
    s.cons_cat,
    ev.feeder_event_id,
    s.is_planned_shutdown,
    CASE
        WHEN sub.sop_area_class = 'URBAN' THEN cat.urban_target_hours
        ELSE cat.rural_target_hours
    END AS target_hours,
    CASE
        WHEN s.closed_at IS NOT NULL
        THEN ROUND(EPOCH(s.closed_at - s.logged_at) / 3600.0, 4)
        ELSE NULL
    END AS resolution_hours,
    (s.status = 'CLOSED') AS is_closed,
    CASE
        WHEN s.status <> 'CLOSED' OR s.closed_at IS NULL THEN NULL
        WHEN (EPOCH(s.closed_at - s.logged_at) / 3600.0) <= (
            CASE WHEN sub.sop_area_class = 'URBAN' THEN cat.urban_target_hours ELSE cat.rural_target_hours END
        ) THEN TRUE
        ELSE FALSE
    END AS is_within_sop,
    CASE
        WHEN s.status <> 'CLOSED' OR s.closed_at IS NULL THEN 'PENDING'
        WHEN (EPOCH(s.closed_at - s.logged_at) / 3600.0) <= (
            CASE WHEN sub.sop_area_class = 'URBAN' THEN cat.urban_target_hours ELSE cat.rural_target_hours END
        ) THEN 'WITHIN_STD'
        ELSE 'LATE'
    END AS sop_outcome
FROM stg_dockets s
JOIN dim_category cat
    ON s.nature_canonical = cat.category_key
JOIN dim_subdivision sub
    ON s.subdivision_canonical = sub.subdivision_key
LEFT JOIN no_supply_event_map ev
    ON s.docket_no = ev.docket_no;
