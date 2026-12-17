"""Integration tests for idempotent ingestion, SQL table builds, and real-dataset invariants."""

from pathlib import Path

import duckdb
import pandas as pd

from src.config import DB_PATH, PARQUET_DIR, RAW_DIR, SQL_DIR
from src.ingestion import load_monthly_file, load_targets
from src.measures import get_monthly_sop_statement
from src.pipeline import build_warehouse


def _write_csv(path: Path, rows: list[dict]) -> Path:
    cols = [
        "DOCKET_NO",
        "LOGGED_AT",
        "CLOSED_AT",
        "NATURE",
        "SUBDIVISION",
        "STATUS",
        "MODE",
        "CONSUMER_NAME",
        "CONTACT",
        "FEEDER",
        "CONS_CAT",
    ]
    pd.DataFrame(rows, columns=cols).to_csv(path, index=False)
    return path


def _write_targets(path: Path) -> Path:
    pd.DataFrame(
        [
            {"NATURE": "NO SUPPLY", "URBAN_HRS": 4, "RURAL_HRS": 24},
            {"NATURE": "LINE SNAPPED", "URBAN_HRS": 6, "RURAL_HRS": 24},
            {"NATURE": "TRANSFORMER", "URBAN_HRS": 24, "RURAL_HRS": 48},
            {"NATURE": "VOLTAGE", "URBAN_HRS": 240, "RURAL_HRS": 240},
            {"NATURE": "METER", "URBAN_HRS": 168, "RURAL_HRS": 360},
            {"NATURE": "STREET LIGHT", "URBAN_HRS": 72, "RURAL_HRS": 168},
        ]
    ).to_csv(path, index=False)
    return path


def test_sql_files_have_grain_comments() -> None:
    expected = [
        "dim_category.sql",
        "dim_subdivision.sql",
        "dim_calendar.sql",
        "fact_complaints.sql",
        "fact_feeder_events.sql",
        "daily_complaints.sql",
    ]
    for fname in expected:
        p = SQL_DIR / fname
        assert p.exists(), f"Missing {p}"
        first_lines = "\n".join(p.read_text(encoding="utf-8").splitlines()[:3]).lower()
        assert first_lines.startswith("--"), f"{fname} must start with a SQL comment"
        assert "grain:" in first_lines, f"{fname} top comment must document its grain"


def test_idempotent_out_of_order_load_and_april_invariance(tmp_path: Path) -> None:
    db = tmp_path / "test.duckdb"
    pq = tmp_path / "parquet"
    targets = _write_targets(tmp_path / "VUVL_dockets_targets.csv")

    apr_csv = _write_csv(
        tmp_path / "VUVL_dockets_2026_04.csv",
        [
            {
                "DOCKET_NO": "VU401",
                "LOGGED_AT": "10-04-2026 10:00",
                "CLOSED_AT": "10-04-2026 12:00",
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "Secret Name",
                "CONTACT": "9999999999",
                "FEEDER": "F-SAD-01",
                "CONS_CAT": "RES",
            },
            {
                "DOCKET_NO": "VU402",
                "LOGGED_AT": "10-04-2026 11:00",
                "CLOSED_AT": "",
                "NATURE": "VOLTAGE",
                "SUBDIVISION": "UMRED",
                "STATUS": "OPEN",
                "MODE": "CALL CENTRE",
                "CONSUMER_NAME": "Another Name",
                "CONTACT": "8888888888",
                "FEEDER": "",
                "CONS_CAT": "AG",
            },
            {
                "DOCKET_NO": "VU403",
                "LOGGED_AT": "10-04-2026 12:00",
                "CLOSED_AT": "10-04-2026 13:00",
                "NATURE": "BILLING",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "Bill User",
                "CONTACT": "7777777777",
                "FEEDER": "",
                "CONS_CAT": "RES",
            },
        ],
    )
    oct_csv = _write_csv(
        tmp_path / "VUVL_dockets_2026_10.csv",
        [
            {
                "DOCKET_NO": "VU991",
                "LOGGED_AT": "05-10-2026 09:00",
                "CLOSED_AT": "05-10-2026 16:00",
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "Oct User",
                "CONTACT": "6666666666",
                "FEEDER": "F-SAD-02",
                "CONS_CAT": "COM",
            }
        ],
    )

    with duckdb.connect(str(db)) as conn:
        load_targets(conn, targets)
        res1 = load_monthly_file(conn, apr_csv)
        assert res1["rows_read"] == 3
        assert res1["rows_loaded"] == 2
        assert res1["rows_rejected"] == 1
        assert res1["rows_read"] == res1["rows_loaded"] + res1["rows_rejected"]

        # Loading April a second time must skip and change nothing
        res_dup = load_monthly_file(conn, apr_csv)
        assert res_dup["status"] == "SKIPPED_DUPLICATE"
        assert conn.execute("SELECT COUNT(*) FROM stg_dockets").fetchone()[0] == 2

        build_warehouse(conn, parquet_dir=pq)
        apr_before = get_monthly_sop_statement(conn, "2026-04", group_by="category")

        # Load October 2026 and rebuild
        load_monthly_file(conn, oct_csv)
        build_warehouse(conn, parquet_dir=pq)
        apr_after = get_monthly_sop_statement(conn, "2026-04", group_by="category")

        pd.testing.assert_frame_equal(apr_before, apr_after)


def test_full_dataset_reconciliation_and_zero_pii_if_present() -> None:
    if not DB_PATH.exists() or not (RAW_DIR / "VUVL_dockets_2025_11.csv").exists():
        return
    with duckdb.connect(str(DB_PATH), read_only=True) as conn:
        totals = conn.execute(
            """
            SELECT SUM(rows_read), SUM(rows_loaded), SUM(rows_rejected)
            FROM ingestion_run_log
            WHERE status = 'SUCCESS'
            """
        ).fetchone()
        assert totals[0] == 36518
        assert totals[0] == totals[1] + totals[2]

        # Confirm zero PII columns in all tables
        tables = [r[0] for r in conn.execute("SHOW TABLES").fetchall()]
        for tbl in tables:
            cols = {r[0].upper() for r in conn.execute(f"DESCRIBE {tbl}").fetchall()}
            assert "CONSUMER_NAME" not in cols
            assert "CONTACT" not in cols

        # Confirm Parquet exports exist for every table
        for tbl in ("stg_dockets", "rejected_dockets", "ingestion_run_log", "dim_category", "dim_subdivision", "dim_calendar", "fact_complaints", "fact_feeder_events", "daily_complaints"):
            assert (PARQUET_DIR / f"{tbl}.parquet").exists()
