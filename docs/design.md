# CivicPulse Phase 1 — Technical Design Document

**Client:** Vidarbha Urja Vitaran Limited (VUVL), Nagpur  
**Document Version:** 1.0  
**Scope:** Data Foundation, Validation, Authoritative Measures, and Service Analytics (Nov 2025 – Oct 2026)

---

## 1. Architecture Overview

CivicPulse follows a **DuckDB-over-Parquet** lakehouse pattern built with Python 3.11+, pandas, and Pandera:
1. **Raw Zone (`data/raw/`):** Unmodified monthly CSV files and `VUVL_dockets_targets.csv` (gitignored; contains PII).
2. **Ingestion & Validation (`src/ingestion.py`, `src/validation.py`):** Strips `CONSUMER_NAME` and `CONTACT` immediately on read, applies documented deterministic corrections (multi-format date parsing, UTC→IST offset for August 2026, canonical category/subdivision mapping), enforces Pandera + business-rule checks, and routes rows into `stg_dockets` or `rejected_dockets` while logging every attempt in `ingestion_run_log`.
3. **Analytical Warehouse (`sql/` -> Parquet + DuckDB):** Documented SQL scripts build `dim_category`, `dim_subdivision`, `dim_calendar`, `fact_complaints`, `fact_feeder_events`, and `daily_complaints`, materialized as Parquet files in `data/parquet/` and exposed as tables/views in `data/duckdb/civicpulse.duckdb`.
4. **Presentation & Reporting (`src/measures.py`, `src/reports.py`, `app/dashboard.py`):** Single authoritative measure definitions power the Streamlit dashboard, regulatory monthly SoP statement, weekly docket position report, and management findings report.

---

## 2. Tables

All analytical and operational tables stored in DuckDB (backed by Parquet exports in `data/parquet/`):

- **Raw / Staged Table (`stg_dockets`)**
  - `docket_no` (`VARCHAR`, PK): Unique normalized complaint docket reference.
  - `logged_at` (`TIMESTAMP`): Complaint logged timestamp in IST (UTC+05:30).
  - `closed_at` (`TIMESTAMP`, nullable): Complaint closure timestamp in IST (NULL when open/in progress).
  - `logged_date` (`DATE`): Calendar date of `logged_at` (determines reporting month per BRD Rule 1).
  - `logged_month` (`VARCHAR`): `YYYY-MM` month string derived from `logged_at`.
  - `nature_raw` (`VARCHAR`): Original `NATURE` text as received.
  - `nature_canonical` (`VARCHAR`): Canonical complaint category (`NO SUPPLY`, `LINE SNAPPED`, `TRANSFORMER`, `VOLTAGE`, `METER`, `STREET LIGHT`).
  - `subdivision_raw` (`VARCHAR`): Original `SUBDIVISION` text as received.
  - `subdivision_canonical` (`VARCHAR`): Canonical subdivision name or `UNALLOCATED`.
  - `status` (`VARCHAR`): Normalized status (`CLOSED`, `OPEN`, `IN PROGRESS`).
  - `mode` (`VARCHAR`): Intake channel (`APP`, `MISSED CALL`, `CALL CENTRE`, `SUBDIVISION`).
  - `feeder_code` (`VARCHAR`, nullable): 11 kV feeder identifier (e.g., `F-HIN-04`).
  - `cons_cat` (`VARCHAR`): Consumer category (`RES`, `COM`, `AG`, `IND`, `UNKNOWN`).
  - `is_planned_shutdown` (`BOOLEAN`): True if logged during a client-supplied planned feeder shutdown window.
  - `tz_adjusted` (`BOOLEAN`): True if +05:30 IST correction was applied (August 2026 export).
  - `source_file` (`VARCHAR`): Source monthly CSV filename.
  - `ingested_at` (`TIMESTAMP`): UTC timestamp of ingestion batch.

