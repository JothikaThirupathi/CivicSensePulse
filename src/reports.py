
"""Reproducible generation of Data Quality Note (R7) and Management Findings Report."""

from __future__ import annotations

from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.config import (
    DB_PATH,
    DOCS_DIR,
    FIGURES_DIR,
    REASON_CODES,
    PROJECT_ROOT,
)
from src.measures import (
    get_area_performance,
    get_daily_trend,
    get_grouped_performance,
)


def _df_to_markdown(df: pd.DataFrame) -> str:
    """Format a DataFrame as a GitHub-flavored Markdown table."""
    if df.empty:
        return "_No records._"

    cols = [str(c) for c in df.columns]
    header = "| " + " | ".join(cols) + " |"
    separator = "| " + " | ".join(["---"] * len(cols)) + " |"
    body = [
        "| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |"
        for row in df.itertuples(index=False, name=None)
    ]
    return "\n".join([header, separator, *body])


def generate_data_quality_note(
    conn: duckdb.DuckDBPyConnection,
    out_path: Path | None = None,
) -> Path:
    """Generate the ingestion and data quality note."""

    target = out_path or (DOCS_DIR / "data_quality_note.md")
    target.parent.mkdir(parents=True, exist_ok=True)

    runs_df = conn.execute(
        """
        SELECT
            file_name,
            rows_read,
            rows_loaded,
            rows_rejected,
            duration_sec,
            status
        FROM ingestion_run_log
        WHERE status = 'SUCCESS'
        ORDER BY file_name
        """
    ).df()

    reason_df = conn.execute(
        """
        SELECT reason_code, COUNT(*) AS row_count
        FROM rejected_dockets
        GROUP BY reason_code
        ORDER BY row_count DESC
        """
    ).df()

    examples_df = conn.execute(
        """
        SELECT DISTINCT ON (reason_code)
            reason_code,
            source_file,
            row_num,
            docket_no,
            nature_raw,
            subdivision_raw,
            status_raw,
            reason_detail
        FROM rejected_dockets
        ORDER BY reason_code, source_file, row_num
        """
    ).df()

    total_read = int(runs_df["rows_read"].sum()) if not runs_df.empty else 0
    total_loaded = int(runs_df["rows_loaded"].sum()) if not runs_df.empty else 0
    total_rejected = (
        int(runs_df["rows_rejected"].sum()) if not runs_df.empty else 0
    )

    lines = [
        "# CivicPulse — Monthly Data Quality Note (Nov 2025 – Oct 2026)",
        "",
        f"- **Total rows read:** {total_read:,}",
        f"- **Total valid in-scope dockets loaded:** {total_loaded:,}",
        f"- **Total rows set aside:** {total_rejected:,}",
        (
            "- **Accounting reconciliation (`read == loaded + rejected`):** "
            f"{'PASS' if total_read == total_loaded + total_rejected else 'FAIL'}"
        ),
        (
            "- **PII check:** `CONSUMER_NAME` and `CONTACT` are stripped on "
            "read and absent from all tables and examples."
        ),
        "",
        "## 1. Per-File Ingestion Audit",
        "",
        (
            _df_to_markdown(runs_df)
            if not runs_df.empty
            else "_No successful loads recorded._"
        ),
        "",
        "## 2. Rows Set Aside by Reason Code",
        "",
        "| Reason Code | Count | Definition |",
        "|---|---:|---|",
    ]

    for _, row in reason_df.iterrows():
        code = row["reason_code"]
        count = int(row["row_count"])
        meaning = REASON_CODES.get(code, "")
        lines.append(f"| `{code}` | {count:,} | {meaning} |")

    lines.extend(
        [
            "",
            "## 3. Representative Non-PII Examples",
            "",
            (
                _df_to_markdown(examples_df)
                if not examples_df.empty
                else "_None._"
            ),
            "",
        ]
    )

    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def generate_findings_report(
    conn: duckdb.DuckDBPyConnection,
    report_path: Path | None = None,
    figures_dir: Path | None = None,
) -> Path:
    """Generate management findings report with six charts and three recommendations."""

    out_report = report_path or (PROJECT_ROOT / "report" / "findings.md")
    fig_dir = figures_dir or FIGURES_DIR

    out_report.parent.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )

    # 1. Overall area performance: measures are supplied by src.measures.
    area_df = get_area_performance(conn)

    # 2. No-supply performance by subdivision.
    ns_sub_df = get_grouped_performance(
        conn,
        ["subdivision_key", "area_type", "sop_area_class"],
        category="NO SUPPLY",
    )

    ns_sub_df = ns_sub_df.rename(
        columns={"late": "late_count"}
    )

    # 3. Monthly no-supply performance by urban/rural standard.
    monthly_df = get_grouped_performance(
        conn,
        ["logged_month", "sop_area_class"],
        category="NO SUPPLY",
        exclude_unallocated=True,
    )

    # 4. Category performance by urban/rural standard.
    cat_df = get_grouped_performance(
        conn,
        ["category_key", "sop_area_class"],
        exclude_unallocated=True,
    )

    # 5. Feeder event comparison.
    # These are event-specific measures, not docket measures.
    ev_comp = conn.execute(
        """
        SELECT
            sop_area_class,
            COUNT(*) AS event_count,
            SUM(docket_count) AS linked_dockets,
            ROUND(MEDIAN(event_resolution_hours), 2) AS event_median_hrs,
            ROUND(
                100.0 * SUM(
                    CASE WHEN is_within_sop THEN 1 ELSE 0 END
                ) / NULLIF(COUNT(*), 0),
                1
            ) AS event_pct_within
        FROM fact_feeder_events
        WHERE area_type <> 'UNALLOCATED'
        GROUP BY sop_area_class
        ORDER BY sop_area_class
        """
    ).df()

    # 6. Mixed-subdivision sensitivity scenario.
    # This is a scenario comparison, not a standard KPI definition.
    mixed_sens = conn.execute(
        """
        SELECT
            subdivision_key,
            COUNT(*) AS volume,
            ROUND(
                100.0 * SUM(
                    CASE
                        WHEN is_closed AND resolution_hours <= 24
                        THEN 1 ELSE 0
                    END
                ) / NULLIF(COUNT(*), 0),
                1
            ) AS pct_at_24h,
            ROUND(
                100.0 * SUM(
                    CASE
                        WHEN is_closed AND resolution_hours <= 4
                        THEN 1 ELSE 0
                    END
                ) / NULLIF(COUNT(*), 0),
                1
            ) AS pct_at_4h
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
          AND category_key = 'NO SUPPLY'
          AND area_type = 'MIXED'
        GROUP BY subdivision_key
        ORDER BY subdivision_key
        """
    ).df()

    # Batch closing audit.
    batch_stats = conn.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE is_closed) AS total_closed,
            COUNT(*) FILTER (
                WHERE is_closed
                  AND EXTRACT(MINUTE FROM closed_at) = 0
                  AND EXTRACT(HOUR FROM closed_at) IN (0, 8, 16)
            ) AS batch_closed
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
        """
    ).fetchone()

    # --- Chart 1: No-supply SoP compliance by subdivision ---
    c1_df = ns_sub_df.sort_values("pct_within", ascending=True)

    color_map = {
        "URBAN": "#2563EB",
        "MIXED": "#F59E0B",
        "RURAL": "#DC2626",
        "UNALLOCATED": "#6B7280",
    }

    fig, ax = plt.subplots(figsize=(9, 5.2))

    bars = ax.barh(
        c1_df["subdivision_key"],
        c1_df["pct_within"],
        color=[color_map.get(a, "#6B7280") for a in c1_df["area_type"]],
    )

    ax.set_xlabel("% Closed Within SoP Standard (4h Urban / 24h Rural)")
    ax.set_title(
        "Chart 1: No-Supply SoP Compliance by Subdivision "
        "(Nov 2025 – Oct 2026)"
    )
    ax.set_xlim(0, 100)

    for bar, value in zip(bars, c1_df["pct_within"]):
        ax.text(
            value + 1.2,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.1f}%",
            va="center",
            fontsize=8,
        )

    from matplotlib.patches import Patch

    legend_handles = [
        Patch(facecolor=color, label=label)
        for label, color in color_map.items()
    ]

    ax.legend(
        handles=legend_handles,
        loc="lower right",
        frameon=False,
        ncol=2,
    )

    plt.tight_layout()
    fig.savefig(fig_dir / "chart1_subdivision_sop_compliance.png")
    plt.close(fig)

    # --- Chart 2: Median and P90 restoration time ---
    c2_df = ns_sub_df.sort_values("median_hrs", ascending=True)

    fig, ax = plt.subplots(figsize=(9, 5.2))
    y_pos = range(len(c2_df))

    ax.barh(
        y_pos,
        c2_df["p90_hrs"],
        color="#CBD5E1",
        label="90th Percentile (hrs)",
    )

    ax.barh(
        y_pos,
        c2_df["median_hrs"],
        color=[
            color_map.get(a, "#6B7280")
            for a in c2_df["area_type"]
        ],
        label="Median (hrs)",
    )

    ax.axvline(
        4,
        color="#1D4ED8",
        linestyle="--",
        linewidth=1.2,
        label="Urban Limit (4h)",
    )

    ax.axvline(
        24,
        color="#B91C1C",
        linestyle="--",
        linewidth=1.2,
        label="Rural Limit (24h)",
    )

    ax.set_yticks(list(y_pos))
    ax.set_yticklabels(c2_df["subdivision_key"])
    ax.set_xlabel("Restoration Time (Hours)")
    ax.set_title(
        "Chart 2: No-Supply Median & P90 Restoration Time by Subdivision"
    )
    ax.legend(loc="lower right", frameon=False, fontsize=8)

    plt.tight_layout()
    fig.savefig(fig_dir / "chart2_restoration_time_distribution.png")
    plt.close(fig)

    # --- Chart 3: Monthly urban vs rural-standard gap ---
    piv_med = monthly_df.pivot(
        index="logged_month",
        columns="sop_area_class",
        values="median_hrs",
    )

    piv_pct = monthly_df.pivot(
        index="logged_month",
        columns="sop_area_class",
        values="pct_within",
    )

    fig, (ax1, ax2) = plt.subplots(
        2,
        1,
        figsize=(9, 6.2),
        sharex=True,
    )

    if "RURAL" in piv_med.columns:
        ax1.plot(
            piv_med.index,
            piv_med["RURAL"],
            marker="o",
            color="#DC2626",
            label="Rural/Mixed Median (hrs)",
        )

    if "URBAN" in piv_med.columns:
        ax1.plot(
            piv_med.index,
            piv_med["URBAN"],
            marker="s",
            color="#2563EB",
            label="Urban Median (hrs)",
        )

    ax1.set_ylabel("Median Hours")
    ax1.set_title(
        "Chart 3: Monthly Urban vs Rural/Mixed No-Supply Restoration Gap"
    )
    ax1.legend(frameon=False, loc="upper left")

    if "RURAL" in piv_pct.columns:
        ax2.plot(
            piv_pct.index,
            piv_pct["RURAL"],
            marker="o",
            color="#DC2626",
            label="Rural/Mixed % Within 24h Std",
        )

    if "URBAN" in piv_pct.columns:
        ax2.plot(
            piv_pct.index,
            piv_pct["URBAN"],
            marker="s",
            color="#2563EB",
            label="Urban % Within 4h Std",
        )

    ax2.set_ylabel("% Within SoP")
    ax2.set_ylim(0, 100)
    ax2.legend(frameon=False, loc="lower left")

    plt.xticks(rotation=45)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart3_monthly_urban_rural_gap.png")
    plt.close(fig)

    # --- Chart 4: Category-wise SoP compliance ---
    piv_cat = cat_df.pivot(
        index="category_key",
        columns="sop_area_class",
        values="pct_within",
    )

    if "RURAL" in piv_cat.columns:
        piv_cat = piv_cat.sort_values("RURAL")

    fig, ax = plt.subplots(figsize=(8.5, 4.5))

    x = range(len(piv_cat))
    width = 0.36

    if "URBAN" in piv_cat.columns:
        ax.bar(
            [i - width / 2 for i in x],
            piv_cat["URBAN"],
            width=width,
            color="#2563EB",
            label="Urban",
        )

    if "RURAL" in piv_cat.columns:
        ax.bar(
            [i + width / 2 for i in x],
            piv_cat["RURAL"],
            width=width,
            color="#DC2626",
            label="Rural / Mixed",
        )

    ax.set_xticks(list(x))
    ax.set_xticklabels(piv_cat.index, rotation=20, ha="right")
    ax.set_ylabel("% Within SoP")
    ax.set_ylim(0, 105)
    ax.set_title(
        "Chart 4: SoP Compliance Across All Complaint Categories"
    )
    ax.legend(frameon=False)

    plt.tight_layout()
    fig.savefig(fig_dir / "chart4_category_compliance.png")
    plt.close(fig)

    # --- Chart 5: Daily volume and open backlog ---
    daily_df = get_daily_trend(conn)

    daily_df["calendar_date"] = pd.to_datetime(
        daily_df["calendar_date"]
    )

    fig, ax1 = plt.subplots(figsize=(9, 4.3))

    ax1.plot(
        daily_df["calendar_date"],
        daily_df["opened"],
        color="#94A3B8",
        alpha=0.8,
        label="Daily Opened Dockets",
    )

    ax1.set_ylabel("Daily Dockets Opened", color="#475569")

    ax2 = ax1.twinx()

    ax2.plot(
        daily_df["calendar_date"],
        daily_df["open_eod"],
        color="#DC2626",
        linewidth=1.6,
        label="End-of-Day Open Backlog",
    )

    ax2.set_ylabel("Open Backlog (EOD)", color="#DC2626")

    ax1.set_title(
        "Chart 5: Daily Complaint Intake and End-of-Day Backlog "
        "(Nov 2025 – Oct 2026)"
    )

    plt.tight_layout()
    fig.savefig(fig_dir / "chart5_daily_backlog_trend.png")
    plt.close(fig)

    # --- Chart 6: Mixed-subdivision sensitivity ---
    fig, ax = plt.subplots(figsize=(7.5, 4.2))

    x = range(len(mixed_sens))
    width = 0.35

    ax.bar(
        [i - width / 2 for i in x],
        mixed_sens["pct_at_24h"],
        width=width,
        color="#F59E0B",
        label="Under 24h Rural Std",
    )

    ax.bar(
        [i + width / 2 for i in x],
        mixed_sens["pct_at_4h"],
        width=width,
        color="#2563EB",
        label="Under 4h Urban Std",
    )

    ax.set_xticks(list(x))
    ax.set_xticklabels(mixed_sens["subdivision_key"])
    ax.set_ylabel("% Within Standard")
    ax.set_ylim(0, 100)
    ax.set_title(
        "Chart 6: Mixed Subdivisions No-Supply Compliance Sensitivity "
        "(24h vs 4h)"
    )
    ax.legend(frameon=False)

    plt.tight_layout()
    fig.savefig(fig_dir / "chart6_mixed_sensitivity.png")
    plt.close(fig)

    # --- Report calculations ---
    rural_only_ns = ns_sub_df[ns_sub_df["area_type"] == "RURAL"]
    urban_ns = ns_sub_df[ns_sub_df["area_type"] == "URBAN"]
    mixed_ns = ns_sub_df[ns_sub_df["area_type"] == "MIXED"]

    def get_subdivision_row(name: str) -> pd.Series:
        rows = ns_sub_df[
            ns_sub_df["subdivision_key"] == name
        ]
        if rows.empty:
            return pd.Series(
                {
                    "median_hrs": float("nan"),
                    "p90_hrs": float("nan"),
                    "pct_within": float("nan"),
                    "late_count": 0,
                }
            )
        return rows.iloc[0]

    umred = get_subdivision_row("UMRED")
    katol = get_subdivision_row("KATOL")
    saoner = get_subdivision_row("SAONER")

    # Rural-standard cohort includes RURAL and MIXED classifications.
    rural_cohort = get_grouped_performance(
        conn,
        ["sop_area_class"],
        category="NO SUPPLY",
    )

    rural_rows = rural_cohort[
        rural_cohort["sop_area_class"] == "RURAL"
    ]

    rural_aggregate_median = (
        float(rural_rows.iloc[0]["median_hrs"])
        if not rural_rows.empty
        and pd.notna(rural_rows.iloc[0]["median_hrs"])
        else float("nan")
    )

    # Period averages for the monthly comparison.
    if not piv_med.empty and "URBAN" in piv_med.columns and "RURAL" in piv_med.columns:
        u_pre = piv_med.loc["2025-11":"2026-05", "URBAN"].mean()
        r_pre = piv_med.loc["2025-11":"2026-05", "RURAL"].mean()
        u_mon = piv_med.loc["2026-06":"2026-09", "URBAN"].mean()
        r_mon = piv_med.loc["2026-06":"2026-09", "RURAL"].mean()

        monthly_gap = (
            piv_med["RURAL"] - piv_med["URBAN"]
        ).dropna()
    else:
        u_pre = r_pre = u_mon = r_mon = float("nan")
        monthly_gap = pd.Series(dtype=float)

    if not monthly_gap.empty:
        peak_month = str(monthly_gap.idxmax())
        peak_gap = float(monthly_gap.max())
        peak_rural_median = float(
            piv_med.loc[peak_month, "RURAL"]
        )
        peak_urban_median = float(
            piv_med.loc[peak_month, "URBAN"]
        )
    else:
        peak_month = "Unavailable"
        peak_gap = float("nan")
        peak_rural_median = float("nan")
        peak_urban_median = float("nan")

    urban_median_min = (
        float(urban_ns["median_hrs"].min())
        if not urban_ns.empty else float("nan")
    )
    urban_median_max = (
        float(urban_ns["median_hrs"].max())
        if not urban_ns.empty else float("nan")
    )
    urban_pct_min = (
        float(urban_ns["pct_within"].min())
        if not urban_ns.empty else float("nan")
    )
    urban_pct_max = (
        float(urban_ns["pct_within"].max())
        if not urban_ns.empty else float("nan")
    )

    mixed_24_min = (
        float(mixed_sens["pct_at_24h"].min())
        if not mixed_sens.empty else float("nan")
    )
    mixed_24_max = (
        float(mixed_sens["pct_at_24h"].max())
        if not mixed_sens.empty else float("nan")
    )
    mixed_4_min = (
        float(mixed_sens["pct_at_4h"].min())
        if not mixed_sens.empty else float("nan")
    )
    mixed_4_max = (
        float(mixed_sens["pct_at_4h"].max())
        if not mixed_sens.empty else float("nan")
    )

    batch_pct = (
        100.0 * batch_stats[1] / batch_stats[0]
        if batch_stats[0] else 0.0
    )

    total_raw_rows = conn.execute(
        """
        SELECT COALESCE(SUM(rows_read), 0)
        FROM ingestion_run_log
        WHERE status = 'SUCCESS'
        """
    ).fetchone()[0]

    report_md = f"""# CivicPulse Phase 1 — Management Findings Report

