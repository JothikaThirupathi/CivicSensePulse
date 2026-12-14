
from datetime import datetime

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.ingest import ingest


def create_source(path, pickups, dropoffs):
    """Create a small sample Parquet file for testing."""

    table = pa.table({
        "VendorID": [1] * len(pickups),
        "tpep_pickup_datetime": pickups,
        "tpep_dropoff_datetime": dropoffs,
    })

    pq.write_table(table, path)


def create_zone_file(path):
    """Create a small taxi-zone lookup CSV."""

    path.write_text(
        "LocationID,Borough,Zone,service_zone\n"
        "1,Manhattan,Test Zone,Yellow Zone\n"
    )


def test_ingestion_reconciliation(tmp_path):
    source = tmp_path / "sample.parquet"
    database = tmp_path / "test.duckdb"
    zones = tmp_path / "zones.csv"

    create_zone_file(zones)

    create_source(
        source,
        [
            datetime(2025, 1, 1, 10),
            datetime(2025, 1, 1, 11),
            datetime(2025, 1, 1, 12),
            None,
            datetime(2025, 1, 1, 14),
        ],
        [
            datetime(2025, 1, 1, 11),
            datetime(2025, 1, 1, 11),
            datetime(2025, 1, 1, 11),
            datetime(2025, 1, 1, 13),
            None,
        ],
    )

    ingest(source, database, zones, "2025-01")

    con = duckdb.connect(str(database), read_only=True)

    rows_read, loaded, set_aside = con.execute("""
        SELECT rows_read, rows_loaded, rows_set_aside
        FROM ingestion_runs
        WHERE status = 'SUCCESS'
    """).fetchone()

    reasons = dict(con.execute("""
        SELECT reject_reason, COUNT(*)
        FROM rejected_trips
        GROUP BY reject_reason
    """).fetchall())

    con.close()

    assert rows_read == 5
    assert loaded == 2
    assert set_aside == 3
    assert rows_read == loaded + set_aside
    assert reasons == {
        "INVALID_TIMESTAMP_ORDER": 1,
        "MISSING_TIMESTAMP": 2,
    }


def test_month_replacement_prevents_duplicates(tmp_path):
    source = tmp_path / "sample.parquet"
    database = tmp_path / "test.duckdb"
    zones = tmp_path / "zones.csv"

    create_zone_file(zones)

    # First version: two accepted records.
    create_source(
        source,
        [
            datetime(2025, 1, 1, 10),
            datetime(2025, 1, 1, 11),
        ],
        [
            datetime(2025, 1, 1, 12),
            datetime(2025, 1, 1, 13),
        ],
    )

    ingest(source, database, zones, "2025-01")

    # Corrected version: one accepted and one rejected record.
    create_source(
        source,
        [
            datetime(2025, 1, 1, 10),
            datetime(2025, 1, 1, 14),
        ],
        [
            datetime(2025, 1, 1, 12),
            datetime(2025, 1, 1, 13),
        ],
    )

    ingest(source, database, zones, "2025-01")

    con = duckdb.connect(str(database), read_only=True)

    accepted = con.execute(
        "SELECT COUNT(*) FROM accepted_trips"
    ).fetchone()[0]

    rejected = con.execute(
        "SELECT COUNT(*) FROM rejected_trips"
    ).fetchone()[0]

    run_count = con.execute("""
        SELECT COUNT(*)
        FROM ingestion_runs
        WHERE status = 'SUCCESS'
    """).fetchone()[0]

    con.close()

    assert accepted == 1
    assert rejected == 1
    assert run_count == 2
    