- **Rejects Table (`rejected_dockets`)**
  - `reject_id` (`VARCHAR`, PK): Deterministic surrogate key (`source_file` + `row_num`).
  - `source_file` (`VARCHAR`): Source monthly CSV filename.
  - `row_num` (`INTEGER`): 1-based data row index in the source file.
  - `docket_no` (`VARCHAR`, nullable): Raw `DOCKET_NO` (no PII stored).
  - `logged_at_raw` (`VARCHAR`, nullable): Raw `LOGGED_AT` string.
  - `closed_at_raw` (`VARCHAR`, nullable): Raw `CLOSED_AT` string.
  - `nature_raw` (`VARCHAR`, nullable): Raw `NATURE` string.
  - `subdivision_raw` (`VARCHAR`, nullable): Raw `SUBDIVISION` string.
  - `status_raw` (`VARCHAR`, nullable): Raw `STATUS` string.
  - `mode_raw` (`VARCHAR`, nullable): Raw `MODE` string.
  - `feeder_raw` (`VARCHAR`, nullable): Raw `FEEDER` string.
  - `cons_cat_raw` (`VARCHAR`, nullable): Raw `CONS_CAT` string.
  - `reason_code` (`VARCHAR`): Standardized validation reason code.
  - `reason_detail` (`VARCHAR`): Human-readable explanation of failure.
  - `rejected_at` (`TIMESTAMP`): Timestamp when row was set aside.

- **Run Log Table (`ingestion_run_log`)**
  - `run_id` (`VARCHAR`, PK): Unique run identifier (UUID).
  - `file_name` (`VARCHAR`): Name of the loaded CSV file.
  - `file_hash` (`VARCHAR`): SHA-256 checksum of the raw file for idempotency.
  - `started_at` (`TIMESTAMP`): Ingestion start timestamp.
  - `finished_at` (`TIMESTAMP`): Ingestion completion timestamp.
  - `duration_sec` (`DOUBLE`): Elapsed execution time in seconds.
  - `rows_read` (`INTEGER`): Total data rows read from CSV.
  - `rows_loaded` (`INTEGER`): Rows accepted into `stg_dockets`.
  - `rows_rejected` (`INTEGER`): Rows set aside into `rejected_dockets`.
  - `status` (`VARCHAR`): `SUCCESS`, `SKIPPED_DUPLICATE`, or `FAILED`.

- **Dimension Table (`dim_category`)**
  - `category_key` (`VARCHAR`, PK): Canonical `NATURE` name (`NO SUPPLY`, `LINE SNAPPED`, `TRANSFORMER`, `VOLTAGE`, `METER`, `STREET LIGHT`).
  - `urban_target_hours` (`INTEGER`): Regulator SoP restoration limit (hours) for urban areas.
  - `rural_target_hours` (`INTEGER`): Regulator SoP restoration limit (hours) for rural areas.
  - `is_feeder_groupable` (`BOOLEAN`): True for `NO SUPPLY` (eligible for feeder event clustering).
  - `in_scope` (`BOOLEAN`): True for all Phase 1 in-scope categories.

- **Dimension Table (`dim_subdivision`)**
  - `subdivision_key` (`VARCHAR`, PK): Canonical subdivision name (14 VUVL subdivisions + `UNALLOCATED`).
  - `area_type` (`VARCHAR`): Observed classification (`URBAN`, `RURAL`, `MIXED`, `UNALLOCATED`).
  - `sop_area_class` (`VARCHAR`): SoP standard tier applied (`URBAN` or `RURAL`).
  - `is_allocated` (`BOOLEAN`): False only for `UNALLOCATED`.

- **Dimension Table (`dim_calendar`)**
  - `calendar_date` (`DATE`, PK): Every calendar day covering the full docket span (`2025-11-01` to `2026-10-31` and closure dates).
  - `year` (`INTEGER`): Calendar year.
  - `month_num` (`INTEGER`): Month number (1–12).
  - `year_month` (`VARCHAR`): `YYYY-MM` label.
  - `week_ending_sunday` (`DATE`): Week-ending Sunday date for weekly Monday review alignment.
  - `day_of_week` (`INTEGER`): ISO weekday (1=Monday .. 7=Sunday).
  - `day_name` (`VARCHAR`): Short weekday name (`Mon`..`Sun`).
  - `is_monsoon` (`BOOLEAN`): True for June–September (`month_num BETWEEN 6 AND 9`).