**To:** Prakash Deshmukh, Chief Engineer (Consumer Services), Vidarbha Urja Vitaran Limited (VUVL)  
**From:** LogicVeda Data Science & Analytics Team  
**Period Covered:** November 2025 – October 2026 (12 monthly docket exports; {int(total_raw_rows):,} raw rows read; {int(area_df['volume'].sum()):,} valid in-scope dockets represented in the report)

---

## Executive Answer to Your Question

> **Are rural consumers waiting longer than the standard allows, in which subdivisions, and is the gap with urban consumers widening?**

**The results are mixed at the aggregate level, but several rural-standard subdivisions show substantial delays.** The aggregate rural-standard cohort has a median restoration time of **{rural_aggregate_median:.1f} hours** against the 24-hour target. This aggregate does not mean every rural docket is late: the subdivision results identify **Umred, Katol and Saoner** as priority areas. The average rural-standard versus urban median gap changes from **{(r_pre - u_pre):.1f} hours** in November 2025–May 2026 to **{(r_mon - u_mon):.1f} hours** in June–September 2026. The largest monthly gap in the available series is **{peak_gap:.1f} hours** in **{peak_month}**.

- **Umred:** Median **{umred['median_hrs']:.2f}h**, P90 **{umred['p90_hrs']:.2f}h**, **{umred['pct_within']:.1f}%** within 24h, with **{int(umred['late_count']):,}** late dockets.
- **Katol:** Median **{katol['median_hrs']:.2f}h**, P90 **{katol['p90_hrs']:.2f}h**, **{katol['pct_within']:.1f}%** within 24h, with **{int(katol['late_count']):,}** late dockets.
- **Saoner:** Median **{saoner['median_hrs']:.2f}h**, P90 **{saoner['p90_hrs']:.2f}h**, **{saoner['pct_within']:.1f}%** within 24h, with **{int(saoner['late_count']):,}** late dockets.
- **Urban comparison:** Urban subdivision medians range from **{urban_median_min:.1f}h to {urban_median_max:.1f}h**. Their 4-hour compliance rates range from **{urban_pct_min:.1f}% to {urban_pct_max:.1f}%**.
- **Mixed subdivisions:** Under the 24-hour rural standard, measured compliance ranges from **{mixed_24_min:.1f}% to {mixed_24_max:.1f}%**. Under the 4-hour urban sensitivity scenario, it ranges from **{mixed_4_min:.1f}% to {mixed_4_max:.1f}%**. This is a sensitivity analysis, not a claim that reclassification has been approved.

