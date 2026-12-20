"""Unit tests for authoritative measures, feeder event clustering, and regulatory statements."""

from pathlib import Path

import duckdb
import pandas as pd

from src.ingestion import load_monthly_file, load_targets
from src.measures import (
    get_kpis,
    get_monthly_sop_statement,
    get_weekly_docket_position,
)
from src.pipeline import build_warehouse


def test_measures_feeder_events_and_weekly_conservation(tmp_path: Path) -> None:
    db = tmp_path / "measures.duckdb"
    pq = tmp_path / "parquet"

    targets = tmp_path / "VUVL_dockets_targets.csv"
    pd.DataFrame(
        [
            {"NATURE": "NO SUPPLY", "URBAN_HRS": 4, "RURAL_HRS": 24},
            {"NATURE": "VOLTAGE", "URBAN_HRS": 240, "RURAL_HRS": 240},
        ]
    ).to_csv(targets, index=False)

    # 3 NO SUPPLY dockets on F-SAD-01: first two within 20 min (Event 1), third 60 min later (Event 2)
    # Plus 1 planned shutdown docket that must be excluded from measures
    csv_path = tmp_path / "VUVL_dockets_2026_05.csv"
    pd.DataFrame(
        [
            {
                "DOCKET_NO": "D1",
                "LOGGED_AT": "04-05-2026 10:00",
                "CLOSED_AT": "04-05-2026 12:00",  # 2h (within 4h)
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "A",
                "CONTACT": "1",
                "FEEDER": "F-SAD-01",
                "CONS_CAT": "RES",
            },
            {
                "DOCKET_NO": "D2",
                "LOGGED_AT": "04-05-2026 10:20",
                "CLOSED_AT": "04-05-2026 12:20",  # 2h; median closure = 12:10 -> event dur = 2.17h (within 4h)
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "CALL CENTRE",
                "CONSUMER_NAME": "B",
                "CONTACT": "2",
                "FEEDER": "F-SAD-01",
                "CONS_CAT": "RES",
            },
            {
                "DOCKET_NO": "D3",
                "LOGGED_AT": "04-05-2026 11:20",
                "CLOSED_AT": "04-05-2026 17:20",  # 6h (late!)
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "C",
                "CONTACT": "3",
                "FEEDER": "F-SAD-01",
                "CONS_CAT": "RES",
            },
            {
                "DOCKET_NO": "D4",
                "LOGGED_AT": "05-05-2026 10:00",
                "CLOSED_AT": "",  # open
                "NATURE": "VOLTAGE",
                "SUBDIVISION": "UMRED",
                "STATUS": "OPEN",
                "MODE": "APP",
                "CONSUMER_NAME": "D",
                "CONTACT": "4",
                "FEEDER": "",
                "CONS_CAT": "AG",
            },
            {
                "DOCKET_NO": "D5_SHUTDOWN",
                "LOGGED_AT": "06-05-2026 10:00",
                "CLOSED_AT": "06-05-2026 18:00",
                "NATURE": "NO SUPPLY",
                "SUBDIVISION": "SADAR",
                "STATUS": "CLOSED",
                "MODE": "APP",
                "CONSUMER_NAME": "E",
                "CONTACT": "5",
                "FEEDER": "F-SHUT-01",
                "CONS_CAT": "RES",
            },
        ]
    ).to_csv(csv_path, index=False)

    sh_csv = tmp_path / "planned_shutdowns.csv"
    pd.DataFrame(
        [
            {
                "FEEDER": "F-SHUT-01",
                "START_AT": "06-05-2026 09:00",
                "END_AT": "06-05-2026 19:00",
                "REASON": "Tree trimming",
            }
        ]
    ).to_csv(sh_csv, index=False)

    with duckdb.connect(str(db)) as conn:
        load_targets(conn, targets)
        from src.ingestion import load_planned_shutdowns

        windows = load_planned_shutdowns(conn, sh_csv)
        load_monthly_file(conn, csv_path, shutdown_windows=windows)
        build_warehouse(conn, parquet_dir=pq)

        # Docket KPIs exclude planned shutdown D5_SHUTDOWN -> 4 dockets (2 within, 1 late, 1 open)
        k_doc = get_kpis(conn, unit="dockets")
        assert k_doc["volume"] == 4
        assert k_doc["closed_count"] == 3
        assert k_doc["open_backlog"] == 1
        assert k_doc["median_hours"] == 2.0
        assert k_doc["pct_within_sop"] == 50.0  # 2 / 4 = 50.0%

        # Event KPIs -> 2 events on F-SAD-01 (1 within 4h, 1 late 6h)
        k_ev = get_kpis(conn, unit="events")
        assert k_ev["volume"] == 2
        assert k_ev["pct_within_sop"] == 50.0

        # Monthly statement arithmetic: Received = Within + Late + Pending
        stmt = get_monthly_sop_statement(conn, "2026-05", group_by="category")
        for _, r in stmt.iterrows():
            assert r["Received"] == r["Within std."] + r["Late"] + r["Pending"]

        # Weekly conservation: Brought fwd + Logged - Closed == Pending
        wk = get_weekly_docket_position(conn, "2026-05-10")
        for _, r in wk.iterrows():
            assert r["Brought fwd"] + r["Logged"] - r["Closed"] == r["Pending"]

            assert k_doc["p90_hours"] == 5.2
            assert k_doc["median_hours"] == 2.0