- **Fact Table (`fact_complaints`)**
  - `docket_no` (`VARCHAR`, PK): Unique valid in-scope complaint docket.
  - `logged_at` (`TIMESTAMP`): Complaint logged timestamp (IST).
  - `closed_at` (`TIMESTAMP`, nullable): Complaint closure timestamp (IST).
  - `logged_date` (`DATE`, FK -> `dim_calendar`): Date logged.
  - `closed_date` (`DATE`, nullable): Date closed.
  - `logged_month` (`VARCHAR`): `YYYY-MM` of `logged_at`.
  - `category_key` (`VARCHAR`, FK -> `dim_category`): Canonical complaint category.
  - `subdivision_key` (`VARCHAR`, FK -> `dim_subdivision`): Canonical subdivision.
  - `area_type` (`VARCHAR`): `URBAN`, `RURAL`, `MIXED`, or `UNALLOCATED`.
  - `sop_area_class` (`VARCHAR`): `URBAN` or `RURAL`.
  - `status` (`VARCHAR`): `CLOSED`, `OPEN`, or `IN PROGRESS`.
  - `mode` (`VARCHAR`): Intake mode.
  - `feeder_code` (`VARCHAR`, nullable): 11 kV feeder code.
  - `cons_cat` (`VARCHAR`): Consumer category (`RES`, `COM`, `AG`, `IND`, `UNKNOWN`).
  - `feeder_event_id` (`VARCHAR`, nullable): Linked event ID from `fact_feeder_events` (for `NO SUPPLY` dockets with a feeder code).
  - `is_planned_shutdown` (`BOOLEAN`): True if excluded due to planned feeder shutdown.
  - `target_hours` (`INTEGER`): Applicable SoP target hours from `dim_category` based on `sop_area_class`.
  - `resolution_hours` (`DOUBLE`, nullable): `(closed_at - logged_at)` in hours for closed dockets.
  - `is_closed` (`BOOLEAN`): True when `status = 'CLOSED'`.
  - `is_within_sop` (`BOOLEAN`, nullable): True if closed and `resolution_hours <= target_hours`; False if closed late; NULL if pending.
  - `sop_outcome` (`VARCHAR`): `'WITHIN_STD'`, `'LATE'`, or `'PENDING'` (excluding planned shutdowns).

- **Fact Table (`fact_feeder_events`)**
  - `feeder_event_id` (`VARCHAR`, PK): Deterministic event ID (`<FEEDER>_<SEQ>`).
  - `feeder_code` (`VARCHAR`): 11 kV feeder code.
  - `subdivision_key` (`VARCHAR`): Primary canonical subdivision of the event's dockets.
  - `sop_area_class` (`VARCHAR`): `URBAN` or `RURAL`.
  - `event_start_at` (`TIMESTAMP`): `MIN(logged_at)` of constituent `NO SUPPLY` dockets.
  - `event_end_at` (`TIMESTAMP`, nullable): 75th-percentile / majority closure timestamp when at least 50% of dockets are closed (Open Point 3: median/majority closure time).
  - `event_date` (`DATE`): Calendar date of `event_start_at`.
  - `docket_count` (`INTEGER`): Number of `NO SUPPLY` dockets grouped into this event (same feeder, <=30 min gap between consecutive dockets).
  - `closed_docket_count` (`INTEGER`): Constituent dockets with status `CLOSED`.
  - `event_resolution_hours` (`DOUBLE`, nullable): Hours from `event_start_at` to `event_end_at`.
  - `target_hours` (`INTEGER`): Applicable `NO SUPPLY` SoP target hours.
  - `is_within_sop` (`BOOLEAN`, nullable): Whether `event_resolution_hours <= target_hours`.

- **Daily Aggregation Table (`daily_complaints`)**
  - `calendar_date` (`DATE`, PK part 1): Reporting date.
  - `category_key` (`VARCHAR`, PK part 2): Canonical complaint category.
  - `subdivision_key` (`VARCHAR`, PK part 3): Canonical subdivision.
  - `area_type` (`VARCHAR`): `URBAN`, `RURAL`, `MIXED`, or `UNALLOCATED`.
  - `sop_area_class` (`VARCHAR`): `URBAN` or `RURAL`.
  - `opened_count` (`INTEGER`): In-scope non-shutdown dockets logged on `calendar_date`.
  - `closed_count` (`INTEGER`): In-scope non-shutdown dockets closed on `calendar_date`.
  - `open_eod_count` (`INTEGER`): Dockets logged on or before `calendar_date` and still open at end of `calendar_date` (`23:59:59`).
  - `open_eod_beyond_sop` (`INTEGER`): Open EOD dockets whose elapsed age at EOD already exceeds `target_hours`.
  - `avg_open_age_hours` (`DOUBLE`, nullable): Mean age (in hours) of dockets open at EOD.
  - `closed_within_sop_count` (`INTEGER`): Dockets logged on `calendar_date` that closed within SoP.
  - `closed_late_count` (`INTEGER`): Dockets logged on `calendar_date` that closed late.
  - `pending_count` (`INTEGER`): Dockets logged on `calendar_date` currently pending.

