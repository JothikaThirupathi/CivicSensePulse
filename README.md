
# CivicSensePulse — Monthly Data Ingestion

## Overview

This project implements the monthly data ingestion component for CivicSensePulse.

The current implementation processes the January 2025 NYC Yellow Taxi Parquet dataset using Python and DuckDB.

## Technology Stack

- Python 3.13
- DuckDB
- PyArrow
- Pytest
- Parquet and CSV

## Project Structure

```text
CivicSensePulse/
├── data/
│   ├── raw/
│   │   ├── yellow_tripdata_2025-01.parquet
│   │   └── taxi_zone_lookup.csv
│   └── clean/
│       └── civicpulse.duckdb
├── pipeline/
│   └── ingest.py
├── tests/
│   └── test_ingestion.py
├── .gitignore
├── requirements.txt
└── README.md
```

## Setup

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
pip install -r requirements.txt
```

## Run Ingestion

From the project root:

```powershell
python -m pipeline.ingest
```

The pipeline reads the monthly Parquet file and:

1. Counts source records.
2. Loads records with valid timestamp order.
3. Sets aside records with invalid timestamp order.
4. Records rejection reasons.
5. Loads the taxi-zone lookup.
6. Records ingestion metadata and row counts.
7. Checks row reconciliation.

## Database Tables

| Table | Purpose |
|---|---|
| accepted_trips | Successfully loaded trips |
| rejected_trips | Records set aside with reason codes |
| taxi_zones | Taxi-zone reference data |
| ingestion_runs | Ingestion execution history |

## Current January 2025 Results

| Metric | Records |
|---|---:|
| Rows read | 3,475,226 |
| Rows loaded | 3,475,102 |
| Rows set aside | 124 |
| Taxi zones | 265 |

Rejection reason:

`INVALID_TIMESTAMP_ORDER`

## Reconciliation

Every successfully processed source record must be accounted for:

```text
Rows Read = Rows Loaded + Rows Set Aside
```

For January 2025:

```text
3,475,226 = 3,475,102 + 124
```

## Run Tests

```powershell
python -m pytest -v
```

## Data Handling

Raw source files and generated database files are excluded from Git using `.gitignore`.

Do not commit large source datasets or local database files.
