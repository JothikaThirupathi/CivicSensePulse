# Privacy and Pipeline Verification

## 1. Objective

Verify that personal data is not exposed outside raw source files and that the CivicSensePulse pipeline can be rebuilt using a single command.

## 2. Data Privacy Checks

The following commands were used to verify that sensitive and generated local data files are excluded from Git.

### Commands executed

```powershell
git check-ignore -v data/raw/VUVL_dockets_2025_11.csv data/duckdb/civicpulse.duckdb data/parquet/fact_complaints.parquet

git check-ignore -v data/taxi_zone_lookup.csv data/yellow_tripdata_2025-01.parquet

git ls-files
### Results

- The raw VUVL monthly CSV files are excluded from Git tracking.
- The generated DuckDB database and Parquet files are excluded from Git tracking.
- The additional taxi source datasets are also excluded from Git tracking.
- The tracked-file list was reviewed to check that raw client data and generated data files were not committed.

## 3. Personal Data Pattern Scan

A pattern scan was performed against Git-tracked text files to identify email addresses, Indian mobile-number patterns, and Aadhaar-like number patterns.

### Scan results

- Email matches: 0.
- Aadhaar-like matches: 0.
- Phone-number pattern matches: 6.
- Four phone-number pattern matches were found in `tests/test_ingestion_and_sql.py`.
- Two phone-number pattern matches were found in `tests/test_validation.py`.

The six matches were manually reviewed in the test files. They were repeated-digit placeholder values used as synthetic test data, not actual consumer contact details. The actual values are intentionally not reproduced here.

## 4. Pipeline Rebuild Verification

### Command executed

```powershell
py -m src.pipeline rebuild