---

## 3. Row-Check Reason Codes

Every row read from a raw CSV is either loaded into `stg_dockets` or set aside into `rejected_dockets` with one of the following reason codes (`rows_read = rows_loaded + rows_rejected`):

| Reason Code | One-line Meaning |
|---|---|
| `ERR_SCHEMA` | CSV row is missing required columns or fails structural parsing. |
| `ERR_NULL_REQUIRED` | Required field (`DOCKET_NO`, `LOGGED_AT`, `NATURE`, `STATUS`, or `MODE`) is blank. |
| `ERR_INVALID_TIMESTAMP` | `LOGGED_AT` or non-blank `CLOSED_AT` cannot be parsed to a valid timestamp. |
| `ERR_TEST_RECORD` | Record is flagged as `TEST` in `NATURE` and is not a consumer complaint. |
| `ERR_OUT_OF_SCOPE_NATURE` | Record is `BILLING` or `NEW CONNECTION`, excluded from Phase 1 scope per BRD 5.2. |
| `ERR_UNKNOWN_CATEGORY` | `NATURE` value does not map to any canonical complaint category. |
| `ERR_UNKNOWN_SUBDIVISION` | Non-blank `SUBDIVISION` value does not match any of the 14 VUVL subdivisions. |
| `ERR_INVALID_STATUS` | `STATUS` is unrecognized or inconsistent with `CLOSED_AT` presence/absence. |
| `ERR_CLOSED_BEFORE_LOGGED` | `CLOSED_AT` timestamp precedes `LOGGED_AT` timestamp (negative duration). |
| `ERR_DUPLICATE_DOCKET` | Duplicate `DOCKET_NO` already staged (e.g., complaint logged via multiple channels). |

---

## 4. Authoritative Measures (BRD 7.4 & Section 9)

All measures are computed in one place (`src/measures.py` / SQL definitions) from `fact_complaints` (excluding `is_planned_shutdown = TRUE`):
1. **Complaint Volume (`received_count`):** Count of unique valid in-scope dockets logged in the period (`logged_at` determines month per BRD Rule 1).
2. **Median Time to Close (`median_resolution_hours`):** `MEDIAN(resolution_hours)` across closed dockets (`status = 'CLOSED'`), in hours.
3. **90th Percentile Time to Close (`p90_resolution_hours`):** `QUANTILE_CONT(resolution_hours, 0.90)` across closed dockets, in hours.
4. **Open Backlog (`open_backlog` / `open_eod_count`):** Count of dockets logged on or before the reference end-date that remain unclosed (`closed_at IS NULL OR closed_at > ref_end`).
5. **Percentage Closed Within Standard (`pct_within_sop`):** Following VUVL's official `STANDARDS OF PERFORMANCE: MONTHLY STATEMENT` (`VUVL_report_formats.pdf`, page 2), `100.0 * within_std_count / received_count` (where `received_count = within_std + late + pending`). Displayed to 1 decimal place on the dashboard and 2 decimal places on the regulatory statement (BRD Rule 8).
6. **Feeder Event Measures (`event_count`, `event_median_hours`, `event_p90_hours`, `event_pct_within_sop`):** Computed identically at the grain of `fact_feeder_events` (same feeder, `NO SUPPLY`, consecutive `logged_at` gap <= 30 minutes).

---

## 5. Privacy & Reproducibility Controls

- `CONSUMER_NAME` and `CONTACT` are dropped immediately upon reading each CSV in Python; they never enter `stg_dockets`, `rejected_dockets`, Parquet files, DuckDB, logs, dashboards, or reports.
- Raw CSVs remain unmodified in `data/raw/` and are excluded from Git via `.gitignore`.
- `python -m src.pipeline rebuild` wipes generated Parquet/DuckDB artifacts and deterministically rebuilds all tables and exports from `data/raw/`.
