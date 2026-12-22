\# CivicPulse Phase 1 — Week 3 Client Review Queries



\*\*Reporting period:\*\* November 2025 – October 2026  

\*\*Database:\*\* `data/duckdb/civicpulse.duckdb`  

\*\*Source table:\*\* `fact\_complaints`



Purpose: Reproduce three management figures from the Phase 1 findings report.



All queries exclude planned shutdowns. Restoration-time medians use closed dockets only. Compliance uses all received dockets, including pending dockets, as the denominator.



\## Review Figure 1 — Umred restoration performance



\*\*Reported result:\*\*

\- Median restoration time: 22.93 hours

\- P90 restoration time: 37.70 hours

\- Within 24-hour standard: 49.8%

\- Late dockets: 832



```sql

SELECT

&#x20;   subdivision\_key,

&#x20;   COUNT(\*) AS volume,

&#x20;   SUM(CASE WHEN sop\_outcome = 'WITHIN\_STD' THEN 1 ELSE 0 END) AS within\_std,

&#x20;   SUM(CASE WHEN sop\_outcome = 'LATE' THEN 1 ELSE 0 END) AS late,

&#x20;   SUM(CASE WHEN sop\_outcome = 'PENDING' THEN 1 ELSE 0 END) AS pending,

&#x20;   ROUND(MEDIAN(resolution\_hours) FILTER (WHERE is\_closed), 2) AS median\_hours,

&#x20;   ROUND(QUANTILE\_CONT(resolution\_hours, 0.90)

&#x20;       FILTER (WHERE is\_closed), 2) AS p90\_hours,

&#x20;   ROUND(

&#x20;       100.0 \* SUM(CASE WHEN sop\_outcome = 'WITHIN\_STD' THEN 1 ELSE 0 END)

&#x20;       / NULLIF(COUNT(\*), 0), 1

&#x20;   ) AS pct\_within

FROM fact\_complaints

WHERE NOT is\_planned\_shutdown

&#x20; AND category\_key = 'NO SUPPLY'

&#x20; AND subdivision\_key = 'UMRED'

GROUP BY subdivision\_key;

```



\## Review Figure 2 — Change in the urban–rural-standard median gap



\*\*Reported result:\*\*

\- November 2025–May 2026 average monthly gap: 9.2 hours

\- June–September 2026 average monthly gap: 13.6 hours



The calculation averages monthly medians, not pooled medians across each entire period. The rural-standard cohort includes subdivisions assigned the rural SoP class, including mixed subdivisions.



```sql

WITH monthly AS (

&#x20;   SELECT

&#x20;       logged\_month,

&#x20;       sop\_area\_class,

&#x20;       MEDIAN(resolution\_hours) FILTER (WHERE is\_closed) AS median\_hours

&#x20;   FROM fact\_complaints

&#x20;   WHERE NOT is\_planned\_shutdown

&#x20;     AND area\_type <> 'UNALLOCATED'

&#x20;     AND category\_key = 'NO SUPPLY'

&#x20;   GROUP BY logged\_month, sop\_area\_class

),

period\_gaps AS (

&#x20;   SELECT

&#x20;       CASE

&#x20;           WHEN logged\_month BETWEEN '2025-11' AND '2026-05'

&#x20;               THEN 'November 2025–May 2026'

&#x20;           WHEN logged\_month BETWEEN '2026-06' AND '2026-09'

&#x20;               THEN 'June–September 2026'

&#x20;       END AS period,

&#x20;       AVG(median\_hours) FILTER (

&#x20;           WHERE sop\_area\_class = 'RURAL'

&#x20;       ) AS rural\_standard\_avg\_monthly\_median,

&#x20;       AVG(median\_hours) FILTER (

&#x20;           WHERE sop\_area\_class = 'URBAN'

&#x20;       ) AS urban\_avg\_monthly\_median

&#x20;   FROM monthly

&#x20;   WHERE logged\_month BETWEEN '2025-11' AND '2026-09'

&#x20;   GROUP BY period

)

SELECT

&#x20;   period,

&#x20;   ROUND(rural\_standard\_avg\_monthly\_median, 2) AS rural\_standard\_hours,

&#x20;   ROUND(urban\_avg\_monthly\_median, 2) AS urban\_hours,

&#x20;   ROUND(

&#x20;       rural\_standard\_avg\_monthly\_median - urban\_avg\_monthly\_median, 2

&#x20;   ) AS median\_gap\_hours

FROM period\_gaps

ORDER BY period;

```



\## Review Figure 3 — Largest monthly urban–rural-standard gap



\*\*Reported result:\*\*

\- Month: July 2026

\- Rural-standard median: 21.2 hours

\- Urban median: 3.1 hours

\- Difference: 18.1 hours



```sql

WITH monthly AS (

&#x20;   SELECT

&#x20;      


## Execution verification record

**Verification date:** 22 December 2026  
**Database tested:** `data/duckdb/civicpulse.duckdb`  
**Execution result:** All three queries executed successfully.

| Review figure | Actual result | Status |
|---|---|---|
| Umred performance | Median 22.93h; P90 37.70h; 49.8% within; 832 late | Reproduced |
| Period gap | 9.23h and 13.61h | Reproduced |
| Largest monthly gap | July 2026; 21.17h rural-standard; 3.06h urban; 18.10h gap | Reproduced |

**Technical verification:** Complete.  
**Formal client agreement:** Still pending written confirmation or review minutes.  
**Client reviewer:** Not yet recorded.
