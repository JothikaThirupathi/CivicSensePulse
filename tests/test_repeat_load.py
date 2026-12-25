
"""Test that loading the same monthly CSV twice does not change row counts."""

from pathlib import Path

import duckdb
import pandas as pd

from src.ingestion import load_monthly_file


def test_loading_same_month_twice_keeps_row_count_unchanged(tmp_path: Path):
    csv_path = tmp_path / "VUVL_dockets_2026_04.csv"
    db_path = tmp_path / "repeat_load.duckdb"

    # Create a small synthetic monthly dataset.
    df = pd.DataFrame(
        [
            {
                "DOCKET_NO": "TEST001",
                "LOGGED_AT": "10-04-2026 10:00",
                "CLOSED_AT": "10-04-2026 12:00",
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "",
                "CONTACT": "",
                "FEEDER": "F-SAD-01",
                "CONS_CAT": "RES",
            },
            {
                "DOCKET_NO": "TEST002",
                "LOGGED_AT": "10-04-2026 11:00",
                "CLOSED_AT": "",
                "NATURE": "VOLTAGE",
                "SUBDIVISION": "UMRED",
                "STATUS": "OPEN",
                "MODE": "CALL CENTRE",
                "CONSUMER_NAME": "",
                "CONTACT": "",
                "FEEDER": "",
                "CONS_CAT": "AG",
            },
        ]
    )
    df.to_csv(csv_path, index=False)

    with duckdb.connect(str(db_path)) as conn:
        # First load.
        first_result = load_monthly_file(conn, csv_path)
        count_after_first_load = conn.execute(
            "SELECT COUNT(*) FROM stg_dockets"
        ).fetchone()[0]

        # Second load of exactly the same file.
        second_result = load_monthly_file(conn, csv_path)
        count_after_second_load = conn.execute(
            "SELECT COUNT(*) FROM stg_dockets"
        ).fetchone()[0]

        print(f"Rows after first load: {count_after_first_load}")
        print(f"Rows after second load: {count_after_second_load}")

        assert first_result["status"] == "SUCCESS"
        assert second_result["status"] == "SKIPPED_DUPLICATE"
        assert count_after_first_load == count_after_second_load