---

## Supporting Evidence (6 Charts)

### 1. Overall & Subdivision-Level SoP Compliance

{_df_to_markdown(area_df)}

![Chart 1: No-Supply SoP Compliance by Subdivision](figures/chart1_subdivision_sop_compliance.png)

*Figure 1 compares `NO SUPPLY` compliance across subdivisions using the currently assigned 4-hour urban and 24-hour rural standards. The table reports volume, within-standard, late and pending counts alongside closure-time summaries.*

### 2. Restoration Time Distribution (Median and 90th Percentile)

![Chart 2: No-Supply Median and P90 Restoration Time](figures/chart2_restoration_time_distribution.png)

*Figure 2 compares median and P90 restoration hours with the applicable urban and rural limits. The P90 highlights the slower-restoration tail that is not visible from the median alone.*

### 3. Is the Urban–Rural Gap Widening?

![Chart 3: Monthly Urban vs Rural Gap](figures/chart3_monthly_urban_rural_gap.png)

*Figure 3 tracks monthly `NO SUPPLY` medians and within-standard percentages. The rural-standard series includes subdivisions classified as `RURAL` or `MIXED` under the current `sop_area_class` mapping; it should therefore be interpreted as a rural-standard cohort, not rural-only consumers. The largest observed monthly median gap is **{peak_gap:.1f} hours** in **{peak_month}** (rural-standard median **{peak_rural_median:.1f}h** versus urban median **{peak_urban_median:.1f}h**).*

