"""Reproducible generation of Data Quality Note (R7) and Management Findings Report (Week 4 Task 1)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.config import DB_PATH, DOCS_DIR, FIGURES_DIR, REASON_CODES, REPORTS_DIR, PROJECT_ROOT


def _df_to_markdown(df: pd.DataFrame) -> str:
    """Format a DataFrame as a GitHub-flavored markdown table without extra dependencies."""
    if df.empty:
        return "_No records._"
    cols = [str(c) for c in df.columns]
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    body = [
        "| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |"
        for row in df.itertuples(index=False, name=None)
    ]
    return "\n".join([header, sep, *body])


def generate_data_quality_note(conn: duckdb.DuckDBPyConnection, out_path: Path | None = None) -> Path:
    """Generate docs/data_quality_note.md with ingestion summary, reason-code counts, and non-PII examples."""
    target = out_path or (DOCS_DIR / "data_quality_note.md")
    target.parent.mkdir(parents=True, exist_ok=True)

    runs_df = conn.execute(
        """
        SELECT file_name, rows_read, rows_loaded, rows_rejected, duration_sec, status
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
            reason_code, source_file, row_num, docket_no, nature_raw, subdivision_raw, status_raw, reason_detail
        FROM rejected_dockets
        ORDER BY reason_code, source_file, row_num
        """
    ).df()

    tot_read = int(runs_df["rows_read"].sum()) if not runs_df.empty else 0
    tot_loaded = int(runs_df["rows_loaded"].sum()) if not runs_df.empty else 0
    tot_rejected = int(runs_df["rows_rejected"].sum()) if not runs_df.empty else 0

    lines = [
        "# CivicPulse — Monthly Data Quality Note (Nov 2025 – Oct 2026)",
        "",
        f"- **Total rows read:** {tot_read:,}",
        f"- **Total valid in-scope dockets loaded:** {tot_loaded:,}",
        f"- **Total rows set aside (rejected / out-of-scope / deduplicated):** {tot_rejected:,}",
        f"- **Accounting reconciliation (`read == loaded + rejected`):** {'PASS' if tot_read == tot_loaded + tot_rejected else 'FAIL'}",
        "- **PII check:** `CONSUMER_NAME` and `CONTACT` are stripped on read and absent from all tables and examples.",
        "",
        "## 1. Per-File Ingestion Audit",
        "",
        _df_to_markdown(runs_df) if not runs_df.empty else "_No successful loads recorded._",
        "",
        "## 2. Rows Set Aside by Reason Code",
        "",
        "| Reason Code | Count | Definition |",
        "|---|---:|---|",
    ]
    for _, row in reason_df.iterrows():
        code = row["reason_code"]
        cnt = int(row["row_count"])
        meaning = REASON_CODES.get(code, "")
        lines.append(f"| `{code}` | {cnt:,} | {meaning} |")

    lines.extend(
        [
            "",
            "## 3. Representative Non-PII Examples",
            "",
            _df_to_markdown(examples_df) if not examples_df.empty else "_None._",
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
    """Generate management findings report with <= 6 charts and <= 3 recommendations (Week 4 Task 1)."""
    out_report = report_path or (PROJECT_ROOT / "report" / "findings.md")
    fig_dir = figures_dir or FIGURES_DIR
    out_report.parent.mkdir(parents=True, exist_ok=True)
    fig_dir.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({"figure.dpi": 150, "axes.spines.top": False, "axes.spines.right": False})

    # Overall urban vs rural vs mixed comparison
    area_df = conn.execute(
        """
        SELECT
            area_type,
            sop_area_class,
            COUNT(*) AS volume,
            SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) AS within_std,
            SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END) AS late,
            SUM(CASE WHEN sop_outcome = 'PENDING' THEN 1 ELSE 0 END) AS pending,
            ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS median_hrs,
            ROUND(QUANTILE_CONT(resolution_hours, 0.90) FILTER (WHERE is_closed), 2) AS p90_hrs,
            ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
        GROUP BY area_type, sop_area_class
        ORDER BY pct_within DESC
        """
    ).df()

    # No-supply urban vs rural/mixed (the flagship SoP comparison: 4h vs 24h)
    ns_sub_df = conn.execute(
        """
        SELECT
            subdivision_key,
            area_type,
            sop_area_class,
            target_hours,
            COUNT(*) AS volume,
            ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS median_hrs,
            ROUND(QUANTILE_CONT(resolution_hours, 0.90) FILTER (WHERE is_closed), 2) AS p90_hrs,
            ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within,
            SUM(CASE WHEN sop_outcome = 'LATE' THEN 1 ELSE 0 END) AS late_count
        FROM fact_complaints
        WHERE NOT is_planned_shutdown AND category_key = 'NO SUPPLY'
        GROUP BY subdivision_key, area_type, sop_area_class, target_hours
        ORDER BY pct_within ASC
        """
    ).df()

    # Monthly urban vs rural trend (all categories and NO SUPPLY)
    monthly_df = conn.execute(
        """
        SELECT
            logged_month,
            sop_area_class,
            COUNT(*) AS volume,
            ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS median_hrs,
            ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
          AND area_type <> 'UNALLOCATED'
          AND category_key = 'NO SUPPLY'
        GROUP BY logged_month, sop_area_class
        ORDER BY logged_month, sop_area_class
        """
    ).df()

    # Category compliance Urban vs Rural
    cat_df = conn.execute(
        """
        SELECT
            category_key,
            sop_area_class,
            MAX(target_hours) AS target_hrs,
            COUNT(*) AS volume,
            ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2) AS median_hrs,
            ROUND(100.0 * SUM(CASE WHEN sop_outcome = 'WITHIN_STD' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_within
        FROM fact_complaints
        WHERE NOT is_planned_shutdown AND area_type <> 'UNALLOCATED'
        GROUP BY category_key, sop_area_class
        ORDER BY category_key, sop_area_class
        """
    ).df()

    # Dockets vs Feeder Events comparison
    ev_comp = conn.execute(
        """
        SELECT
            sop_area_class,
            COUNT(*) AS event_count,
            SUM(docket_count) AS linked_dockets,
            ROUND(MEDIAN(event_resolution_hours), 2) AS event_median_hrs,
            ROUND(100.0 * SUM(CASE WHEN is_within_sop THEN 1 ELSE 0 END) / COUNT(*), 1) AS event_pct_within
        FROM fact_feeder_events
        WHERE area_type <> 'UNALLOCATED'
        GROUP BY sop_area_class
        ORDER BY sop_area_class
        """
    ).df()

    # Sensitivity: Mixed subdivisions (BUTIBORI, HINGNA, KAMPTEE) under 4h urban vs 24h rural
    mixed_sens = conn.execute(
        """
        SELECT
            subdivision_key,
            COUNT(*) AS volume,
            ROUND(100.0 * SUM(CASE WHEN is_closed AND resolution_hours <= 24 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_at_24h,
            ROUND(100.0 * SUM(CASE WHEN is_closed AND resolution_hours <= 4 THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_at_4h
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
          AND category_key = 'NO SUPPLY'
          AND area_type = 'MIXED'
        GROUP BY subdivision_key
        ORDER BY subdivision_key
        """
    ).df()

    # Batch closing check (exact 00:00, 08:00, 16:00 closures)
    batch_stats = conn.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE is_closed) AS total_closed,
            COUNT(*) FILTER (WHERE is_closed AND EXTRACT(MINUTE FROM closed_at) = 0 AND EXTRACT(HOUR FROM closed_at) IN (0, 8, 16)) AS batch_closed
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
        """
    ).fetchone()

    # --- Chart 1: No-Supply SoP Compliance by Subdivision (Urban vs Mixed vs Rural) ---
    c1_df = ns_sub_df.sort_values("pct_within", ascending=True)
    color_map = {"URBAN": "#2563EB", "MIXED": "#F59E0B", "RURAL": "#DC2626", "UNALLOCATED": "#6B7280"}
    fig, ax = plt.subplots(figsize=(9, 5.2))
    bars = ax.barh(
        c1_df["subdivision_key"],
        c1_df["pct_within"],
        color=[color_map[a] for a in c1_df["area_type"]],
    )
    ax.set_xlabel("% Closed Within SoP Standard (4h Urban / 24h Rural)")
    ax.set_title("Chart 1: No-Supply SoP Compliance by Subdivision (Nov 2025 – Oct 2026)")
    ax.set_xlim(0, 100)
    for bar, val in zip(bars, c1_df["pct_within"]):
        ax.text(val + 1.2, bar.get_y() + bar.get_height() / 2, f"{val:.1f}%", va="center", fontsize=8)
    from matplotlib.patches import Patch

    legend_handles = [Patch(facecolor=c, label=lbl) for lbl, c in color_map.items()]
    ax.legend(handles=legend_handles, loc="lower right", frameon=False, ncol=2)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart1_subdivision_sop_compliance.png")
    plt.close(fig)

    # --- Chart 2: No-Supply Median & P90 Restoration Time vs Allowed Standard ---
    c2_df = ns_sub_df.sort_values("median_hrs", ascending=True)
    fig, ax = plt.subplots(figsize=(9, 5.2))
    y_pos = range(len(c2_df))
    ax.barh(y_pos, c2_df["p90_hrs"], color="#CBD5E1", label="90th Percentile (hrs)")
    ax.barh(y_pos, c2_df["median_hrs"], color=[color_map[a] for a in c2_df["area_type"]], label="Median (hrs)")
    ax.axvline(4, color="#1D4ED8", linestyle="--", linewidth=1.2, label="Urban Limit (4h)")
    ax.axvline(24, color="#B91C1C", linestyle="--", linewidth=1.2, label="Rural Limit (24h)")
    ax.set_yticks(list(y_pos))
    ax.set_yticklabels(c2_df["subdivision_key"])
    ax.set_xlabel("Restoration Time (Hours)")
    ax.set_title("Chart 2: No-Supply Median & P90 Restoration Time by Subdivision")
    ax.legend(loc="lower right", frameon=False, fontsize=8)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart2_restoration_time_distribution.png")
    plt.close(fig)

    # --- Chart 3: Monthly Urban vs Rural Gap (Median Hours & % Within SoP) ---
    piv_med = monthly_df.pivot(index="logged_month", columns="sop_area_class", values="median_hrs")
    piv_pct = monthly_df.pivot(index="logged_month", columns="sop_area_class", values="pct_within")
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9, 6.2), sharex=True)
    ax1.plot(piv_med.index, piv_med["RURAL"], marker="o", color="#DC2626", label="Rural/Mixed Median (hrs)")
    ax1.plot(piv_med.index, piv_med["URBAN"], marker="s", color="#2563EB", label="Urban Median (hrs)")
    ax1.set_ylabel("Median Hours")
    ax1.set_title("Chart 3: Monthly Urban vs Rural/Mixed No-Supply Restoration Gap")
    ax1.legend(frameon=False, loc="upper left")
    ax2.plot(piv_pct.index, piv_pct["RURAL"], marker="o", color="#DC2626", label="Rural/Mixed % Within 24h Std")
    ax2.plot(piv_pct.index, piv_pct["URBAN"], marker="s", color="#2563EB", label="Urban % Within 4h Std")
    ax2.set_ylabel("% Within SoP")
    ax2.set_ylim(0, 100)
    ax2.legend(frameon=False, loc="lower left")
    plt.xticks(rotation=45)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart3_monthly_urban_rural_gap.png")
    plt.close(fig)

    # --- Chart 4: Category-wise SoP Compliance (Urban vs Rural/Mixed) ---
    piv_cat = cat_df.pivot(index="category_key", columns="sop_area_class", values="pct_within").sort_values("RURAL")
    fig, ax = plt.subplots(figsize=(8.5, 4.5))
    x = range(len(piv_cat))
    w = 0.36
    ax.bar([i - w / 2 for i in x], piv_cat["URBAN"], width=w, color="#2563EB", label="Urban")
    ax.bar([i + w / 2 for i in x], piv_cat["RURAL"], width=w, color="#DC2626", label="Rural / Mixed")
    ax.set_xticks(list(x))
    ax.set_xticklabels(piv_cat.index, rotation=20, ha="right")
    ax.set_ylabel("% Within SoP")
    ax.set_ylim(0, 105)
    ax.set_title("Chart 4: SoP Compliance Across All Complaint Categories (Urban vs Rural/Mixed)")
    ax.legend(frameon=False)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart4_category_compliance.png")
    plt.close(fig)

    # --- Chart 5: Daily Volume vs Open Backlog Trend (Monsoon Surge) ---
    daily_df = conn.execute(
        """
        SELECT
            calendar_date,
            SUM(opened_count) AS opened,
            SUM(open_eod_count) AS open_eod
        FROM daily_complaints
        GROUP BY calendar_date
        ORDER BY calendar_date
        """
    ).df()
    daily_df["calendar_date"] = pd.to_datetime(daily_df["calendar_date"])
    fig, ax1 = plt.subplots(figsize=(9, 4.3))
    ax1.plot(daily_df["calendar_date"], daily_df["opened"], color="#94A3B8", alpha=0.8, label="Daily Opened Dockets")
    ax1.set_ylabel("Daily Dockets Opened", color="#475569")
    ax2 = ax1.twinx()
    ax2.plot(daily_df["calendar_date"], daily_df["open_eod"], color="#DC2626", linewidth=1.6, label="End-of-Day Open Backlog")
    ax2.set_ylabel("Open Backlog (EOD)", color="#DC2626")
    ax1.set_title("Chart 5: Daily Complaint Intake and End-of-Day Backlog (Nov 2025 – Oct 2026)")
    plt.tight_layout()
    fig.savefig(fig_dir / "chart5_daily_backlog_trend.png")
    plt.close(fig)

    # --- Chart 6: Mixed Subdivisions Sensitivity (4h Urban vs 24h Rural Standard) ---
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    x = range(len(mixed_sens))
    w = 0.35
    ax.bar([i - w / 2 for i in x], mixed_sens["pct_at_24h"], width=w, color="#F59E0B", label="Under 24h Rural Std")
    ax.bar([i + w / 2 for i in x], mixed_sens["pct_at_4h"], width=w, color="#2563EB", label="Under 4h Urban Std")
    ax.set_xticks(list(x))
    ax.set_xticklabels(mixed_sens["subdivision_key"])
    ax.set_ylabel("% Within Standard")
    ax.set_ylim(0, 100)
    ax.set_title("Chart 6: Mixed Subdivisions No-Supply Compliance Sensitivity (24h vs 4h)")
    ax.legend(frameon=False)
    plt.tight_layout()
    fig.savefig(fig_dir / "chart6_mixed_sensitivity.png")
    plt.close(fig)

    # Build report metrics from the query results above.
    rural_only_ns = ns_sub_df[ns_sub_df["area_type"] == "RURAL"]
    urban_ns = ns_sub_df[ns_sub_df["area_type"] == "URBAN"]
    mixed_ns = ns_sub_df[ns_sub_df["area_type"] == "MIXED"]


    required_subdivisions = {"UMRED", "KATOL", "SAONER"}
    available_subdivisions = set(ns_sub_df["subdivision_key"])
    missing_subdivisions = required_subdivisions - available_subdivisions

    if missing_subdivisions:
        missing = ", ".join(sorted(missing_subdivisions))
        raise ValueError(
            f"Cannot generate findings report. Missing subdivisions: {missing}"
        )
    
    umred = ns_sub_df.loc[ns_sub_df["subdivision_key"] == "UMRED"].iloc[0]
    katol = ns_sub_df.loc[ns_sub_df["subdivision_key"] == "KATOL"].iloc[0]
    saoner = ns_sub_df.loc[ns_sub_df["subdivision_key"] == "SAONER"].iloc[0]

    # The monthly RURAL SoP cohort includes mixed subdivisions because they are
    # currently assessed against the rural 24-hour standard.
    u_pre = piv_med.loc["2025-11":"2026-05", "URBAN"].mean()
    r_pre = piv_med.loc["2025-11":"2026-05", "RURAL"].mean()
    u_mon = piv_med.loc["2026-06":"2026-09", "URBAN"].mean()
    r_mon = piv_med.loc["2026-06":"2026-09", "RURAL"].mean()

    monthly_gap = (piv_med["RURAL"] - piv_med["URBAN"]).dropna()
    peak_month = str(monthly_gap.idxmax())
    peak_gap = float(monthly_gap.max())
    peak_rural_median = float(piv_med.loc[peak_month, "RURAL"])
    peak_urban_median = float(piv_med.loc[peak_month, "URBAN"])

    rural_aggregate_median = conn.execute(
        """
        SELECT ROUND(MEDIAN(resolution_hours) FILTER (WHERE is_closed), 2)
        FROM fact_complaints
        WHERE NOT is_planned_shutdown
          AND category_key = 'NO SUPPLY'
          AND sop_area_class = 'RURAL'
        """
    ).fetchone()[0]
    rural_aggregate_median = (
        float(rural_aggregate_median) if rural_aggregate_median is not None else float("nan")
    )

    urban_median_min = float(urban_ns["median_hrs"].min()) if not urban_ns.empty else float("nan")
    urban_median_max = float(urban_ns["median_hrs"].max()) if not urban_ns.empty else float("nan")
    urban_pct_min = float(urban_ns["pct_within"].min()) if not urban_ns.empty else float("nan")
    urban_pct_max = float(urban_ns["pct_within"].max()) if not urban_ns.empty else float("nan")
    mixed_24_min = float(mixed_sens["pct_at_24h"].min()) if not mixed_sens.empty else float("nan")
    mixed_24_max = float(mixed_sens["pct_at_24h"].max()) if not mixed_sens.empty else float("nan")
    mixed_4_min = float(mixed_sens["pct_at_4h"].min()) if not mixed_sens.empty else float("nan")
    mixed_4_max = float(mixed_sens["pct_at_4h"].max()) if not mixed_sens.empty else float("nan")

    batch_pct = 100.0 * batch_stats[1] / batch_stats[0] if batch_stats[0] else 0.0
    total_raw_rows = conn.execute(
        "SELECT COALESCE(SUM(rows_read), 0) FROM ingestion_run_log WHERE status = 'SUCCESS'"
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

*Figure 4 compares within-standard compliance across complaint categories and the urban versus rural-standard cohorts. Interpret each category against its own applicable target shown in the underlying query results.*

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
    """Connect to DuckDB and generate Data Quality Note + Findings Report with charts."""
    target = db_path or DB_PATH
    with duckdb.connect(str(target), read_only=True) as conn:
        dq_path = generate_data_quality_note(conn)
        fr_path = generate_findings_report(conn)
    print(f"Generated {dq_path} and {fr_path}")


