-- Table: daily_complaints | Daily opened, closed, end-of-day open backlog, and SoP outcome aggregates (BRD R9).
-- Grain: One row per calendar_date x category_key x subdivision_key (excluding planned shutdowns).

CREATE OR REPLACE TABLE daily_complaints AS
WITH active_facts AS (
    SELECT *
    FROM fact_complaints
    WHERE NOT is_planned_shutdown
),
logged_calendar AS (
    SELECT DISTINCT calendar_date
    FROM dim_calendar
    WHERE calendar_date BETWEEN (SELECT MIN(logged_date) FROM active_facts)
                            AND (SELECT MAX(logged_date) FROM active_facts)
),
spine AS (
    SELECT
        cal.calendar_date,
        cat.category_key,
        sub.subdivision_key,
        sub.area_type,
        sub.sop_area_class
    FROM logged_calendar cal
    CROSS JOIN dim_category cat
    CROSS JOIN dim_subdivision sub
),
opened_agg AS (
    SELECT
        logged_date AS calendar_date,
        category_key,
        subdivision_key,
        COUNT(*) AS opened_count,
        SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) AS closed_within_sop_count,
        SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END) AS closed_late_count,
        SUM(CASE WHEN sop_outcome = 'PENDING' THEN 1 ELSE 0 END) AS pending_count
    FROM active_facts
    GROUP BY logged_date, category_key, subdivision_key
),
closed_agg AS (
    SELECT
        closed_date AS calendar_date,
        category_key,
        subdivision_key,
        COUNT(*) AS closed_count
    FROM active_facts
    WHERE is_closed AND closed_date IS NOT NULL
    GROUP BY closed_date, category_key, subdivision_key
),
open_eod_agg AS (
    SELECT
        cal.calendar_date,
        f.category_key,
        f.subdivision_key,
        COUNT(*) AS open_eod_count,
        SUM(
            CASE
                WHEN EPOCH((cal.calendar_date + INTERVAL '23 hours 59 minutes 59 seconds') - f.logged_at) / 3600.0 > f.target_hours
                THEN 1 ELSE 0
            END
        ) AS open_eod_beyond_sop,
        ROUND(
            AVG(EPOCH((cal.calendar_date + INTERVAL '23 hours 59 minutes 59 seconds') - f.logged_at) / 3600.0),
            2
        ) AS avg_open_age_hours
    FROM logged_calendar cal
    JOIN active_facts f
      ON f.logged_date <= cal.calendar_date
     AND (f.closed_date IS NULL OR f.closed_date > cal.calendar_date)
    GROUP BY cal.calendar_date, f.category_key, f.subdivision_key
)
SELECT
    sp.calendar_date,
    sp.category_key,
    sp.subdivision_key,
    sp.area_type,
    sp.sop_area_class,
    COALESCE(o.opened_count, 0) AS opened_count,
    COALESCE(c.closed_count, 0) AS closed_count,
    COALESCE(e.open_eod_count, 0) AS open_eod_count,
    COALESCE(e.open_eod_beyond_sop, 0) AS open_eod_beyond_sop,
    e.avg_open_age_hours,
    COALESCE(o.closed_within_sop_count, 0) AS closed_within_sop_count,
    COALESCE(o.closed_late_count, 0) AS closed_late_count,
    COALESCE(o.pending_count, 0) AS pending_count
FROM spine sp
LEFT JOIN opened_agg o
    ON sp.calendar_date = o.calendar_date
   AND sp.category_key = o.category_key
   AND sp.subdivision_key = o.subdivision_key
LEFT JOIN closed_agg c
    ON sp.calendar_date = c.calendar_date
   AND sp.category_key = c.category_key
   AND sp.subdivision_key = c.subdivision_key
LEFT JOIN open_eod_agg e
    ON sp.calendar_date = e.calendar_date
   AND sp.category_key = e.category_key
   AND sp.subdivision_key = e.subdivision_key
ORDER BY sp.calendar_date, sp.subdivision_key, sp.category_key;
