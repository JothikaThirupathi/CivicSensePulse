
import duckdb
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data" / "clean" / "civicpulse.duckdb"


def get_connection():
    assert DATABASE.exists(), "Database does not exist. Run ingestion first."
    return duckdb.connect(str(DATABASE), read_only=True)


def test_accepted_records_count():
    con = get_connection()

    count = con.execute(
        "SELECT COUNT(*) FROM accepted_trips"
    ).fetchone()[0]

    con.close()

    assert count == 3_475_102


def test_rejected_records_count():
    con = get_connection()

    count = con.execute(
        "SELECT COUNT(*) FROM rejected_trips"
    ).fetchone()[0]

    con.close()

    assert count == 124


def test_row_reconciliation():
    con = get_connection()

    rows_read, rows_loaded, rows_set_aside = con.execute("""
        SELECT
            rows_read,
            rows_loaded,
            rows_set_aside
        FROM ingestion_runs
        WHERE status = 'SUCCESS'
        ORDER BY started_at DESC
        LIMIT 1
    """).fetchone()

    con.close()

    assert rows_read == rows_loaded + rows_set_aside


def test_ingestion_run_status():
    con = get_connection()

    status = con.execute("""
        SELECT status
        FROM ingestion_runs
        ORDER BY started_at DESC
        LIMIT 1
    """).fetchone()[0]

    con.close()

    assert status == "SUCCESS"


def test_rejection_reason():
    con = get_connection()

    reasons = con.execute("""
        SELECT reject_reason, COUNT(*)
        FROM rejected_trips
        GROUP BY reject_reason
    """).fetchall()

    con.close()

    assert reasons == [("INVALID_TIMESTAMP_ORDER", 124)]


def test_taxi_zone_lookup():
    con = get_connection()

    count = con.execute(
        "SELECT COUNT(*) FROM taxi_zones"
    ).fetchone()[0]

    con.close()

    assert count == 265
