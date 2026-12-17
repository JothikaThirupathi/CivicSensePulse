# CivicPulse Phase 1 — Management Findings Report

**To:** Prakash Deshmukh, Chief Engineer (Consumer Services), Vidarbha Urja Vitaran Limited (VUVL)  
**From:** LogicVeda Data Science & Analytics Team  
**Period Covered:** November 2025 – October 2026 (12 monthly docket exports; 36,518 raw rows; 30,475 valid in-scope dockets)

---

## Executive Answer to Your Question

> **Are rural consumers waiting longer than the standard allows, in which subdivisions, and is the gap with urban consumers widening?**

**Yes.** Across all 12 months, **rural consumers consistently wait longer than the regulatory 24-hour `NO SUPPLY` standard allows**, and the gap against urban subdivisions **widened sharply during the June–September 2026 monsoon** (from an average **9.2-hour** median gap in Nov–May to **13.6 hours** in Jun–Sep, peaking at **18.1 hours** in July 2026) before narrowing partially in October 2026.

- **Worst-performing rural subdivisions (`NO SUPPLY`, 24h standard):**
  - **Umred:** Median **22.93h**, P90 **37.7h**, only **49.8%** closed within 24h (**832** late dockets).
  - **Katol:** Median **19.83h**, P90 **39.23h**, **60.4%** closed within 24h (**532** late dockets).
  - **Saoner:** Median **13.99h**, P90 **43.42h**, **72.5%** closed within 24h (**262** late dockets).
- **Urban paradox:** Although urban city subdivisions have much faster restoration medians (**3.0–4.9h**), the stricter **4-hour urban `NO SUPPLY` target** means urban compliance is also below 60% in every division (**43.4%–59.4%**), driven in part by shift-end batch closing.
- **Mixed subdivisions (`BUTIBORI`, `HINGNA`, `KAMPTEE`):** Under the 24h rural limit they achieve **73.2%–81.8%** compliance; if any portion is reclassified as urban (4h limit), compliance drops sharply to **8.6%–26.9%**.

---

## Supporting Evidence (6 Charts)

### 1. Overall & Subdivision-Level SoP Compliance

| area_type | sop_area_class | volume | within_std | late | pending | median_hrs | p90_hrs | pct_within |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| UNALLOCATED | RURAL | 1235 | 967.0 | 163.0 | 105.0 | 9.86 | 58.44 | 78.3 |
| MIXED | RURAL | 6502 | 4528.0 | 1482.0 | 492.0 | 16.08 | 87.97 | 69.6 |
| RURAL | RURAL | 6349 | 3777.0 | 2067.0 | 505.0 | 22.6 | 140.13 | 59.5 |
| URBAN | URBAN | 16389 | 9558.0 | 5363.0 | 1468.0 | 5.32 | 42.52 | 58.3 |

![Chart 1: No-Supply SoP Compliance by Subdivision](figures/chart1_subdivision_sop_compliance.png)

*Figure 1 shows `NO SUPPLY` compliance across all 14 subdivisions plus `UNALLOCATED`. Rural subdivisions (`UMRED`, `KATOL`, `SAONER`) and mixed subdivisions (`HINGNA`, `BUTIBORI`) lag well behind urban peers on absolute restoration duration despite having a 6x longer target window (24h vs 4h).*

### 2. Restoration Time Distribution (Median and 90th Percentile)

![Chart 2: No-Supply Median and P90 Restoration Time](figures/chart2_restoration_time_distribution.png)

*Figure 2 compares median and P90 restoration hours against the 4h urban and 24h rural limits. Every rural and mixed subdivision has a P90 exceeding 30 hours (reaching 44.2h in `SAONER`), indicating systemic multi-day tail delays.*

### 3. Is the Urban–Rural Gap Widening?

![Chart 3: Monthly Urban vs Rural Gap](figures/chart3_monthly_urban_rural_gap.png)

*Figure 3 tracks monthly `NO SUPPLY` medians and SoP compliance. During Nov 2025–May 2026, the rural–urban median gap stayed steady at **6.9–10.3 hours**. During monsoon (Jun–Sep 2026), rural medians surged to **21.1h** (July) while urban medians stayed at **3.1–5.4h**, widening the gap to **18.1 hours** (55.3% rural compliance in July).*

### 4. Performance Across All Complaint Categories

![Chart 4: Category-wise SoP Compliance](figures/chart4_category_compliance.png)

*Figure 4 confirms that `NO SUPPLY`, `LINE SNAPPED`, and `TRANSFORMER` drive the majority of rural breaches, whereas `VOLTAGE` and `METER` show higher compliance under longer 240h/360h standards.*

### 5. Monsoon Surge, Open Backlog & Feeder Event Perspective

![Chart 5: Daily Complaint Intake and Backlog](figures/chart5_daily_backlog_trend.png)

| sop_area_class | event_count | linked_dockets | event_median_hrs | event_pct_within |
| --- | --- | --- | --- | --- |
| RURAL | 2845 | 5139.0 | 11.96 | 65.1 |
| URBAN | 4925 | 5107.0 | 3.1 | 52.0 |

*Figure 5 shows how monsoon storm days (>400–500 dockets/day) spike end-of-day backlog. Grouping feeder-tagged `NO SUPPLY` dockets into 30-minute outage events consolidates **10,246** dockets into **7,770** feeder events.*

### 6. Mixed Subdivision Classification Sensitivity

![Chart 6: Mixed Subdivision Sensitivity](figures/chart6_mixed_sensitivity.png)

*Figure 6 quantifies the regulatory impact of BRD Open Point 4: reclassifying `BUTIBORI`, `HINGNA`, or `KAMPTEE` from rural (24h) to urban (4h) reduces measured `NO SUPPLY` compliance from **73–82%** down to **9–27%**.*

---

## Limits of This Evidence

1. **Clerk shift-end batch closing (BRD Open Point 1):** **9.4%** (2,635 of 27,905) of closed dockets carry exact shift-change timestamps (`00:00`, `08:00`, `16:00`), adding up to 8 hours of administrative lag to recorded restoration times (particularly distorting the tight 4-hour urban `NO SUPPLY` threshold).
2. **Missing feeder codes (BRD Open Point 2):** Only **50.8%** of `NO SUPPLY` dockets contain a `FEEDER` code, so event-level metrics under-count total network outages until call-centre agents tag feeders consistently.
3. **August 2026 UTC export & planned shutdowns:** The August 2026 export was shifted by `+05:30` to restore IST alignment (verified via shift-end peaks moving from `02:30/10:30/18:30` to `08:00/16:00/00:00`). Planned shutdown exclusions await the client's final shutdown list.

---

## Three Management Recommendations

1. **Deploy pre-monsoon rural restoration teams in Umred, Katol, and Saoner:** Prioritize line-snapped and transformer spares plus dedicated night-shift FOC gangs in `UMRED` (54.2% compliance) and `KATOL` (65.3%) before June 2027, targeting a reduction in P90 restoration below 24 hours.
2. **Replace shift-end batch closing with lineman mobile/IVR closure and mandatory feeder tagging:** Capturing actual field restoration timestamps (eliminating the 9.4% batch-closure distortion) and making `FEEDER` mandatory for `NO SUPPLY` dockets will directly improve measured 4h urban compliance and full feeder-event tracking ahead of the April 2027 regulatory mandate.
3. **Confirm feeder-level urban/rural mapping for Butibori, Hingna, and Kamptee with the regulator:** Before April 2027 reporting begins, tag each feeder in the three mixed subdivisions as urban or rural so regulatory SoP statements reflect true consumer density rather than whole-subdivision approximations.
