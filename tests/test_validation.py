"""Unit tests for every validation rule, normalization, timezone fix, and PII stripping."""

from datetime import datetime

import pandas as pd
import pytest

from src.validation import validate_and_normalize


def _make_df(rows: list[dict]) -> pd.DataFrame:
    base = {
        "DOCKET_NO": "VU900001",
        "LOGGED_AT": "10-01-2026 10:00",
        "CLOSED_AT": "10-01-2026 12:00",
        "NATURE": "NO SUPPLY",
        "SUBDIVISION": "DHARAMPETH",
        "STATUS": "CLOSED",
        "MODE": "APP",
        "CONSUMER_NAME": "Asha K.",
        "CONTACT": "9876543210",
        "FEEDER": "F-DHA-01",
        "CONS_CAT": "RES",
    }
    records = [{**base, **r} for r in rows]
    return pd.DataFrame(records)


def test_pii_is_stripped_from_both_valid_and_rejected() -> None:
    df = _make_df(
        [
            {"DOCKET_NO": "VU1"},
            {"DOCKET_NO": "VU2", "NATURE": "TEST"},
        ]
    )
    valid, rejects = validate_and_normalize(df, "VUVL_dockets_2026_01.csv")
    assert len(valid) == 1
    assert len(rejects) == 1
    for col in ("CONSUMER_NAME", "CONTACT", "consumer_name", "contact"):
        assert col not in valid.columns
        assert col not in rejects.columns
    assert "9876543210" not in valid.to_string()
    assert "Asha K." not in rejects.to_string()


@pytest.mark.parametrize(
    "override,expected_code",
    [
        ({"DOCKET_NO": ""}, "ERR_NULL_REQUIRED"),
        ({"NATURE": "TEST"}, "ERR_TEST_RECORD"),
        ({"NATURE": "BILLING"}, "ERR_OUT_OF_SCOPE_NATURE"),
        ({"NATURE": "NEW CONNECTION"}, "ERR_OUT_OF_SCOPE_NATURE"),
        ({"NATURE": "SOLAR SUBSIDY"}, "ERR_UNKNOWN_CATEGORY"),
        ({"SUBDIVISION": "MARS COLONY"}, "ERR_UNKNOWN_SUBDIVISION"),
        ({"LOGGED_AT": "not-a-date"}, "ERR_INVALID_TIMESTAMP"),
        ({"CLOSED_AT": "bad-date"}, "ERR_INVALID_TIMESTAMP"),
        ({"STATUS": "PENDING_X"}, "ERR_INVALID_STATUS"),
        ({"STATUS": "CLOSED", "CLOSED_AT": ""}, "ERR_INVALID_STATUS"),
        ({"STATUS": "OPEN", "CLOSED_AT": "10-01-2026 12:00"}, "ERR_INVALID_STATUS"),
        ({"LOGGED_AT": "10-01-2026 12:00", "CLOSED_AT": "10-01-2026 10:00"}, "ERR_CLOSED_BEFORE_LOGGED"),
    ],
)
def test_all_rejection_reason_codes(override: dict, expected_code: str) -> None:
    df = _make_df([override])
    valid, rejects = validate_and_normalize(df, "VUVL_dockets_2026_01.csv")
    assert len(valid) == 0
    assert len(rejects) == 1
    assert rejects.iloc[0]["reason_code"] == expected_code


def test_test_row_does_not_shadow_valid_duplicate_docket() -> None:
    df = _make_df(
        [
            {"DOCKET_NO": "VU555", "NATURE": "TEST"},
            {"DOCKET_NO": "VU555", "NATURE": "No Supply - Area", "MODE": "CALL CENTRE"},
        ]
    )
    valid, rejects = validate_and_normalize(df, "VUVL_dockets_2026_01.csv")
    assert len(valid) == 1
    assert valid.iloc[0]["docket_no"] == "VU555"
    assert valid.iloc[0]["nature_canonical"] == "NO SUPPLY"
    assert len(rejects) == 1
    assert rejects.iloc[0]["reason_code"] == "ERR_TEST_RECORD"


def test_duplicate_docket_across_modes_is_rejected_once() -> None:
    df = _make_df(
        [
            {"DOCKET_NO": "VU777", "MODE": "APP"},
            {"DOCKET_NO": "VU777", "MODE": "MISSED CALL"},
        ]
    )
    valid, rejects = validate_and_normalize(df, "VUVL_dockets_2026_01.csv")
    assert len(valid) == 1
    assert len(rejects) == 1
    assert rejects.iloc[0]["reason_code"] == "ERR_DUPLICATE_DOCKET"


def test_multi_date_formats_and_blank_subdivision_and_aug_ist_shift() -> None:
    df = _make_df(
        [
            {
                "DOCKET_NO": "VU801",
                "LOGGED_AT": "01/08/26 02:30 AM",
                "CLOSED_AT": "2026-08-01T04:00:00",
                "SUBDIVISION": "",
                "CONS_CAT": "",
            }
        ]
    )
    valid, rejects = validate_and_normalize(df, "VUVL_dockets_2026_08.csv")
    assert len(rejects) == 0
    row = valid.iloc[0]
    assert row["subdivision_canonical"] == "UNALLOCATED"
    assert row["cons_cat"] == "UNKNOWN"
    assert row["tz_adjusted"]
    assert row["logged_at"].to_pydatetime() == datetime(2026, 8, 1, 8, 0)
    assert row["closed_at"].to_pydatetime() == datetime(2026, 8, 1, 9, 30)


def test_planned_shutdown_window_flags_docket() -> None:
    df = _make_df([{"DOCKET_NO": "VU901", "FEEDER": "F-HIN-04", "LOGGED_AT": "10-01-2026 10:00"}])
    windows = [("F-HIN-04", datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 13, 0))]
    valid, _ = validate_and_normalize(df, "VUVL_dockets_2026_01.csv", shutdown_windows=windows)
    assert bool(valid.iloc[0]["is_planned_shutdown"]) is True
