"""Single authoritative measure definitions for CivicPulse (BRD 7.4, 7.5, 7.7, Sec 9)."""

from __future__ import annotations

from datetime import date
from typing import Iterable

import duckdb
import pandas as pd


def _build_where_clause(
    date_col: str,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    categories: Iterable[str] | None = None,
    subdivisions: Iterable[str] | None = None,
    include_category_filter: bool = True,
) -> tuple[str, list]:
    clauses = []
    params: list = []
    if start_date is not None:
        clauses.append(f"{date_col} >= ?")
        params.append(str(start_date))
    if end_date is not None:
        clauses.append(f"{date_col} <= ?")
        params.append(str(end_date))
    if include_category_filter and categories:
        cats = list(categories)
        placeholders = ", ".join(["?"] * len(cats))
        clauses.append(f"category_key IN ({placeholders})")
        params.extend(cats)
    if subdivisions:
        subs = list(subdivisions)
        placeholders = ", ".join(["?"] * len(subs))
        clauses.append(f"subdivision_key IN ({placeholders})")
        params.extend(subs)
    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


def get_kpis(
    conn: duckdb.DuckDBPyConnection,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    categories: Iterable[str] | None = None,
    subdivisions: Iterable[str] | None = None,
    unit: str = "dockets",
) -> dict:
    """Compute the five core service measures by dockets or by feeder events."""
    if unit == "events":
        where_sql, params = _build_where_clause(
            "event_date", start_date, end_date, None, subdivisions, include_category_filter=False
        )
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS volume,
                SUM(CASE WHEN event_end_at IS NOT NULL THEN 1 ELSE 0 END) AS closed_count,
                SUM(CASE WHEN event_end_at IS NULL THEN 1 ELSE 0 END) AS open_backlog,
                ROUND(MEDIAN(event_resolution_hours), 2) AS median_hours,
                ROUND(QUANTILE_CONT(event_resolution_hours, 0.90), 2) AS p90_hours,
                ROUND(100.0 * SUM(CASE WHEN is_within_sop THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS pct_within_sop
            FROM fact_feeder_events
            {where_sql}
            """,
            params,
        ).fetchone()
    else:
        where_sql, params = _build_where_clause(
            "logged_date", start_date, end_date, categories, subdivisions
        )
        extra = "AND NOT is_planned_shutdown" if where_sql else "WHERE NOT is_planned_shutdown"
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS volume,
                SUM(CASE WHEN is_closed THEN 1 ELSE 0 END) AS closed_count,
                SUM(CASE WHEN NOT is_closed THEN 1 ELSE 0 END) AS open_backlog,
                ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS median_hours,
                ROUND(QUANTILE_CONT(resolution_hours, 0.90) FILTER (WHERE is_closed), 2) AS p90_hours,
                ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS pct_within_sop
            FROM fact_complaints
            {where_sql} {extra}
            """,
            params,
        ).fetchone()

    return {
        "volume": int(row[0] or 0),
        "closed_count": int(row[1] or 0),
        "open_backlog": int(row[2] or 0),
        "median_hours": float(row[3]) if row[3] is not None else None,
        "p90_hours": float(row[4]) if row[4] is not None else None,
        "pct_within_sop": float(row[5]) if row[5] is not None else None,
    }


def get_subdivision_ranking(
    conn: duckdb.DuckDBPyConnection,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    categories: Iterable[str] | None = None,
    subdivisions: Iterable[str] | None = None,
    unit: str = "dockets",
) -> pd.DataFrame:
    """Return ranked subdivision performance table."""
    if unit == "events":
        where_sql, params = _build_where_clause(
            "event_date", start_date, end_date, None, subdivisions, include_category_filter=False
        )
        return conn.execute(
            f"""
            SELECT
                subdivision_key AS Subdivision,
                area_type AS Area_Type,
                sop_area_class AS SoP_Tier,
                COUNT(*) AS Volume,
                SUM(CASE WHEN event_end_at IS NULL THEN 1 ELSE 0 END) AS Pending,
                ROUND(MEDIAN(event_resolution_hours), 2) AS Median_Hrs,
                ROUND(QUANTILE_CONT(event_resolution_hours, 0.90), 2) AS P90_Hrs,
                ROUND(100.0 * SUM(CASE WHEN is_within_sop THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS Pct_Within_Std
            FROM fact_feeder_events
            {where_sql}
            GROUP BY subdivision_key, area_type, sop_area_class
            ORDER BY Pct_Within_Std ASC NULLS LAST, Volume DESC
            """,
            params,
        ).df()

    where_sql, params = _build_where_clause(
        "logged_date", start_date, end_date, categories, subdivisions
    )
    extra = "AND NOT is_planned_shutdown" if where_sql else "WHERE NOT is_planned_shutdown"
    return conn.execute(
        f"""
        SELECT
            subdivision_key AS Subdivision,
            area_type AS Area_Type,
            sop_area_class AS SoP_Tier,
            COUNT(*) AS Volume,
            SUM(CASE WHEN NOT is_closed THEN 1 ELSE 0 END) AS Pending,
            ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS Median_Hrs,
            ROUND(QUANTILE_CONT(resolution_hours, 0.90) FILTER (WHERE is_closed), 2) AS P90_Hrs,
            ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1) AS Pct_Within_Std
        FROM fact_complaints
        {where_sql} {extra}
        GROUP BY subdivision_key, area_type, sop_area_class
        ORDER BY Pct_Within_Std ASC NULLS LAST, Volume DESC
        """,
        params,
    ).df()


def get_daily_trend(
    conn: duckdb.DuckDBPyConnection,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    categories: Iterable[str] | None = None,
    subdivisions: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Return daily opened, closed, and end-of-day open backlog trend from daily_complaints."""
    where_sql, params = _build_where_clause(
        "calendar_date", start_date, end_date, categories, subdivisions
    )
    return conn.execute(
        f"""
        SELECT
            calendar_date,
            SUM(opened_count) AS opened,
            SUM(closed_count) AS closed,
            SUM(open_eod_count) AS open_eod,
            SUM(open_eod_beyond_sop) AS open_beyond_std
        FROM daily_complaints
        {where_sql}
        GROUP BY calendar_date
        ORDER BY calendar_date
        """,
        params,
    ).df()


def get_monthly_sop_statement(
    conn: duckdb.DuckDBPyConnection,
    year_month: str,
    group_by: str = "category",
) -> pd.DataFrame:
    """Generate VUVL Standards of Performance Monthly Statement (BRD R22-R24)."""
    dim_col = "category_key" if group_by == "category" else "subdivision_key"
    label = "Nature of complaint" if group_by == "category" else "Subdivision"
    return conn.execute(
        f"""
        SELECT
            {dim_col} AS "{label}",
            COUNT(*) AS Received,
            SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) AS "Within std.",
            SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END) AS Late,
            SUM(CASE WHEN sop_outcome = 'PENDING' THEN 1 ELSE 0 END) AS Pending,
            ROUND(
                100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
                2
            ) AS "% within std."
        FROM fact_complaints
        WHERE logged_month = ?
          AND NOT is_planned_shutdown
        GROUP BY {dim_col}
        ORDER BY Received DESC, "{label}" ASC
        """,
        [year_month],
    ).df()


def get_weekly_docket_position(
    conn: duckdb.DuckDBPyConnection,
    week_ending_date: date | str,
) -> pd.DataFrame:
    """Generate VUVL Weekly Docket Position for Monday Review (VUVL_report_formats.pdf p.1)."""
    return conn.execute(
        """
        WITH bounds AS (
            SELECT
                (CAST(? AS DATE) - INTERVAL 6 DAY)::DATE AS week_start,
                CAST(? AS DATE) AS week_end
        ),
        active AS (
            SELECT f.*
            FROM fact_complaints f
            WHERE NOT f.is_planned_shutdown
        )
        SELECT
            sub.subdivision_key AS Subdivision,
            SUM(CASE WHEN a.logged_date < b.week_start AND (a.closed_date IS NULL OR a.closed_date >= b.week_start) THEN 1 ELSE 0 END) AS "Brought fwd",
            SUM(CASE WHEN a.logged_date BETWEEN b.week_start AND b.week_end THEN 1 ELSE 0 END) AS Logged,
            SUM(CASE WHEN a.is_closed AND a.closed_date BETWEEN b.week_start AND b.week_end THEN 1 ELSE 0 END) AS Closed,
            SUM(CASE WHEN a.logged_date <= b.week_end AND (a.closed_date IS NULL OR a.closed_date > b.week_end) THEN 1 ELSE 0 END) AS Pending,
            SUM(
                CASE
                    WHEN a.logged_date <= b.week_end
                     AND (a.closed_date IS NULL OR a.closed_date > b.week_end)
                     AND EPOCH((b.week_end + INTERVAL '23 hours 59 minutes 59 seconds') - a.logged_at) / 3600.0 > a.target_hours
                    THEN 1 ELSE 0
                END
            ) AS "Beyond std."
        FROM dim_subdivision sub
        CROSS JOIN bounds b
        LEFT JOIN active a
            ON a.subdivision_key = sub.subdivision_key
        GROUP BY sub.subdivision_key
        ORDER BY Logged DESC, Pending DESC
        """,
        [str(week_ending_date), str(week_ending_date)],
    ).df()


def get_missed_sop_dockets(
    conn: duckdb.DuckDBPyConnection,
    year_month: str | None = None,
    subdivision: str | None = None,
) -> pd.DataFrame:
    """Return non-PII list of dockets that breached their SoP limit (BRD R21)."""
    clauses = ["NOT is_planned_shutdown", "sop_outcome = 'LATE'"]
    params: list = []
    if year_month:
        clauses.append("logged_month = ?")
        params.append(year_month)
    if subdivision:
        clauses.append("subdivision_key = ?")
        params.append(subdivision)
    where_sql = " AND ".join(clauses)
    return conn.execute(
        f"""
        SELECT
            docket_no,
            logged_month,
            subdivision_key,
            sop_area_class,
            category_key,
            logged_at,
            closed_at,
            ROUND(resolution_hours, 2) AS resolution_hours,
            target_hours,
            ROUND(resolution_hours - target_hours, 2) AS breach_hours,
            feeder_code
        FROM fact_complaints
        WHERE {where_sql}
        ORDER BY breach_hours DESC, logged_at DESC
        """,
        params,
    ).df()

