import argparse
import hashlib
import re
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
    with open(file_path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def quote_identifier(name):
    """Safely quote a DuckDB column identifier."""
    return '"' + name.replace('"', '""') + '"'


def create_tables(con, source_file):
    """Create ingestion tables and return source column names."""
    schema = con.execute(
        "DESCRIBE SELECT * FROM read_parquet(?)",
        [str(source_file)],
    ).fetchall()

    columns = [row[0] for row in schema]
    required_columns = {
        "tpep_pickup_datetime",
        "tpep_dropoff_datetime",
    }
    missing_columns = required_columns.difference(columns)
    if missing_columns:
        raise ValueError(
            "Source Parquet file is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    column_sql = ", ".join(quote_identifier(column) for column in columns)

    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS accepted_trips AS
        SELECT
            {column_sql},
            CAST(NULL AS VARCHAR) AS ingestion_run_id,
            CAST(NULL AS VARCHAR) AS source_file,
            CAST(NULL AS VARCHAR) AS source_sha256
        FROM read_parquet(?)
        WHERE FALSE
        """,
        [str(source_file)],
    )

    con.execute(
        f"""
        CREATE TABLE IF NOT EXISTS rejected_trips AS
        SELECT
            {column_sql},
            CAST(NULL AS VARCHAR) AS reject_reason,
            CAST(NULL AS VARCHAR) AS ingestion_run_id,
            CAST(NULL AS VARCHAR) AS source_file,
            CAST(NULL AS VARCHAR) AS source_sha256
        FROM read_parquet(?)
        WHERE FALSE
        """,
        [str(source_file)],
    )

    con.execute(
        """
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
            error_message VARCHAR,
            source_month VARCHAR
        )
        """
    )

    # Support databases created by an earlier version of this pipeline.
    con.execute(
        """
        ALTER TABLE ingestion_runs
        ADD COLUMN IF NOT EXISTS source_month VARCHAR
        """
    )

    # Backfill reporting months for older runs where possible.
    con.execute(
        """
        UPDATE ingestion_runs
        SET source_month = regexp_extract(source_file, '(\\d{4}-\\d{2})', 1)
        WHERE source_month IS NULL
        """
    )

    return columns


def ingest(
    source_file,
    database_path=DATABASE,
    zone_source=ZONE_SOURCE,
    source_month=None,
):
    """Ingest one monthly Parquet file and audit accepted/rejected rows."""
    source_file = Path(source_file)
    database_path = Path(database_path)
    zone_source = Path(zone_source)

    if not source_file.is_file():
        raise FileNotFoundError(f"Source file not found: {source_file}")

    if not zone_source.is_file():
        raise FileNotFoundError(f"Zone lookup not found: {zone_source}")

    if source_month is None:
        match = re.search(r"\d{4}-\d{2}", source_file.name)
        if not match:
            raise ValueError(
                "Reporting month is required (format: YYYY-MM)."
            )
        source_month = match.group()

    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", source_month):
        raise ValueError("Invalid reporting month. Use YYYY-MM.")

    database_path.parent.mkdir(parents=True, exist_ok=True)

    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    source_hash = calculate_sha256(source_file)
    source_name = source_file.name

    rows_read = 0
    rows_loaded = 0
    rows_set_aside = 0

    con = duckdb.connect(str(database_path))

    try:
        columns = create_tables(con, source_file)
        column_sql = ", ".join(
            quote_identifier(column) for column in columns
        )

        rows_read = con.execute(
            "SELECT COUNT(*) FROM read_parquet(?)",
            [str(source_file)],
        ).fetchone()[0]

        con.execute("BEGIN TRANSACTION")

        # Replace previous successful ingestion data for this month.
        # Keep ingestion_runs history for auditing.
        con.execute(
            """
            DELETE FROM accepted_trips
            WHERE ingestion_run_id IN (
                SELECT run_id
                FROM ingestion_runs
                WHERE source_month = ? AND status = 'SUCCESS'
            )
            """,
            [source_month],
        )

        con.execute(
            """
            DELETE FROM rejected_trips
            WHERE ingestion_run_id IN (
                SELECT run_id
                FROM ingestion_runs
                WHERE source_month = ? AND status = 'SUCCESS'
            )
            """,
            [source_month],
        )

        # Accept rows with both timestamps present and valid timestamp order.
        con.execute(
            f"""
            INSERT INTO accepted_trips (
                {column_sql},
                ingestion_run_id,
                source_file,
                source_sha256
            )
            SELECT
                {column_sql},
                ?, ?, ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NOT NULL
              AND tpep_dropoff_datetime IS NOT NULL
              AND tpep_dropoff_datetime >= tpep_pickup_datetime
            """,
            [run_id, source_name, source_hash, str(source_file)],
        )

        # Reject rows where both timestamps exist but drop-off is earlier.
        con.execute(
            f"""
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
                ?, ?, ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NOT NULL
              AND tpep_dropoff_datetime IS NOT NULL
              AND tpep_dropoff_datetime < tpep_pickup_datetime
            """,
            [run_id, source_name, source_hash, str(source_file)],
        )

        # Reject rows where either timestamp is missing.
        con.execute(
            f"""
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
                ?, ?, ?
            FROM read_parquet(?)
            WHERE tpep_pickup_datetime IS NULL
               OR tpep_dropoff_datetime IS NULL
            """,
            [run_id, source_name, source_hash, str(source_file)],
        )

        # Load supporting taxi-zone reference data.
        con.execute(
            """
            CREATE OR REPLACE TABLE taxi_zones AS
            SELECT *
            FROM read_csv_auto(?)
            """,
            [str(zone_source)],
        )

        rows_loaded = con.execute(
            """
            SELECT COUNT(*)
            FROM accepted_trips
            WHERE ingestion_run_id = ?
            """,
            [run_id],
        ).fetchone()[0]

        rows_set_aside = con.execute(
            """
            SELECT COUNT(*)
            FROM rejected_trips
            WHERE ingestion_run_id = ?
            """,
            [run_id],
        ).fetchone()[0]

        # Every source row must be accepted or rejected exactly once.
        if rows_read != rows_loaded + rows_set_aside:
            raise ValueError(
                "Row reconciliation failed: "
                f"{rows_read} != {rows_loaded} + {rows_set_aside}"
            )

        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)

        con.execute(
            """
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
            """,
            [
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
                source_month,
            ],
        )

        con.execute("COMMIT")

        print("\n========== INGESTION SUCCESSFUL ==========")
        print(f"Run ID:          {run_id}")
        print(f"Source file:     {source_name}")
        print(f"SHA-256:         {source_hash}")
        print(f"Rows read:       {rows_read:,}")
        print(f"Rows loaded:     {rows_loaded:,}")
        print(f"Rows set aside:  {rows_set_aside:,}")
        print(f"Reconciliation:  {rows_loaded + rows_set_aside:,}")
        print(f"Database:        {database_path}")

    except Exception as error:
        # Undo partial data changes before recording the failed run.
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass

        finished_at = datetime.now(timezone.utc).replace(tzinfo=None)

        # Record failure without masking the original exception.
        try:
            con.execute(
                """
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
                """,
                [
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
                    source_month,
                ],
            )
        except Exception:
            pass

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
        help="Path to the monthly Parquet file.",
    )
    parser.add_argument(
        "--month",
        type=str,
        default=None,
        help="Reporting month in YYYY-MM format (optional if in filename).",
    )

    args = parser.parse_args()

    source = args.file
    if not source.is_absolute():
        source = ROOT / source

    ingest(source, source_month=args.month)
