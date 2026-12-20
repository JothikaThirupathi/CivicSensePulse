# Privacy and Pipeline Verification

## 1. Objective
Verify that personal data is not exposed outside raw source files and that the CivicSensePulse pipeline can be rebuilt using a single command.

## 2. Data Privacy Checks
- Raw client CSV files are excluded using `.gitignore`.
- DuckDB database files are excluded.
- Generated Parquet files are excluded.
- Additional local source datasets are excluded.
- Verified exclusions using `git check-ignore -v`.
- Checked tracked repository files for email, phone-number and Aadhaar-like patterns.

## 3. Test Data Review
- Six phone-number pattern matches were identified in test files.
- These were reviewed and identified as repeated-digit dummy test placeholders.
- No actual consumer phone numbers were identified in these reviewed matches.

## 4. Pipeline Rebuild Verification

Command executed:

`py -m src.pipeline rebuild`

Result: Successful.

| Metric | Result |
|---|---:|
| Monthly files processed | 12 |
| Rows read | 36,518 |
| Rows loaded | 30,475 |
| Rows rejected | 6,043 |
| Warehouse tables generated | 6 |

Generated outputs:
- `docs/data_quality_note.md`
- `report/findings.md`

## 5. Automated Testing

Command executed:

`py -m pytest -q`

Result: 21 tests passed.

## 6. Conclusion
The privacy exclusion rules were verified, the reviewed test-data matches were dummy placeholders, all 21 tests passed, and the pipeline rebuilt successfully using one command.