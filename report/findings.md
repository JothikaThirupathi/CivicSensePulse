# CivicPulse Phase 1 — Management Findings Report

**To:** Prakash Deshmukh, Chief Engineer (Consumer Services), Vidarbha Urja Vitaran Limited (VUVL)  
**From:** LogicVeda Data Science & Analytics Team  
**Period Covered:** November 2025 – October 2026 (12 monthly docket exports; 36,518 raw rows read; 30,475 valid in-scope dockets represented in the report)

---

## Executive Answer to Your Question

> **Are rural consumers waiting longer than the standard allows, in which subdivisions, and is the gap with urban consumers widening?**

**The results are mixed at the aggregate level, but several rural-standard subdivisions show substantial delays.** The aggregate rural-standard cohort has a median restoration time of **15.6 hours** against the 24-hour target. This aggregate does not mean every rural docket is late: the subdivision results identify **Umred, Katol and Saoner** as priority areas. The average rural-standard versus urban median gap changes from **9.2 hours** in November 2025–May 2026 to **13.6 hours** in June–September 2026. The largest monthly gap in the available series is **18.1 hours** in **2026-07**.

- **Umred:** Median **22.93h**, P90 **37.70h**, **49.8%** within 24h, with **832** late dockets.
- **Katol:** Median **19.83h**, P90 **39.23h**, **60.4%** within 24h, with **532** late dockets.
- **Saoner:** Median **13.99h**, P90 **43.42h**, **72.5%** within 24h, with **262** late dockets.
- **Urban comparison:** Urban subdivision medians range from **2.9h to 5.1h**. Their 4-hour compliance rates range from **39.5% to 53.5%**.
- **Mixed subdivisions:** Under the 24-hour rural standard, measured compliance ranges from **67.7% to 74.5%**. Under the 4-hour urban sensitivity scenario, it ranges from **7.7% to 24.4%**. This is a sensitivity analysis, not a claim that reclassification has been approved.

---

## Supporting Evidence (6 Charts)

### 1. Overall & Subdivision-Level SoP Compliance

| area_type | sop_area_class | target_hours | volume | closed_count | open_backlog | within_std | late | pending | median_hrs | p90_hrs | pct_within |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| URBAN | URBAN | 240 | 16389 | 14921.0 | 1468.0 | 9558.0 | 5363.0 | 1468.0 | 5.32 | 42.52 | 58.3 |
| RURAL | RURAL | 360 | 6349 | 5844.0 | 505.0 | 3777.0 | 2067.0 | 505.0 | 22.6 | 140.13 | 59.5 |
| MIXED | RURAL | 360 | 6502 | 6010.0 | 492.0 | 4528.0 | 1482.0 | 492.0 | 16.08 | 87.97 | 69.6 |
| UNALLOCATED | RURAL | 360 | 1235 | 1130.0 | 105.0 | 967.0 | 163.0 | 105.0 | 9.86 | 58.44 | 78.3 |

![Chart 1: No-Supply SoP Compliance by Subdivision](figures/chart1_subdivision_sop_compliance.png)

*Figure 1 compares `NO SUPPLY` compliance across subdivisions using the currently assigned 4-hour urban and 24-hour rural standards. The table reports volume, within-standard, late and pending counts alongside closure-time summaries.*

### 2. Restoration Time Distribution (Median and 90th Percentile)

![Chart 2: No-Supply Median and P90 Restoration Time](figures/chart2_restoration_time_distribution.png)

*Figure 2 compares median and P90 restoration hours with the applicable urban and rural limits. The P90 highlights the slower-restoration tail that is not visible from the median alone.*

### 3. Is the Urban–Rural Gap Widening?

![Chart 3: Monthly Urban vs Rural Gap](figures/chart3_monthly_urban_rural_gap.png)

*Figure 3 tracks monthly `NO SUPPLY` medians and within-standard percentages. The rural-standard series includes subdivisions classified as `RURAL` or `MIXED` under the current `sop_area_class` mapping; it should therefore be interpreted as a rural-standard cohort, not rural-only consumers. The largest observed monthly median gap is **18.1 hours** in **2026-07** (rural-standard median **21.2h** versus urban median **3.1h**).*

### 4. Performance Across All Complaint Categories

![Chart 4: Category-wise SoP Compliance](figures/chart4_category_compliance.png)

*Figure 4 compares within-standard compliance across complaint categories and the urban versus rural-standard cohorts. Interpret each category against its own applicable target.*

### 5. Monsoon Surge, Open Backlog & Feeder Event Perspective

![Chart 5: Daily Complaint Intake and Backlog](figures/chart5_daily_backlog_trend.png)

| sop_area_class | event_count | linked_dockets | event_median_hrs | event_pct_within |
| --- | --- | --- | --- | --- |
| RURAL | 2845 | 5139.0 | 11.96 | 65.1 |
| URBAN | 4925 | 5107.0 | 3.1 | 52.0 |

*Figure 5 shows daily complaint intake and end-of-day backlog. The accompanying event table summarizes feeder events represented in `fact_feeder_events`; event-level results cover records with sufficient feeder information to form those events and should not be treated as a complete count of all network outages.*

### 6. Mixed Subdivision Classification Sensitivity

![Chart 6: Mixed Subdivision Sensitivity](figures/chart6_mixed_sensitivity.png)

*Figure 6 compares measured `NO SUPPLY` compliance for mixed subdivisions under the 24-hour rural and 4-hour urban thresholds. The urban-threshold values are a sensitivity scenario to support the unresolved classification decision; they are not a confirmed regulatory reclassification.*

---

## Limits of This Evidence

1. **Clerk shift-end batch closing (BRD Open Point 1):** **9.4%** (2,635 of 27,905) of closed dockets carry exact shift-change timestamps (`00:00`, `08:00`, `16:00`). These timestamps may indicate administrative batch closing and can distort recorded restoration duration, particularly against the 4-hour urban threshold. The timestamp pattern alone does not prove the exact amount of administrative lag.
2. **Feeder-event coverage (BRD Open Point 2):** The event-level table is based on dockets that can be grouped using feeder information. Missing feeder codes mean these event metrics should be interpreted as partial coverage, not a complete outage census.
3. **Planned shutdowns:** Planned-shutdown exclusions depend on the availability and completeness of the client's shutdown reference list. The current report excludes records flagged as planned shutdown in the data; confirm the reference list with the client before treating the exclusion as complete.

---

## Three Management Recommendations

1. **Prioritize rural-standard restoration improvement in Umred, Katol and Saoner:** Review the high P90 values and late-docket volumes in these subdivisions. Plan pre-monsoon staffing, escalation coverage and availability of line-snapped and transformer spares, then monitor monthly median, P90 and within-24-hour compliance.
2. **Improve field closure timestamps and feeder capture:** Move closure recording closer to the actual field restoration time through a mobile or IVR workflow, and strengthen mandatory feeder identification for `NO SUPPLY` dockets. Track the batch-timestamp share and feeder-event coverage after implementation.
3. **Resolve mixed-subdivision classification with the client and regulator:** Confirm the appropriate urban/rural classification at feeder level for Butibori, Hingna and Kamptee before using the sensitivity results for regulatory reporting. Until confirmed, present the 4-hour figures as scenarios only.
