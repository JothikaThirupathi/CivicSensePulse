# VUVL CivicPulse — Phase 1: Data Foundation & Service Analytics

CivicPulse is a data analytics platform built for **Vidarbha Urja Vitaran Limited (VUVL), Nagpur**. It processes monthly electricity complaint records, validates data quality, tracks service-level performance, monitors complaint backlogs, and generates management reports.

## Tech Stack

- **Language:** Python 3.11+
- **Data Processing:** pandas, DuckDB, Parquet
- **Data Validation:** Pandera
- **Dashboard:** Streamlit
- **Database Queries:** SQL
- **Deployment:** Docker
- **Testing:** pytest

## Project Structure

- `src/` — Monthly ingestion, validation, PII stripping, service measures, reporting, and pipeline CLI.
- `sql/` — SQL scripts for fact tables, dimensions, feeder events, and daily complaint analytics.
- `app/dashboard.py` — Interactive Streamlit dashboard for service performance and backlog monitoring.
- `data/` — Input data directory. Client CSV files are not included in this public repository.
- `docs/` — Project design, decision log, and data quality documentation.
- `report/findings.md` — Management findings report.
- `reports/figures/` — Generated charts used in the findings report.
- `tests/` — Automated tests for ingestion, validation, SQL tables, measures, and privacy controls.

## Quick Start (Windows PowerShell)

### 1. Clone the repository

```powershell
git clone https://github.com/Sayed-Ameen04/CivicSensePulse.git
cd CivicSensePulse
```

### 2. Create and activate a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Add input data

Place the required monthly VUVL CSV files and `VUVL_dockets_targets.csv` in `data/raw/`. These client-provided files are not distributed with this repository.

### 5. Build the data warehouse and reports

```powershell
python -m src.pipeline rebuild
```

### 6. Run tests

```powershell
python -m pytest -v
```

### 7. Launch the dashboard

```powershell
streamlit run app/dashboard.py
```

Open `http://localhost:8501` in your browser.

## Docker

Build and start the application:

```powershell
docker compose up --build
```

Then open `http://localhost:8501`.

## Project Results

The completed Phase 1 data foundation processed the November 2025–October 2026 dataset:

- **36,518** raw rows read.
- **30,475** valid in-scope complaint records loaded.
- **6,043** rows rejected, excluded, or deduplicated.

Automated tests cover ingestion, data validation, SQL outputs, service measures, and privacy controls.

## Privacy

Consumer names and contact details are removed during data processing. Raw client files and other confidential information are excluded from the public repository. The project is designed to prevent personally identifiable information from appearing in analytical outputs.