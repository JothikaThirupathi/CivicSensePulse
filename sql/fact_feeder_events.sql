-- Table: fact_feeder_events | Groups NO SUPPLY dockets on the same 11 kV feeder within 30 minutes into outage events (BRD R15-R17).
-- Grain: One row per feeder outage event (feeder_event_id).

CREATE OR REPLACE TABLE fact_feeder_events AS
WITH no_supply_feeders AS (
    SELECT
        s.docket_no,
        s.feeder_code,
        s.subdivision_canonical AS subdivision_key,
        sub.area_type,
        sub.sop_area_class,
        s.logged_at,
        s.closed_at,
        s.status,
        LAG(s.logged_at) OVER (
            PARTITION BY s.feeder_code
            ORDER BY s.logged_at, s.docket_no
        ) AS prev_logged_at
    FROM stg_dockets s
    JOIN dim_subdivision sub
        ON s.subdivision_canonical = sub.subdivision_key
    WHERE s.nature_canonical = 'NO SUPPLY'
      AND s.feeder_code IS NOT NULL
      AND NOT s.is_planned_shutdown
),
flagged AS (
    SELECT
        *,
        CASE
            WHEN prev_logged_at IS NULL
              OR EPOCH(logged_at - prev_logged_at) > 1800
            THEN 1
            ELSE 0
        END AS is_new_event
    FROM no_supply_feeders
),
grouped AS (
    SELECT
        *,
        SUM(is_new_event) OVER (
            PARTITION BY feeder_code
            ORDER BY logged_at, docket_no
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS event_seq
    FROM flagged
),
event_agg AS (
    SELECT
        feeder_code || '_' || LPAD(CAST(event_seq AS VARCHAR), 4, '0') AS feeder_event_id,
        feeder_code,
        -- Primary subdivision (mode/first) and area class for the event
        MIN(subdivision_key) AS subdivision_key,
        MIN(area_type) AS area_type,
        MIN(sop_area_class) AS sop_area_class,
        MIN(logged_at) AS event_start_at,
        CAST(MIN(logged_at) AS DATE) AS event_date,
        STRFTIME(MIN(logged_at), '%Y-%m') AS event_month,
        COUNT(*) AS docket_count,
        SUM(CASE WHEN status = 'CLOSED' THEN 1 ELSE 0 END) AS closed_docket_count,
        -- Majority closure time (BRD R17 / Open Point 3): median closure timestamp once >= 50% of dockets are closed
        CASE
            WHEN SUM(CASE WHEN status = 'CLOSED' THEN 1 ELSE 0 END) * 2 >= COUNT(*)
             AND SUM(CASE WHEN status = 'CLOSED' THEN 1 ELSE 0 END) > 0
            THEN QUANTILE_CONT(closed_at, 0.50) FILTER (WHERE closed_at IS NOT NULL)
            ELSE NULL
        END AS event_end_at
    FROM grouped
    GROUP BY feeder_code, event_seq
)
SELECT
    e.feeder_event_id,
    e.feeder_code,
    e.subdivision_key,
    e.area_type,
    e.sop_area_class,
    e.event_start_at,
    e.event_end_at,
    e.event_date,
    e.event_month,
    e.docket_count,
    e.closed_docket_count,
    CASE
        WHEN e.event_end_at IS NOT NULL
        THEN ROUND(EPOCH(e.event_end_at - e.event_start_at) / 3600.0, 4)
        ELSE NULL
    END AS event_resolution_hours,
    CASE
        WHEN e.sop_area_class = 'URBAN' THEN cat.urban_target_hours
        ELSE cat.rural_target_hours
    END AS target_hours,
    CASE
        WHEN e.event_end_at IS NULL THEN NULL
        WHEN (EPOCH(e.event_end_at - e.event_start_at) / 3600.0) <= (
            CASE WHEN e.sop_area_class = 'URBAN' THEN cat.urban_target_hours ELSE cat.rural_target_hours END
        ) THEN TRUE
        ELSE FALSE
    END AS is_within_sop
FROM event_agg e
JOIN dim_category cat
    ON cat.category_key = 'NO SUPPLY';
