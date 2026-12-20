
"""VUVL CivicPulse Service Analytics Dashboard (BRD 7.8 & Section 10)."""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import plotly.express as px
import streamlit as st

# Ensure project root is importable when launched via `streamlit run app/dashboard.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import DB_PATH
from src.measures import (
    get_area_comparison,
    get_daily_trend,
    get_kpis,
    get_missed_sop_dockets,
    get_monthly_sop_statement,
    get_subdivision_ranking,
    get_weekly_docket_position,
)

st.set_page_config(
    page_title="VUVL CivicPulse — Service Analytics",
    page_icon="⚡",
    layout="wide",
)


# High-contrast projector-friendly styling (BRD Sec 10)
st.markdown(
    """
    <style>
    [data-testid="stMetricValue"] { font-size: 2.1rem; font-weight: 700; }
    [data-testid="stMetricLabel"] { font-size: 1.05rem; font-weight: 600; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def _get_conn() -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        raise FileNotFoundError(
            f"DuckDB database not found at {DB_PATH}. Run `python -m src.pipeline rebuild` first."
        )
    return duckdb.connect(str(DB_PATH), read_only=True)


def main() -> None:
    st.title("VUVL CivicPulse — Consumer Service & SoP Analytics")
    st.caption(
        "Vidarbha Urja Vitaran Limited (Nagpur) | Authoritative DuckDB/Parquet Metrics (Zero PII)"
    )

    conn = _get_conn()

    # Sidebar filters (BRD R25)
    with st.sidebar:
        st.header("Filters")

        bounds = conn.execute(
            "SELECT MIN(logged_date), MAX(logged_date) FROM fact_complaints"
        ).fetchone()

        min_d, max_d = bounds[0], bounds[1]

        date_range = st.date_input(
            "Logged Date Range",
            value=(min_d, max_d),
            min_value=min_d,
            max_value=max_d,
        )

        start_d = (
            date_range[0]
            if isinstance(date_range, tuple) and len(date_range) >= 1
            else min_d
        )
        end_d = (
            date_range[1]
            if isinstance(date_range, tuple) and len(date_range) == 2
            else max_d
        )

        all_cats = [
            r[0]
            for r in conn.execute(
                "SELECT category_key FROM dim_category ORDER BY category_key"
            ).fetchall()
        ]

        sel_cats = st.multiselect(
            "Complaint Category", all_cats, default=all_cats
        )

        all_subs = [
            r[0]
            for r in conn.execute(
                "SELECT subdivision_key FROM dim_subdivision ORDER BY subdivision_key"
            ).fetchall()
        ]

        sel_subs = st.multiselect(
            "Subdivision", all_subs, default=all_subs
        )

        unit = st.radio(
            "Analysis Unit (BRD R16)",
            options=["dockets", "events"],
            format_func=lambda u: (
                "Individual Dockets"
                if u == "dockets"
                else "Feeder Outage Events (NO SUPPLY)"
            ),
        )

    # Top KPIs (BRD R11-R14, R16, Rule 8)
    kpis = get_kpis(
        conn, start_d, end_d, sel_cats, sel_subs, unit=unit
    )

    c1, c2, c3, c4, c5 = st.columns(5)

    c1.metric("Volume", f"{kpis['volume']:,}")

    c2.metric(
        "Median Time to Close",
        f"{kpis['median_hours']:.1f} hrs"
        if kpis["median_hours"] is not None
        else "N/A",
    )

    c3.metric(
        "90th Percentile Close",
        f"{kpis['p90_hours']:.1f} hrs"
        if kpis["p90_hours"] is not None
        else "N/A",
    )

    c4.metric("Open Backlog", f"{kpis['open_backlog']:,}")

    c5.metric(
        "% Within SoP",
        f"{kpis['pct_within_sop']:.1f}%"
        if kpis["pct_within_sop"] is not None
        else "N/A",
    )

    tab_overview, tab_ur, tab_reports, tab_dq = st.tabs(
        [
            "Monday Review & Trends",
            "Urban vs Rural & Breaches",
            "Regulatory Monthly & Weekly Reports",
            "Data Quality & Audit Log",
        ]
    )

    # Monday Review & Trends
    with tab_overview:
        left, right = st.columns([1.1, 1.2])

        with left:
            st.subheader(
                "Subdivision Ranking (Lowest SoP Compliance First)"
            )

            rank_df = get_subdivision_ranking(
                conn, start_d, end_d, sel_cats, sel_subs, unit=unit
            )

            st.dataframe(
                rank_df,
                use_container_width=True,
                hide_index=True,
            )

        with right:
            st.subheader("Daily Complaint Volume & Backlog Trend")

            trend_df = get_daily_trend(
                conn, start_d, end_d, sel_cats, sel_subs
            )

            if not trend_df.empty:
                fig_vol = px.line(
                    trend_df,
                    x="calendar_date",
                    y=["opened", "closed"],
                    labels={
                        "value": "Dockets",
                        "calendar_date": "Date",
                        "variable": "Series",
                    },
                    title="Daily Opened vs Closed Dockets",
                )

                st.plotly_chart(
                    fig_vol,
                    use_container_width=True,
                )

                fig_backlog = px.area(
                    trend_df,
                    x="calendar_date",
                    y=["open_eod", "open_beyond_std"],
                    labels={
                        "value": "Open Dockets (EOD)",
                        "calendar_date": "Date",
                        "variable": "Backlog",
                    },
                    title="End-of-Day Open Backlog & Overdue Dockets",
                )

                st.plotly_chart(
                    fig_backlog,
                    use_container_width=True,
                )

    # Urban vs Rural & Breaches
    with tab_ur:
        st.subheader("Urban vs Rural Restoration Comparison")

        ur_df = get_area_comparison(
            conn, start_d, end_d
        )

        if not ur_df.empty:
            fig_ur = px.line(
                ur_df,
                x="Month",
                y="Median_Hrs",
                color="Area_Class",
                markers=True,
                title="Monthly Median Restoration Time: Urban vs Rural/Mixed",
            )

            st.plotly_chart(
                fig_ur,
                use_container_width=True,
            )

        st.subheader(
            "Dockets That Missed Standard (Compensation Audit — BRD R21)"
        )

        breach_df = get_missed_sop_dockets(conn)

        st.dataframe(
            breach_df.head(500),
            use_container_width=True,
            hide_index=True,
        )

    # Regulatory Monthly & Weekly Reports
    with tab_reports:
        months = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT logged_month FROM fact_complaints ORDER BY logged_month"
            ).fetchall()
        ]

        sel_month = st.selectbox(
            "Select Month (Monthly SoP Statement)",
            months,
            index=len(months) - 1,
        )

        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown(
                "#### Standards of Performance: Monthly Statement (By Nature)"
            )

            st.dataframe(
                get_monthly_sop_statement(
                    conn, sel_month, group_by="category"
                ),
                use_container_width=True,
                hide_index=True,
            )

        with col_b:
            st.markdown(
                "#### Monthly Statement (By Subdivision — Apr 2027 Ready)"
            )

            st.dataframe(
                get_monthly_sop_statement(
                    conn, sel_month, group_by="subdivision"
                ),
                use_container_width=True,
                hide_index=True,
            )

        st.markdown("#### Weekly Docket Position (Monday Review)")

        weeks = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT week_ending_sunday FROM dim_calendar ORDER BY week_ending_sunday DESC"
            ).fetchall()
        ]

        sel_week = st.selectbox(
            "Week Ending (Sunday)",
            weeks,
            index=min(4, len(weeks) - 1),
        )

        st.dataframe(
            get_weekly_docket_position(conn, sel_week),
            use_container_width=True,
            hide_index=True,
        )

    # Data Quality & Audit Log
    with tab_dq:
        st.subheader("Ingestion Run Log (BRD R3)")

        st.dataframe(
            conn.execute(
                """
                SELECT
                    file_name,
                    rows_read,
                    rows_loaded,
                    rows_rejected,
                    duration_sec,
                    status,
                    finished_at
                FROM ingestion_run_log
                ORDER BY finished_at DESC
                """
            ).df(),
            use_container_width=True,
            hide_index=True,
        )

        st.subheader(
            "Rejected / Set-Aside Rows by Reason Code (BRD R5)"
        )

        st.dataframe(
            conn.execute(
                """
                SELECT
                    reason_code,
                    COUNT(*) AS row_count
                FROM rejected_dockets
                GROUP BY reason_code
                ORDER BY row_count DESC
                """
            ).df(),
            use_container_width=True,
            hide_index=True,
        )


if __name__ == "__main__":
    main()
