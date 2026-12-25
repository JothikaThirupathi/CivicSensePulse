
# CivicPulse — Monthly Data Quality Note (Nov 2025 – Oct 2026)

- **Total rows read:** 36,518
- **Total valid in-scope dockets loaded:** 30,475
- **Total rows set aside (rejected / out-of-scope / deduplicated):** 6,043
- **Accounting reconciliation (`read == loaded + rejected`):** PASS
- **PII check:** `CONSUMER_NAME` and `CONTACT` are stripped on read and absent from all tables and examples.

## 1. Per-File Ingestion Audit

This table shows one record per monthly source file from the latest rebuild (November 2025 to October 2026). The row counts are unchanged from the previous audit, but processing durations were refreshed during the rebuild. The table replaces the previous audit rather than appending another set of records.

| file_name | rows_read | rows_loaded | rows_rejected | duration_sec | status |
| --- | ---: | ---: | ---: | ---: | --- |
| VUVL_dockets_2025_11.csv | 2356 | 1882 | 474 | 0.1569 | SUCCESS |
| VUVL_dockets_2025_12.csv | 2198 | 1756 | 442 | 0.1118 | SUCCESS |
| VUVL_dockets_2026_01.csv | 2381 | 1913 | 468 | 0.1091 | SUCCESS |
| VUVL_dockets_2026_02.csv | 2204 | 1788 | 416 | 0.1061 | SUCCESS |
| VUVL_dockets_2026_03.csv | 2338 | 1895 | 443 | 0.1094 | SUCCESS |
| VUVL_dockets_2026_04.csv | 2185 | 1811 | 374 | 0.1003 | SUCCESS |
| VUVL_dockets_2026_05.csv | 2680 | 2182 | 498 | 0.1593 | SUCCESS |
| VUVL_dockets_2026_06.csv | 3808 | 3228 | 580 | 0.1965 | SUCCESS |
| VUVL_dockets_2026_07.csv | 5607 | 4933 | 674 | 0.2466 | SUCCESS |
| VUVL_dockets_2026_08.csv | 4781 | 4106 | 675 | 0.2096 | SUCCESS |
| VUVL_dockets_2026_09.csv | 3755 | 3176 | 579 | 0.2352 | SUCCESS |
| VUVL_dockets_2026_10.csv | 2225 | 1805 | 420 | 0.1241 | SUCCESS |

## 2. Rows Set Aside by Reason Code

| Reason Code | Count | Definition |
|---|---:|---|
| `ERR_OUT_OF_SCOPE_NATURE` | 4,853 | Record is BILLING or NEW CONNECTION, excluded from Phase 1 scope per BRD 5.2. |
| `ERR_DUPLICATE_DOCKET` | 806 | Duplicate DOCKET_NO already staged (e.g., complaint logged via multiple channels). |
| `ERR_CLOSED_BEFORE_LOGGED` | 265 | CLOSED_AT timestamp precedes LOGGED_AT timestamp (negative duration). |
| `ERR_TEST_RECORD` | 119 | Record is flagged as TEST in NATURE and is not a consumer complaint. |

## 3. Representative Non-PII Examples

| reason_code | source_file | row_num | docket_no | nature_raw | subdivision_raw | status_raw | reason_detail |
|---|---|---:|---|---|---|---|---|
| ERR_CLOSED_BEFORE_LOGGED | VUVL_dockets_2025_11.csv | 134 | VU103487 | No Supply | SADAR | CLOSED | CLOSED_AT (2025-11-05 03:12:00) precedes LOGGED_AT (2025-11-05 11:12:00). |
| ERR_DUPLICATE_DOCKET | VUVL_dockets_2025_11.csv | 186 | VU103123 | No Supply - Area | UMRED | CLOSED | Duplicate DOCKET_NO VU103123 (already staged). |
| ERR_OUT_OF_SCOPE_NATURE | VUVL_dockets_2025_11.csv | 7 | VU103880 | BILLING | TRIMURTI NAGAR | CLOSED | Out-of-scope category BILLING excluded per BRD 5.2. |
| ERR_TEST_RECORD | VUVL_dockets_2025_11.csv | 185 | VU101279 | TEST | HINGNA | CLOSED | Row marked as TEST in NATURE. |
