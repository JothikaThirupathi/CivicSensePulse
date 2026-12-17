"""Single-command pipeline CLI for loading monthly files and rebuilding the DuckDB/Parquet warehouse."""

from __future__ import annotations

import argparse
import logging
import shutil
from pathlib import Path

import duckdb

from src.config import DB_PATH, DUCKDB_DIR, PARQUET_DIR, RAW_DIR, SQL_DIR
from src.ingestion import (
    export_staging_parquet,
    load_monthly_file,
    load_planned_shutdowns,
    load_targets,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("civicpulse.pipeline")

SQL_BUILD_ORDER = (
    "dim_category.sql",
    "dim_subdivision.sql",
    "dim_calendar.sql",
    "fact_feeder_events.sql",
    "fact_complaints.sql",
    "daily_complaints.sql",
)


def get_connection(db_path: Path | None = None, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection, ensuring parent directory exists for read/write mode."""
    target = db_path or DB_PATH
    if not read_only:
        target.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(target), read_only=read_only)


def build_warehouse(
    conn: duckdb.DuckDBPyConnection,
    sql_dir: Path | None = None,
    parquet_dir: Path | None = None,
) -> list[str]:
    """Execute documented SQL scripts in order and export analytical tables to Parquet."""
    sdir = sql_dir or SQL_DIR
    pdir = parquet_dir or PARQUET_DIR
    pdir.mkdir(parents=True, exist_ok=True)

    built_tables: list[str] = []
    for sql_file in SQL_BUILD_ORDER:
        path = sdir / sql_file
        if not path.exists():
            raise FileNotFoundError(f"Missing SQL file: {path}")
        sql_text = path.read_text(encoding="utf-8")
        conn.execute(sql_text)
        table_name = path.stem
        out_parquet = (pdir / f"{table_name}.parquet").as_posix()
        conn.execute(f"COPY {table_name} TO '{out_parquet}' (FORMAT PARQUET)")
        built_tables.append(table_name)
        logger.info("Built %s -> %s", table_name, out_parquet)

    export_staging_parquet(conn, pdir)
    return built_tables


def load_one_month(
    csv_path: Path,
    db_path: Path | None = None,
    raw_dir: Path | None = None,
) -> dict:
    """Load one monthly CSV file end-to-end and refresh analytical SQL tables."""
    rdir = raw_dir or RAW_DIR
    with get_connection(db_path) as conn:
        load_targets(conn, rdir / "VUVL_dockets_targets.csv")
        shutdowns = load_planned_shutdowns(conn, rdir / "planned_shutdowns.csv")
        result = load_monthly_file(conn, csv_path, shutdown_windows=shutdowns)
        build_warehouse(conn)
        return result


def rebuild_all(
    raw_dir: Path | None = None,
    db_path: Path | None = None,
    parquet_dir: Path | None = None,
) -> list[dict]:
    """Cleanly rebuild DuckDB + Parquet warehouse from unmodified raw files in one command."""
    rdir = raw_dir or RAW_DIR
    t_db = db_path or DB_PATH
    t_pq = parquet_dir or PARQUET_DIR

    if t_db.exists():
        t_db.unlink()
    wal = Path(f"{t_db}.wal")
    if wal.exists():
        wal.unlink()
    if t_pq.exists():
        shutil.rmtree(t_pq)
    DUCKDB_DIR.mkdir(parents=True, exist_ok=True)
    t_pq.mkdir(parents=True, exist_ok=True)

    monthly_files = sorted(
        p for p in rdir.glob("VUVL_dockets_*.csv") if p.name != "VUVL_dockets_targets.csv"
    )
    if not monthly_files:
        raise FileNotFoundError(f"No monthly CSV files found in {rdir}")

    results: list[dict] = []
    with get_connection(t_db) as conn:
        load_targets(conn, rdir / "VUVL_dockets_targets.csv")
        shutdowns = load_planned_shutdowns(conn, rdir / "planned_shutdowns.csv")
        for csv_path in monthly_files:
            results.append(load_monthly_file(conn, csv_path, shutdown_windows=shutdowns))
        build_warehouse(conn, parquet_dir=t_pq)

    total_read = sum(r["rows_read"] for r in results)
    total_loaded = sum(r["rows_loaded"] for r in results)
    total_rejected = sum(r["rows_rejected"] for r in results)
    logger.info(
        "Rebuild complete: files=%d read=%d loaded=%d rejected=%d",
        len(results),
        total_read,
        total_loaded,
        total_rejected,
    )
    return results


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="CivicPulse VUVL Data Pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    load_p = sub.add_parser("load", help="Load a single monthly CSV file and refresh SQL tables")
    load_p.add_argument("csv_path", type=Path, help="Path to monthly VUVL CSV file")

    sub.add_parser("rebuild", help="Rebuild entire DuckDB/Parquet warehouse from raw files")
    sub.add_parser("report", help="Generate data quality note and management findings report")

    args = parser.parse_args(argv)
    if args.command == "load":
        res = load_one_month(args.csv_path)
        print(res)
    elif args.command == "rebuild":
        rebuild_all()
        from src.reports import generate_all_outputs

        generate_all_outputs()
    elif args.command == "report":
        from src.reports import generate_all_outputs

        generate_all_outputs()


if __name__ == "__main__":
    main()
