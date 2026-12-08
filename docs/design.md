
# CivicPulse Phase 1 – Database Design

## Purpose

This document defines the proposed DuckDB database schema and row-validation reason codes for CivicPulse Phase 1.

The database will support monthly data ingestion, validation, rejected-row tracking, feeder fault analysis and daily service analytics.

## Tables

### 1. Raw Table – `raw_dockets`

Stores all source records received from monthly files before validation.

Columns:
- raw_id – BIGINT PRIMARY KEY
- ingestion_run_id – VARCHAR
- source_file – VARCHAR
- source_row_number – INTEGER
- docket_id – VARCHAR
- event_id – VARCHAR
- feeder_id – VARCHAR
- consumer_id – VARCHAR
- area_id – VARCHAR
- fault_type – VARCHAR
- docket_type – VARCHAR
- reported_at – TIMESTAMP
- restored_at – TIMESTAMP
- loaded_at – TIMESTAMP
- raw_payload – JSON

### 2. Rejects Table – `rejects`

Stores records that fail validation. No rejected record should be silently deleted or corrected.

Columns:
- reject_id – BIGINT PRIMARY KEY
- ingestion_run_id – VARCHAR
- source_file – VARCHAR
- source_row_number – INTEGER
- raw_payload – JSON
- reason_code – VARCHAR
- reason_description – VARCHAR
- rejected_at – TIMESTAMP

### 3. Run Log Table – `run_log`

Tracks every monthly ingestion attempt and its outcome.

Columns:
- run_id – VARCHAR PRIMARY KEY
- source_file – VARCHAR
- started_at – TIMESTAMP
- completed_at – TIMESTAMP
- status – VARCHAR
- rows_read – BIGINT
- rows_loaded – BIGINT
- rows_rejected – BIGINT
- error_message – VARCHAR

### 4. Fact Table – `fact_fault_events`

Stores validated feeder fault events for analytical processing.

One feeder fault represents one event, even when multiple consumer dockets are associated with it.

Columns:
- fault_event_id – VARCHAR PRIMARY KEY
- feeder_id – VARCHAR
- date_key – INTEGER
- area_id – VARCHAR
- fault_type – VARCHAR
- reported_at – TIMESTAMP
- restored_at – TIMESTAMP
- restoration_minutes – DOUBLE
- affected_docket_count – INTEGER
- ingestion_run_id – VARCHAR
- is_planned_shutdown – BOOLEAN

Planned shutdowns must not be counted as unplanned feeder faults.

### 5. Dimension Tables

#### `dim_feeder`

Stores feeder-level descriptive information.

Columns:
- feeder_id – VARCHAR PRIMARY KEY
- feeder_name – VARCHAR
- area_id – VARCHAR
- area_type – VARCHAR
- created_at – TIMESTAMP

#### `dim_area`

Stores geographical and service-area information.

Columns:
- area_id – VARCHAR PRIMARY KEY
- area_name – VARCHAR
- area_type – VARCHAR

Area type identifies whether the area is Urban or Rural.

#### `dim_date`

Stores calendar information for time-based analysis.

Columns:
- date_key – INTEGER PRIMARY KEY
- full_date – DATE
- day – INTEGER
- month – INTEGER
- month_name – VARCHAR
- quarter – INTEGER
- year – INTEGER
- day_of_week – VARCHAR

### 6. Daily Table – `daily_service_summary`

Stores aggregated daily service performance metrics.

Columns:
- summary_date – DATE
- feeder_id – VARCHAR
- area_id – VARCHAR
- total_fault_events – INTEGER
- total_affected_dockets – INTEGER
- total_restoration_minutes – DOUBLE
- average_restoration_minutes – DOUBLE
- ingestion_run_id – VARCHAR

Primary key: summary_date, feeder_id, area_id.

Planned shutdowns are excluded from fault-event counts.

## Row-Check Reason Codes

Every invalid record must be assigned a reason code and stored in the rejects table.

| Reason Code | Meaning |
|---|---|
| MISSING_DOCKET_ID | Docket ID is missing or empty. |
| MISSING_FEEDER_ID | Feeder ID is missing or empty. |
| MISSING_REPORTED_AT | Fault reporting timestamp is missing. |
| INVALID_REPORTED_AT | Reported timestamp cannot be parsed. |
| INVALID_RESTORED_AT | Restoration timestamp cannot be parsed. |
| RESTORATION_BEFORE_REPORT | Restoration timestamp occurs before reporting timestamp. |
| INVALID_DOCKET_TYPE | Docket type is not recognized. |
| INVALID_FAULT_TYPE | Fault type is missing or not recognized where required. |
| MISSING_EVENT_ID | Event ID is missing where required for event-level grouping. |
| DUPLICATE_DOCKET_ID | Docket ID is duplicated in the source data. |
| INVALID_FEEDER_REFERENCE | Feeder ID does not exist in the feeder dimension. |
| INVALID_AREA_REFERENCE | Area ID does not exist in the area dimension. |
| INVALID_SOURCE_ROW | Source row is empty or cannot be parsed. |

## Data Validation and Ingestion Rules

1. Every monthly source file must be processed exactly once per successful ingestion run.
2. All source rows must be accounted for as either loaded or rejected.
3. Failed records must be preserved in the rejects table with their original data and reason code.
4. No silent deletion or automatic correction of invalid records is allowed.
5. Multiple consumer dockets associated with one feeder fault must count as one fault event.
6. Planned-shutdown dockets must be excluded from unplanned fault metrics.
7. Restoration standards must be evaluated separately for Urban and Rural areas.
8. Every ingestion attempt must generate a run-log entry.

## Reconciliation Rule

For every ingestion run:

`rows_read = rows_loaded + rows_rejected`

This condition must hold for every completed run.

## Approval Status

Status: Proposed – Awaiting Mentor/Client Approval.

The schema and validation reason codes must be reviewed and approved by the mentor or client contact before implementation is finalized.
