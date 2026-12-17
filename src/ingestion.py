"""Idempotent monthly ingestion and run logging for CivicPulse DuckDB."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from src.config import PARQUET_DIR, PLANNED_SHUTDOWNS_FILE, RAW_DIR, TARGETS_FILE
from src.validation import parse_timestamp, validate_and_normalize

logger = logging.getLogger(__name__)


def compute_file_hash(file_path: Path) -> str:
    """Return SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_operational_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Create staging, reject, run-log, targets, and shutdown tables if absent."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stg_dockets (
            docket_no VARCHAR PRIMARY KEY,
            logged_at TIMESTAMP NOT NULL,
            closed_at TIMESTAMP,
            logged_date DATE NOT NULL,
            logged_month VARCHAR NOT NULL,
            nature_raw VARCHAR NOT NULL,
            nature_canonical VARCHAR NOT NULL,
            subdivision_raw VARCHAR NOT NULL,
            subdivision_canonical VARCHAR NOT NULL,
            status VARCHAR NOT NULL,
            mode VARCHAR NOT NULL,
            feeder_code VARCHAR,
            cons_cat VARCHAR NOT NULL,
            is_planned_shutdown BOOLEAN NOT NULL,
            tz_adjusted BOOLEAN NOT NULL,
            source_file VARCHAR NOT NULL,
            ingested_at TIMESTAMP NOT NULL
        );

        CREATE TABLE IF NOT EXISTS rejected_dockets (
            reject_id VARCHAR PRIMARY KEY,
            source_file VARCHAR NOT NULL,
            row_num INTEGER NOT NULL,
            docket_no VARCHAR,
            logged_at_raw VARCHAR,
            closed_at_raw VARCHAR,
            nature_raw VARCHAR,
            subdivision_raw VARCHAR,
            status_raw VARCHAR,
            mode_raw VARCHAR,
            feeder_raw VARCHAR,
            cons_cat_raw VARCHAR,
            reason_code VARCHAR NOT NULL,
            reason_detail VARCHAR NOT NULL,
            rejected_at TIMESTAMP NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ingestion_run_log (
            run_id VARCHAR PRIMARY KEY,
            file_name VARCHAR NOT NULL,
            file_hash VARCHAR NOT NULL,
            started_at TIMESTAMP NOT NULL,
            finished_at TIMESTAMP NOT NULL,
            duration_sec DOUBLE NOT NULL,
            rows_read INTEGER NOT NULL,
            rows_loaded INTEGER NOT NULL,
            rows_rejected INTEGER NOT NULL,
            status VARCHAR NOT NULL
        );

        CREATE TABLE IF NOT EXISTS raw_targets (
            nature_canonical VARCHAR PRIMARY KEY,
            urban_hrs INTEGER NOT NULL,
            rural_hrs INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS raw_planned_shutdowns (
            feeder_code VARCHAR NOT NULL,
            start_at TIMESTAMP NOT NULL,
            end_at TIMESTAMP NOT NULL,
            reason VARCHAR
        );
        """
    )


def load_targets(conn: duckdb.DuckDBPyConnection, targets_path: Path | None = None) -> int:
    """Load or refresh SoP targets from VUVL_dockets_targets.csv."""
    ensure_operational_tables(conn)
    path = targets_path or (RAW_DIR / TARGETS_FILE)
    if not path.exists():
        raise FileNotFoundError(f"Targets file not found: {path}")

    df = pd.read_csv(path)
    df.columns = [c.strip().upper() for c in df.columns]
    df = df.rename(columns={"NATURE": "nature_canonical", "URBAN_HRS": "urban_hrs", "RURAL_HRS": "rural_hrs"})
    df["nature_canonical"] = df["nature_canonical"].astype(str).str.strip().str.upper()
    df["urban_hrs"] = df["urban_hrs"].astype(int)
    df["rural_hrs"] = df["rural_hrs"].astype(int)

    conn.execute("DELETE FROM raw_targets")
    conn.register("_targets_df", df[["nature_canonical", "urban_hrs", "rural_hrs"]])
    conn.execute("INSERT INTO raw_targets SELECT * FROM _targets_df")
    conn.unregister("_targets_df")
    return len(df)


def load_planned_shutdowns(
    conn: duckdb.DuckDBPyConnection, shutdowns_path: Path | None = None
) -> list[tuple[str, datetime, datetime]]:
    """Load optional planned feeder shutdown windows if present."""
    ensure_operational_tables(conn)
    path = shutdowns_path or (RAW_DIR / PLANNED_SHUTDOWNS_FILE)
    conn.execute("DELETE FROM raw_planned_shutdowns")
    if not path.exists():
        return []

    df = pd.read_csv(path, dtype=str).fillna("")
    windows: list[tuple[str, datetime, datetime]] = []
    rows = []
    for rec in df.to_dict(orient="records"):
        feeder = rec.get("FEEDER", "").strip().upper()
        s_dt = parse_timestamp(rec.get("START_AT", ""))
        e_dt = parse_timestamp(rec.get("END_AT", ""))
        if feeder and s_dt and e_dt:
            windows.append((feeder, s_dt, e_dt))
            rows.append(
                {
                    "feeder_code": feeder,
                    "start_at": s_dt,
                    "end_at": e_dt,
                    "reason": rec.get("REASON", "").strip() or None,
                }
            )
    if rows:
        sh_df = pd.DataFrame(rows)
        conn.register("_sh_df", sh_df)
        conn.execute("INSERT INTO raw_planned_shutdowns SELECT * FROM _sh_df")
        conn.unregister("_sh_df")
    return windows


def load_monthly_file(
    conn: duckdb.DuckDBPyConnection,
    csv_path: Path,
    shutdown_windows: list[tuple[str, datetime, datetime]] | None = None,
) -> dict:
    """Load one monthly CSV file into DuckDB with idempotency and full audit logging."""
    ensure_operational_tables(conn)
    csv_path = Path(csv_path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Monthly CSV not found: {csv_path}")

    file_name = csv_path.name
    file_hash = compute_file_hash(csv_path)
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    t0 = time.perf_counter()

    # Check exact duplicate load (same file_name & file_hash already succeeded)
    dup = conn.execute(
        """
        SELECT COUNT(*) FROM ingestion_run_log
        WHERE file_name = ? AND file_hash = ? AND status = 'SUCCESS'
        """,
        [file_name, file_hash],
    ).fetchone()[0]

    if dup > 0:
        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
        duration_sec = round(time.perf_counter() - t0, 4)
        conn.execute(
            """
            INSERT INTO ingestion_run_log
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 'SKIPPED_DUPLICATE')
            """,
            [run_id, file_name, file_hash, started_at, finished_at, duration_sec],
        )
        logger.info("Skipped duplicate file %s (hash=%s)", file_name, file_hash[:10])
        return {
            "run_id": run_id,
            "file_name": file_name,
            "rows_read": 0,
            "rows_loaded": 0,
            "rows_rejected": 0,
            "status": "SKIPPED_DUPLICATE",
        }

    # Read raw CSV as strings to avoid type coercion loss before validation
    raw_df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    rows_read = len(raw_df)

    if shutdown_windows is None:
        sh_rows = conn.execute("SELECT feeder_code, start_at, end_at FROM raw_planned_shutdowns").fetchall()
        shutdown_windows = [(r[0], r[1], r[2]) for r in sh_rows]

    # Existing dockets from OTHER files so re-loading a corrected month cleanly replaces its own rows
    existing_dockets = {
        r[0]
        for r in conn.execute(
            "SELECT docket_no FROM stg_dockets WHERE source_file != ?", [file_name]
        ).fetchall()
    }

    valid_df, rejects_df = validate_and_normalize(
        raw_df=raw_df,
        source_file=file_name,
        existing_dockets=existing_dockets,
        shutdown_windows=shutdown_windows,
    )

    rows_loaded = len(valid_df)
    rows_rejected = len(rejects_df)
    if rows_read != rows_loaded + rows_rejected:
        raise RuntimeError(
            f"Accounting mismatch for {file_name}: read={rows_read} != loaded={rows_loaded} + rejected={rows_rejected}"
        )

    conn.execute("BEGIN TRANSACTION")
    try:
        conn.execute("DELETE FROM stg_dockets WHERE source_file = ?", [file_name])
        conn.execute("DELETE FROM rejected_dockets WHERE source_file = ?", [file_name])

        if rows_loaded > 0:
            conn.register("_valid_df", valid_df)
            conn.execute("INSERT INTO stg_dockets SELECT * FROM _valid_df")
            conn.unregister("_valid_df")

        if rows_rejected > 0:
            conn.register("_rejects_df", rejects_df)
            conn.execute("INSERT INTO rejected_dockets SELECT * FROM _rejects_df")
            conn.unregister("_rejects_df")

        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
        duration_sec = round(time.perf_counter() - t0, 4)
        conn.execute(
            """
            INSERT INTO ingestion_run_log
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'SUCCESS')
            """,
            [
                run_id,
                file_name,
                file_hash,
                started_at,
                finished_at,
                duration_sec,
                rows_read,
                rows_loaded,
                rows_rejected,
            ],
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    logger.info(
        "Loaded %s: read=%d loaded=%d rejected=%d",
        file_name,
        rows_read,
        rows_loaded,
        rows_rejected,
    )
    return {
        "run_id": run_id,
        "file_name": file_name,
        "rows_read": rows_read,
        "rows_loaded": rows_loaded,
        "rows_rejected": rows_rejected,
        "status": "SUCCESS",
    }


def export_staging_parquet(conn: duckdb.DuckDBPyConnection, parquet_dir: Path | None = None) -> None:
    """Persist staging, reject, and run-log tables to Parquet."""
    out_dir = parquet_dir or PARQUET_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    for tbl in ("stg_dockets", "rejected_dockets", "ingestion_run_log"):
        target = (out_dir / f"{tbl}.parquet").as_posix()
        conn.execute(f"COPY {tbl} TO '{target}' (FORMAT PARQUET)")
