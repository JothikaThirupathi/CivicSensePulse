import re
import argparse
import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

import duckdb


# Project paths
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "data" / "raw" / "yellow_tripdata_2025-01.parquet"
ZONE_SOURCE = ROOT / "data" / "raw" / "taxi_zone_lookup.csv"
DATABASE = ROOT / "data" / "clean" / "civicpulse.duckdb"


def calculate_sha256(file_path):
    """Calculate the SHA-256 checksum of a source file."""
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def quote_identifier(name):
    """Safely quote a database column name."""
    return '"' + name.replace('"', '""') + '"'


def create_tables(con, source_file):
    """Create the database tables if they do not exist."""

    schema = con.execute(
        "DESCRIBE SELECT * FROM read_parquet(?)",
        [str(source_file)]
    ).fetchall()

    columns = [row[0] for row in schema]
    column_sql = ", ".join(quote_identifier(c) for c in columns)

    con.execute(f"""
        CREATE TABLE IF NOT EXISTS accepted_trips AS
        SELECT
            {column_sql},
            CAST(NULL AS VARCHAR) AS ingestion_run_id,
            CAST(NULL AS VARCHAR) AS source_file,
            CAST(NULL AS VARCHAR) AS source_sha256
        FROM read_parquet(?)
        WHERE FALSE
    """, [str(source_file)])

    con.execute(f"""
        CREATE TABLE IF NOT EXISTS rejected_trips AS
        SELECT
            {column_sql},
            CAST(NULL AS VARCHAR) AS reject_reason,
            CAST(NULL AS VARCHAR) AS ingestion_run_id,
            CAST(NULL AS VARCHAR) AS source_file,
            CAST(NULL AS VARCHAR) AS source_sha256
        FROM read_parquet(?)
        WHERE FALSE
    """, [str(source_file)])

    con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_runs (
            run_id VARCHAR,
            source_file VARCHAR,
            source_sha256 VARCHAR,
            started_at TIMESTAMP,
            finished_at TIMESTAMP,
            rows_read BIGINT,
            rows_loaded BIGINT,
            rows_set_aside BIGINT,
            status VARCHAR,
            error_message VARCHAR
        )
    """)

    con.execute("""
        ALTER TABLE ingestion_runs
        ADD COLUMN IF NOT EXISTS source_month VARCHAR
    """)

    # Backfill reporting months for older ingestion runs.
    con.execute("""
        UPDATE ingestion_runs
        SET source_month = regexp_extract(
            source_file,
            '(\\d{4}-\\d{2})',
            1
        )
        WHERE source_month IS NULL
    """)

    return columns


def ingest(
    source_file,
    database_path=DATABASE,
    zone_source=ZONE_SOURCE,
    source_month=None
):
    """Load one monthly Parquet file and record its ingestion run."""

    if not source_file.exists():
        raise FileNotFoundError(f"Source file not found: {source_file}")

    if not zone_source.exists():
        raise FileNotFoundError(f"Zone lookup not found: {zone_source}")

    database_path.parent.mkdir(parents=True, exist_ok=True)

    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    source_hash = calculate_sha256(source_file)
    source_name = source_file.name

    # Identify the reporting month.
    if source_month is None:
        match = re.search(r"\d{4}-\d{2}", source_name)

        if not match:
            raise ValueError(
                "Reporting month is required (format: YYYY-MM)."
            )

        source_month = match.group()

    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", source_month):
        raise ValueError("Invalid reporting month. Use YYYY-MM.")

    con = duckdb.connect(str(database_path))

    rows_read = 0
    rows_loaded = 0
    rows_set_aside = 0

    try:
        columns = create_tables(con, source_file)

        column_sql = ", ".join(
            quote_identifier(c) for c in columns
        )

        # Read source record count.
        rows_read = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(source_file)]
        ).fetchone()[0]

        con.execute("BEGIN TRANSACTION")

        # Remove previous records for this reporting month.
        # Keep the old ingestion run history for auditing.
        con.execute("""
            DELETE FROM accepted_trips
            WHERE ingestion_run_id IN (
                SELECT run_id
                FROM ingestion_runs
                WHERE source_month = ?
                AND status = 'SUCCESS'
            )
        """, [source_month])

        con.execute("""
            DELETE FROM rejected_trips
            WHERE ingestion_run_id IN (
                SELECT run_id
                FROM ingestion_runs
                WHERE source_month = ?
                AND status = 'SUCCESS'
            )
        """, [source_month])

        # Load valid records.
        con.execute(f"""
            INSERT INTO accepted_trips (
                {column_sql},
                ingestion_run_id,
                source_file,
                source_sha256
            )
            SELECT
                {column_sql},
                ?,
                ?,
                ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NOT NULL
                AND tpep_dropoff_datetime IS NOT NULL
                AND tpep_dropoff_datetime >= tpep_pickup_datetime
        """, [
            run_id,
            source_name,
            source_hash,
            str(source_file)
        ])

        # Set aside records with invalid timestamp order.
        con.execute(f"""
            INSERT INTO rejected_trips (
                {column_sql},
                reject_reason,
                ingestion_run_id,
                source_file,
                source_sha256
            )
            SELECT
                {column_sql},
                'INVALID_TIMESTAMP_ORDER',
                ?,
                ?,
                ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NOT NULL
                AND tpep_dropoff_datetime IS NOT NULL
                AND tpep_dropoff_datetime < tpep_pickup_datetime
        """, [
            run_id,
            source_name,
            source_hash,
            str(source_file)
        ])

        # Set aside records with missing timestamps.
        con.execute(f"""
            INSERT INTO rejected_trips (
                {column_sql},
                reject_reason,
                ingestion_run_id,
                source_file,
                source_sha256
            )
            SELECT
                {column_sql},
                'MISSING_TIMESTAMP',
                ?,
                ?,
                ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NULL
               OR tpep_dropoff_datetime IS NULL
        """, [
            run_id,
            source_name,
            source_hash,
            str(source_file)
        ])

        # Load the supporting taxi-zone reference data.
        con.execute("""
            CREATE OR REPLACE TABLE taxi_zones AS
            SELECT *
            FROM read_csv_auto(?)
        """, [str(zone_source)])

        # Count records inserted for this run.
        rows_loaded = con.execute("""
            SELECT COUNT(*)
            FROM accepted_trips
            WHERE ingestion_run_id = ?
        """, [run_id]).fetchone()[0]

        rows_set_aside = con.execute("""
            SELECT COUNT(*)
            FROM rejected_trips
            WHERE ingestion_run_id = ?
        """, [run_id]).fetchone()[0]

        # Reconciliation check.
        if rows_read != rows_loaded + rows_set_aside:
            raise ValueError(
                "Row reconciliation failed: "
                f"{rows_read} != {rows_loaded} + {rows_set_aside}"
            )

        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)

        con.execute("""
            INSERT INTO ingestion_runs (
                run_id,
                source_file,
                source_sha256,
                started_at,
                finished_at,
                rows_read,
                rows_loaded,
                rows_set_aside,
                status,
                error_message,
                source_month
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            run_id,
            source_name,
            source_hash,
            started_at,
            finished_at,
            rows_read,
            rows_loaded,
            rows_set_aside,
            "SUCCESS",
            None,
            source_month
        ])

        con.execute("COMMIT")

        print("\n========== INGESTION SUCCESSFUL ==========")
        print(f"Run ID:          {run_id}")
        print(f"Source file:     {source_name}")
        print(f"SHA-256:         {source_hash}")
        print(f"Rows read:       {rows_read:,}")
        print(f"Rows loaded:     {rows_loaded:,}")
        print(f"Rows set aside:  {rows_set_aside:,}")
        print(f"Reconciliation:  {rows_loaded + rows_set_aside:,}")
        print(f"Database:        {DATABASE}")

    except Exception as error:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass

        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)

        con.execute("""
            INSERT INTO ingestion_runs VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
        """, [
            run_id,
            source_name,
            source_hash,
            started_at,
            finished_at,
            rows_read,
            0,
            0,
            "FAILED",
            str(error),
            source_month
        ])

        raise

    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Ingest one monthly Yellow Taxi Parquet file."
    )

    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Path to the monthly Parquet file."
    )

    args = parser.parse_args()

    source = args.file
    if not source.is_absolute():
        source = ROOT / source

    ingest(source)
