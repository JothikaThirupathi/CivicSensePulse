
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
    """Build a parameterised WHERE clause for complaint or event queries."""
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
    """Compute the five core service measures by dockets or feeder events."""

    if unit == "events":
        where_sql, params = _build_where_clause(
            "event_date",
            start_date,
            end_date,
            None,
            subdivisions,
            include_category_filter=False,
        )

        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS volume,
                SUM(
                    CASE WHEN event_end_at IS NOT NULL THEN 1 ELSE 0 END
                ) AS closed_count,
                SUM(
                    CASE WHEN event_end_at IS NULL THEN 1 ELSE 0 END
                ) AS open_backlog,
                ROUND(MEDIAN(event_resolution_hours), 2) AS median_hours,
                ROUND(
                    QUANTILE_CONT(event_resolution_hours, 0.90), 2
                ) AS p90_hours,
                ROUND(
                    100.0 * SUM(
                        CASE WHEN is_within_sop THEN 1 ELSE 0 END
                    ) / NULLIF(COUNT(*), 0),
                    1
                ) AS pct_within_sop
            FROM fact_feeder_events
            {where_sql}
            """,
            params,
        ).fetchone()

    else:
        where_sql, params = _build_where_clause(
            "logged_date",
            start_date,
            end_date,
            categories,
            subdivisions,
        )

        extra = (
            "AND NOT is_planned_shutdown"
            if where_sql
            else "WHERE NOT is_planned_shutdown"
        )

        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS volume,
                SUM(CASE WHEN is_closed THEN 1 ELSE 0 END)
                    AS closed_count,
                SUM(CASE WHEN NOT is_closed THEN 1 ELSE 0 END)
                    AS open_backlog,
                ROUND(
                    MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2
                ) AS median_hours,
                ROUND(
                    QUANTILE_CONT(resolution_hours, 0.90)
                    FILTER (WHERE is_closed), 2
                ) AS p90_hours,
                ROUND(
                    100.0 * SUM(
                        CASE WHEN sop_outcome = 'WITHIN_STD'
                        THEN 1 ELSE 0 END
                    ) / NULLIF(COUNT(*), 0),
                    1
                ) AS pct_within_sop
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


def get_grouped_performance(
    conn: duckdb.DuckDBPyConnection,
    group_columns: list[str],
    category: str | None = None,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    exclude_unallocated: bool = False,
) -> pd.DataFrame:
    """Return centralised service performance measures by group."""

    allowed_columns = {
        "subdivision_key",
        "area_type",
        "sop_area_class",
        "logged_month",
        "category_key",
    }

    if not group_columns or any(
        column not in allowed_columns for column in group_columns
    ):
        raise ValueError("Invalid performance grouping columns")

    groups = ", ".join(group_columns)

    filters = ["NOT is_planned_shutdown"]
    params: list = []

    if category is not None:
        filters.append("category_key = ?")
        params.append(category)

    if start_date is not None:
        filters.append("logged_date >= ?")
        params.append(str(start_date))

    if end_date is not None:
        filters.append("logged_date <= ?")
        params.append(str(end_date))

    if exclude_unallocated:
        filters.append("area_type <> 'UNALLOCATED'")

    where_clause = " AND ".join(filters)

    query = f"""
        SELECT
            {groups},
            MAX(target_hours) AS target_hours,
            COUNT(*) AS volume,
            SUM(CASE WHEN is_closed THEN 1 ELSE 0 END)
                AS closed_count,
            SUM(CASE WHEN NOT is_closed THEN 1 ELSE 0 END)
                AS open_backlog,
            SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END)
                AS within_std,
            SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END)
                AS late,
            SUM(CASE WHEN sop_outcome = 'PENDING' THEN 1 ELSE 0 END)
                AS pending,
            ROUND(
                MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2
            ) AS median_hrs,
            ROUND(
                QUANTILE_CONT(resolution_hours, 0.90)
                FILTER (WHERE is_closed), 2
            ) AS p90_hrs,
            ROUND(
                100.0 * SUM(
                    CASE WHEN sop_outcome = 'WITHIN_STD'
                    THEN 1 ELSE 0 END
                ) / NULLIF(COUNT(*), 0),
                1
            ) AS pct_within
        FROM fact_complaints
        WHERE {where_clause}
        GROUP BY {groups}
        ORDER BY pct_within ASC NULLS LAST
    """

    return conn.execute(query, params).df()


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
            "event_date",
            start_date,
            end_date,
            None,
            subdivisions,
            include_category_filter=False,
        )

        return conn.execute(
            f"""
            SELECT
                subdivision_key AS Subdivision,
                area_type AS Area_Type,
                sop_area_class AS SoP_Tier,
                COUNT(*) AS Volume,
                SUM(
                    CASE WHEN event_end_at IS NULL THEN 1 ELSE 0 END
                ) AS Pending,
                ROUND(
                    MEDIAN(event_resolution_hours), 2
                ) AS Median_Hrs,
                ROUND(
                    QUANTILE_CONT(event_resolution_hours, 0.90), 2
                ) AS P90_Hrs,
                ROUND(
                    100.0 * SUM(
                        CASE WHEN is_within_sop THEN 1 ELSE 0 END
                    ) / NULLIF(COUNT(*), 0),
                    1
                ) AS Pct_Within_Std
            FROM fact_feeder_events
            {where_sql}
            GROUP BY subdivision_key, area_type, sop_area_class
            ORDER BY Pct_Within_Std ASC NULLS LAST, Volume DESC
            """,
            params,
        ).df()

    where_sql, params = _build_where_clause(
        "logged_date",
        start_date,
        end_date,
        categories,
        subdivisions,
    )

    conditions = ["NOT is_planned_shutdown"]
    if where_sql:
        conditions.append(where_sql.replace("WHERE ", "", 1))

    result = get_grouped_performance(
        conn,
        ["subdivision_key", "area_type", "sop_area_class"],
        start_date=start_date,
        end_date=end_date,
    )

    if categories:
        cats = list(categories)
        placeholders = ", ".join(["?"] * len(cats))
        result = result[
            result["subdivision_key"].notna()
        ] if result.empty else result

        # Apply category filtering in SQL to preserve correct measures.
        category_query = f"""
            SELECT
                subdivision_key,
                area_type,
                sop_area_class,
                MAX(target_hours) AS target_hours,
                COUNT(*) AS volume,
                SUM(CASE WHEN NOT is_closed THEN 1 ELSE 0 END) AS pending,
                ROUND(
                    MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2
                ) AS median_hrs,
                ROUND(
                    QUANTILE_CONT(resolution_hours, 0.90)
                    FILTER (WHERE is_closed), 2
                ) AS p90_hrs,
                ROUND(
                    100.0 * SUM(
                        CASE WHEN sop_outcome = 'WITHIN_STD'
                        THEN 1 ELSE 0 END
                    ) / NULLIF(COUNT(*), 0),
                    1
                ) AS pct_within
            FROM fact_complaints
            WHERE NOT is_planned_shutdown
              AND category_key IN ({placeholders})
              {"AND logged_date >= ?" if start_date is not None else ""}
              {"AND logged_date <= ?" if end_date is not None else ""}
              {"AND subdivision_key IN (" + ", ".join(["?"] * len(list(subdivisions))) + ")" if subdivisions else ""}
            GROUP BY subdivision_key, area_type, sop_area_class
            ORDER BY pct_within ASC NULLS LAST, volume DESC
        """

        category_params = list(cats)
        if start_date is not None:
            category_params.append(str(start_date))
        if end_date is not None:
            category_params.append(str(end_date))
        if subdivisions:
            category_params.extend(list(subdivisions))

        result = conn.execute(category_query, category_params).df()

    elif subdivisions:
        result = result[result["subdivision_key"].isin(list(subdivisions))]

    return result.rename(
        columns={
            "subdivision_key": "Subdivision",
            "area_type": "Area_Type",
            "sop_area_class": "SoP_Tier",
            "volume": "Volume",
            "pending": "Pending",
            "median_hrs": "Median_Hrs",
            "p90_hrs": "P90_Hrs",
            "pct_within": "Pct_Within_Std",
        }
    ).sort_values(
        ["Pct_Within_Std", "Volume"],
        ascending=[True, False],
        na_position="last",
    )


def get_daily_trend(
    conn: duckdb.DuckDBPyConnection,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
    categories: Iterable[str] | None = None,
    subdivisions: Iterable[str] | None = None,
) -> pd.DataFrame:
    """Return daily opened, closed, and end-of-day backlog trend."""

    where_sql, params = _build_where_clause(
        "calendar_date",
        start_date,
        end_date,
        categories,
        subdivisions,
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
    """Generate VUVL Standards of Performance Monthly Statement."""

    if group_by not in {"category", "subdivision"}:
        raise ValueError("group_by must be 'category' or 'subdivision'")

    dim_col = (
        "category_key" if group_by == "category" else "subdivision_key"
    )
    label = (
        "Nature of complaint" if group_by == "category" else "Subdivision"
    )

    return conn.execute(
        f"""
        SELECT
            {dim_col} AS "{label}",
            COUNT(*) AS Received,
            SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END)
                AS "Within std.",
            SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END) AS Late,
            SUM(CASE WHEN sop_outcome = 'PENDING' THEN 1 ELSE 0 END)
                AS Pending,
            ROUND(
                100.0 * SUM(
                    CASE WHEN sop_outcome = 'WITHIN_STD'
                    THEN 1 ELSE 0 END
                ) / NULLIF(COUNT(*), 0),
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
    """Generate VUVL Weekly Docket Position for Monday Review."""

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
            SUM(
                CASE
                    WHEN a.logged_date < b.week_start
                     AND (
                         a.closed_date IS NULL
                         OR a.closed_date >= b.week_start
                     )
                    THEN 1 ELSE 0
                END
            ) AS "Brought fwd",
            SUM(
                CASE
                    WHEN a.logged_date BETWEEN b.week_start AND b.week_end
                    THEN 1 ELSE 0
                END
            ) AS Logged,
            SUM(
                CASE
                    WHEN a.is_closed
                     AND a.closed_date BETWEEN b.week_start AND b.week_end
                    THEN 1 ELSE 0
                END
            ) AS Closed,
            SUM(
                CASE
                    WHEN a.logged_date <= b.week_end
                     AND (
                         a.closed_date IS NULL
                         OR a.closed_date > b.week_end
                     )
                    THEN 1 ELSE 0
                END
            ) AS Pending,
            SUM(
                CASE
                    WHEN a.logged_date <= b.week_end
                     AND (
                         a.closed_date IS NULL
                         OR a.closed_date > b.week_end
                     )
                     AND EPOCH(
                         (
                             b.week_end
                             + INTERVAL '23 hours 59 minutes 59 seconds'
                         ) - a.logged_at
                     ) / 3600.0 > a.target_hours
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
    """Return non-PII list of dockets that breached their SoP limit."""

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


def get_area_comparison(
    conn: duckdb.DuckDBPyConnection,
    start_date: date | str,
    end_date: date | str,
) -> pd.DataFrame:
    """Return centralised Urban/Rural service performance measures."""

    result = get_grouped_performance(
        conn,
        ["logged_month", "sop_area_class"],
        start_date=start_date,
        end_date=end_date,
        exclude_unallocated=True,
    )

    return result.rename(
        columns={
            "logged_month": "Month",
            "sop_area_class": "Area_Class",
            "volume": "Dockets",
            "median_hrs": "Median_Hrs",
            "pct_within": "Pct_Within_Std",
        }
    )


def get_area_performance(
    conn: duckdb.DuckDBPyConnection,
) -> pd.DataFrame:
    """Return centralised service performance measures by area."""

    return get_grouped_performance(
        conn,
        ["area_type", "sop_area_class"],
    )
