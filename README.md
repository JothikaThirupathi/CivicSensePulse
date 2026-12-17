# VUVL CivicPulse — Phase 1: Data Foundation & Service Analytics

Analytics platform for **Vidarbha Urja Vitaran Limited (VUVL)**, Nagpur, built with **Python 3.11+, DuckDB over Parquet, pandas, Pandera, Streamlit, and Docker**.

## Project Structure

- `data/raw/` — Unmodified client monthly CSV exports + `VUVL_dockets_targets.csv` (gitignored; contains PII)
- `src/` — Ingestion (`ingestion.py`), Pandera validation & PII stripping (`validation.py`), authoritative measures (`measures.py`), report/chart generation (`reports.py`), and CLI (`pipeline.py`)
- `sql/` — Documented SQL scripts (`dim_category.sql`, `dim_subdivision.sql`, `dim_calendar.sql`, `fact_feeder_events.sql`, `fact_complaints.sql`, `daily_complaints.sql`)
- `app/dashboard.py` — Streamlit Monday-review & regulatory dashboard
- `docs/` — Design document (`design.md`), decision log (`decision_log.md`), and auto-generated data quality note (`data_quality_note.md`)
- `reports/` — Auto-generated management findings report (`findings_report.md`) and reproducible charts (`reports/figures/`)
- `tests/` — Automated `pytest` suite covering all validation rules, SQL tables, measures, and privacy controls

## Quick Start (Windows PowerShell)

1. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Place the 12 monthly CSV files and `VUVL_dockets_targets.csv` in `data\raw\`.
3. Rebuild the entire DuckDB/Parquet warehouse and reports with one command:
   ```powershell
   python -m src.pipeline rebuild
   ```
4. Load an individual monthly file (idempotent):
   ```powershell
   python -m src.pipeline load data\raw\VUVL_dockets_2025_11.csv
   ```
5. Run automated tests:
   ```powershell
   python -m pytest -v
   ```
6. Launch the Streamlit dashboard:
   ```powershell
   streamlit run app/dashboard.py
   ```

## Docker Deployment

```powershell
docker compose up --build
```
Then open `http://localhost:8501`.

## Privacy Guarantee

`CONSUMER_NAME` and `CONTACT` are dropped immediately upon reading raw CSVs in `src/validation.py` and never appear in DuckDB tables, Parquet files, logs, dashboards, reports, or Git.
