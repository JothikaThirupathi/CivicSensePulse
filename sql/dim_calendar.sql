-- Table: dim_calendar | Calendar dimension covering the reporting period and closure dates with Monday-review week endings.
-- Grain: One row per calendar date (calendar_date).

CREATE OR REPLACE TABLE dim_calendar AS
WITH bounds AS (
    SELECT
        COALESCE(MIN(logged_date), DATE '2025-11-01') AS min_d,
        GREATEST(
            COALESCE(MAX(logged_date), DATE '2026-10-31'),
            COALESCE(MAX(CAST(closed_at AS DATE)), DATE '2026-10-31')
        ) AS max_d
    FROM stg_dockets
),
series AS (
    SELECT CAST(gs AS DATE) AS calendar_date
    FROM bounds,
    GENERATE_SERIES(bounds.min_d, bounds.max_d, INTERVAL 1 DAY) AS t(gs)
)
SELECT
    calendar_date,
    EXTRACT(YEAR FROM calendar_date)::INTEGER AS year,
    EXTRACT(MONTH FROM calendar_date)::INTEGER AS month_num,
    STRFTIME(calendar_date, '%Y-%m') AS year_month,
    -- Sunday week-ending date for VUVL Weekly Docket Position (Monday review)
    CAST(calendar_date + ((7 - EXTRACT(ISODOW FROM calendar_date)::INTEGER) % 7) * INTERVAL 1 DAY AS DATE) AS week_ending_sunday,
    EXTRACT(ISODOW FROM calendar_date)::INTEGER AS day_of_week,
    STRFTIME(calendar_date, '%a') AS day_name,
    (EXTRACT(MONTH FROM calendar_date)::INTEGER BETWEEN 6 AND 9) AS is_monsoon
FROM series
ORDER BY calendar_date;