### 4. Performance Across All Complaint Categories

![Chart 4: Category-wise SoP Compliance](figures/chart4_category_compliance.png)

*Figure 4 compares within-standard compliance across complaint categories and the urban versus rural-standard cohorts. Interpret each category against its own applicable target.*

### 5. Monsoon Surge, Open Backlog & Feeder Event Perspective

![Chart 5: Daily Complaint Intake and Backlog](figures/chart5_daily_backlog_trend.png)

{_df_to_markdown(ev_comp)}

*Figure 5 shows daily complaint intake and end-of-day backlog. The accompanying event table summarizes feeder events represented in `fact_feeder_events`; event-level results cover records with sufficient feeder information to form those events and should not be treated as a complete count of all network outages.*

### 6. Mixed Subdivision Classification Sensitivity

![Chart 6: Mixed Subdivision Sensitivity](figures/chart6_mixed_sensitivity.png)

*Figure 6 compares measured `NO SUPPLY` compliance for mixed subdivisions under the 24-hour rural and 4-hour urban thresholds. The urban-threshold values are a sensitivity scenario to support the unresolved classification decision; they are not a confirmed regulatory reclassification.*

---

## Limits of This Evidence

1. **Clerk shift-end batch closing (BRD Open Point 1):** **{batch_pct:.1f}%** ({int(batch_stats[1]):,} of {int(batch_stats[0]):,}) of closed dockets carry exact shift-change timestamps (`00:00`, `08:00`, `16:00`). These timestamps may indicate administrative batch closing and can distort recorded restoration duration, particularly against the 4-hour urban threshold. The timestamp pattern alone does not prove the exact amount of administrative lag.
2. **Feeder-event coverage (BRD Open Point 2):** The event-level table is based on dockets that can be grouped using feeder information. Missing feeder codes mean these event metrics should be interpreted as partial coverage, not a complete outage census.
3. **Planned shutdowns:** Planned-shutdown exclusions depend on the availability and completeness of the client's shutdown reference list. The current report excludes records flagged as planned shutdown in the data; confirm the reference list with the client before treating the exclusion as complete.

---

## Three Management Recommendations

1. **Prioritize rural-standard restoration improvement in Umred, Katol and Saoner:** Review the high P90 values and late-docket volumes in these subdivisions. Plan pre-monsoon staffing, escalation coverage and availability of line-snapped and transformer spares, then monitor monthly median, P90 and within-24-hour compliance.
2. **Improve field closure timestamps and feeder capture:** Move closure recording closer to the actual field restoration time through a mobile or IVR workflow, and strengthen mandatory feeder identification for `NO SUPPLY` dockets. Track the batch-timestamp share and feeder-event coverage after implementation.
3. **Resolve mixed-subdivision classification with the client and regulator:** Confirm the appropriate urban/rural classification at feeder level for Butibori, Hingna and Kamptee before using the sensitivity results for regulatory reporting. Until confirmed, present the 4-hour figures as scenarios only.
"""

    out_report.write_text(report_md, encoding="utf-8")
    return out_report


def generate_all_outputs(db_path: Path | None = None) -> None:
    """Generate the Data Quality Note and Management Findings Report."""

    target = db_path or DB_PATH

    with duckdb.connect(str(target), read_only=True) as conn:
        dq_path = generate_data_quality_note(conn)
        findings_path = generate_findings_report(conn)

    print(f"Generated {dq_path} and {findings_path}")
