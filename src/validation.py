"""Schema validation, privacy stripping, normalization, and reason-coded rejection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable

import pandas as pd
import pandera.pandas as pa
from pandera.pandas import Check, Column, DataFrameSchema

from src.config import (
    IST_OFFSET_MINUTES,
    NATURE_CANONICAL_MAP,
    OUT_OF_SCOPE_NATURES,
    PII_COLUMNS,
    REQUIRED_RAW_COLUMNS,
    SUBDIVISION_CANONICAL_MAP,
    TIMESTAMP_FORMATS,
    UTC_SHIFT_FILES,
    VALID_CONS_CATS,
    VALID_MODES,
    VALID_STATUSES,
)

# Formal Pandera schema enforced on all staged records prior to DuckDB load
STAGED_DOCKET_SCHEMA = DataFrameSchema(
    columns={
        "docket_no": Column(str, checks=Check.str_length(min_value=1), nullable=False, unique=True),
        "logged_at": Column("datetime64[ns]", nullable=False),
        "closed_at": Column("datetime64[ns]", nullable=True),
        "logged_date": Column(object, nullable=False),
        "logged_month": Column(str, checks=Check.str_matches(r"^\d{4}-\d{2}$"), nullable=False),
        "nature_raw": Column(str, nullable=False),
        "nature_canonical": Column(
            str,
            checks=Check.isin(
                ["NO SUPPLY", "LINE SNAPPED", "TRANSFORMER", "VOLTAGE", "METER", "STREET LIGHT"]
            ),
            nullable=False,
        ),
        "subdivision_raw": Column(str, nullable=False),
        "subdivision_canonical": Column(
            str,
            checks=Check.isin(sorted(set(SUBDIVISION_CANONICAL_MAP.values()))),
            nullable=False,
        ),
        "status": Column(str, checks=Check.isin(sorted(VALID_STATUSES)), nullable=False),
        "mode": Column(str, checks=Check.isin(sorted(VALID_MODES)), nullable=False),
        "feeder_code": Column(str, nullable=True),
        "cons_cat": Column(str, checks=Check.isin(sorted(VALID_CONS_CATS)), nullable=False),
        "is_planned_shutdown": Column(bool, nullable=False),
        "tz_adjusted": Column(bool, nullable=False),
        "source_file": Column(str, nullable=False),
        "ingested_at": Column("datetime64[ns]", nullable=False),
    },
    strict=True,
)


def parse_timestamp(raw_value: str) -> datetime | None:
    """Parse a raw timestamp string against all client-observed formats."""
    text = (raw_value or "").strip()
    if not text:
        return None
    for fmt in TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def validate_raw_header(columns: Iterable[str]) -> list[str]:
    """Return missing required column names from a raw CSV header."""
    col_set = {c.strip() for c in columns}
    return [col for col in REQUIRED_RAW_COLUMNS if col not in col_set]


def strip_pii(df: pd.DataFrame) -> pd.DataFrame:
    """Immediately remove consumer names and phone numbers so PII never leaves raw files."""
    cols_to_drop = [c for c in PII_COLUMNS if c in df.columns]
    return df.drop(columns=cols_to_drop)


def validate_and_normalize(
    raw_df: pd.DataFrame,
    source_file: str,
    existing_dockets: set[str] | None = None,
    shutdown_windows: list[tuple[str, datetime, datetime]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate raw complaint rows, apply documented fixes, and separate rejects.

    Never silently discards invalid rows; every input row maps to either
    valid_df (stg_dockets) or rejects_df (rejected_dockets).
    """
    missing_cols = validate_raw_header(raw_df.columns)
    if missing_cols:
        raise ValueError(f"Missing required columns in {source_file}: {missing_cols}")

    # Drop PII immediately on entry
    df = strip_pii(raw_df).fillna("")
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    apply_ist_shift = source_file in UTC_SHIFT_FILES
    seen_dockets: set[str] = set(existing_dockets or set())
    shutdowns = shutdown_windows or []

    valid_rows: list[dict] = []
    reject_rows: list[dict] = []

    def _reject(row_num: int, row: dict, code: str, detail: str) -> None:
        reject_rows.append(
            {
                "reject_id": f"{source_file}::{row_num}",
                "source_file": source_file,
                "row_num": row_num,
                "docket_no": str(row.get("DOCKET_NO", "")).strip() or None,
                "logged_at_raw": str(row.get("LOGGED_AT", "")).strip() or None,
                "closed_at_raw": str(row.get("CLOSED_AT", "")).strip() or None,
                "nature_raw": str(row.get("NATURE", "")).strip() or None,
                "subdivision_raw": str(row.get("SUBDIVISION", "")).strip() or None,
                "status_raw": str(row.get("STATUS", "")).strip() or None,
                "mode_raw": str(row.get("MODE", "")).strip() or None,
                "feeder_raw": str(row.get("FEEDER", "")).strip() or None,
                "cons_cat_raw": str(row.get("CONS_CAT", "")).strip() or None,
                "reason_code": code,
                "reason_detail": detail,
                "rejected_at": now_utc,
            }
        )

    for idx, row in enumerate(df.to_dict(orient="records"), start=1):
        docket_no = str(row.get("DOCKET_NO", "")).strip()
        logged_raw = str(row.get("LOGGED_AT", "")).strip()
        closed_raw = str(row.get("CLOSED_AT", "")).strip()
        nature_raw = str(row.get("NATURE", "")).strip()
        subdivision_raw = str(row.get("SUBDIVISION", "")).strip()
        status_raw = str(row.get("STATUS", "")).strip()
        mode_raw = str(row.get("MODE", "")).strip()
        feeder_raw = str(row.get("FEEDER", "")).strip()
        cons_cat_raw = str(row.get("CONS_CAT", "")).strip()

        # 1. Required fields
        if not all([docket_no, logged_raw, nature_raw, status_raw, mode_raw]):
            _reject(idx, row, "ERR_NULL_REQUIRED", "Missing required DOCKET_NO, LOGGED_AT, NATURE, STATUS, or MODE.")
            continue

        # 2. Test & Out-of-scope records checked BEFORE deduplication so TEST rows never shadow real dockets
        nature_upper = nature_raw.upper()
        if nature_upper == "TEST":
            _reject(idx, row, "ERR_TEST_RECORD", "Row marked as TEST in NATURE.")
            continue

        nature_canon = NATURE_CANONICAL_MAP.get(nature_upper)
        if nature_canon is None:
            _reject(idx, row, "ERR_UNKNOWN_CATEGORY", f"Unrecognized NATURE value: {nature_raw!r}.")
            continue

        if nature_canon in OUT_OF_SCOPE_NATURES:
            _reject(idx, row, "ERR_OUT_OF_SCOPE_NATURE", f"Out-of-scope category {nature_canon} excluded per BRD 5.2.")
            continue

        # 3. Subdivision normalization (blank -> UNALLOCATED per BRD Rule 5)
        sub_canon = SUBDIVISION_CANONICAL_MAP.get(subdivision_raw.upper())
        if sub_canon is None:
            _reject(idx, row, "ERR_UNKNOWN_SUBDIVISION", f"Unrecognized SUBDIVISION value: {subdivision_raw!r}.")
            continue

        # 4. Timestamp parsing & UTC->IST correction for August 2026
        logged_dt = parse_timestamp(logged_raw)
        if logged_dt is None:
            _reject(idx, row, "ERR_INVALID_TIMESTAMP", f"Unparseable LOGGED_AT: {logged_raw!r}.")
            continue

        closed_dt: datetime | None = None
        if closed_raw:
            closed_dt = parse_timestamp(closed_raw)
            if closed_dt is None:
                _reject(idx, row, "ERR_INVALID_TIMESTAMP", f"Unparseable CLOSED_AT: {closed_raw!r}.")
                continue

        if apply_ist_shift:
            delta = timedelta(minutes=IST_OFFSET_MINUTES)
            logged_dt = logged_dt + delta
            if closed_dt is not None:
                closed_dt = closed_dt + delta

        # 5. Status & logical consistency
        status_norm = status_raw.upper()
        if status_norm not in VALID_STATUSES:
            _reject(idx, row, "ERR_INVALID_STATUS", f"Unrecognized STATUS: {status_raw!r}.")
            continue
        if status_norm == "CLOSED" and closed_dt is None:
            _reject(idx, row, "ERR_INVALID_STATUS", "STATUS is CLOSED but CLOSED_AT is blank.")
            continue
        if status_norm != "CLOSED" and closed_dt is not None:
            _reject(idx, row, "ERR_INVALID_STATUS", f"STATUS is {status_norm} but CLOSED_AT is populated.")
            continue
        if closed_dt is not None and closed_dt < logged_dt:
            _reject(idx, row, "ERR_CLOSED_BEFORE_LOGGED", f"CLOSED_AT ({closed_dt}) precedes LOGGED_AT ({logged_dt}).")
            continue

        # 6. Duplicate docket check (BRD Rule 7: multi-mode complaints share DOCKET_NO)
        if docket_no in seen_dockets:
            _reject(idx, row, "ERR_DUPLICATE_DOCKET", f"Duplicate DOCKET_NO {docket_no} (already staged).")
            continue
        seen_dockets.add(docket_no)

        mode_norm = mode_raw.upper()
        if mode_norm not in VALID_MODES:
            mode_norm = mode_raw.upper()

        cons_cat_norm = cons_cat_raw.upper() if cons_cat_raw else "UNKNOWN"
        if cons_cat_norm not in VALID_CONS_CATS:
            cons_cat_norm = "UNKNOWN"

        feeder_code = feeder_raw.upper() if feeder_raw else None
        is_shutdown = False
        if feeder_code and shutdowns:
            for sh_feeder, sh_start, sh_end in shutdowns:
                if sh_feeder == feeder_code and sh_start <= logged_dt <= sh_end:
                    is_shutdown = True
                    break

        valid_rows.append(
            {
                "docket_no": docket_no,
                "logged_at": logged_dt,
                "closed_at": closed_dt,
                "logged_date": logged_dt.date(),
                "logged_month": logged_dt.strftime("%Y-%m"),
                "nature_raw": nature_raw,
                "nature_canonical": nature_canon,
                "subdivision_raw": subdivision_raw,
                "subdivision_canonical": sub_canon,
                "status": status_norm,
                "mode": mode_norm,
                "feeder_code": feeder_code,
                "cons_cat": cons_cat_norm,
                "is_planned_shutdown": is_shutdown,
                "tz_adjusted": apply_ist_shift,
                "source_file": source_file,
                "ingested_at": now_utc,
            }
        )

    valid_cols = list(STAGED_DOCKET_SCHEMA.columns.keys())
    valid_df = pd.DataFrame(valid_rows, columns=valid_cols)
    if not valid_df.empty:
        valid_df["logged_at"] = pd.to_datetime(valid_df["logged_at"])
        valid_df["closed_at"] = pd.to_datetime(valid_df["closed_at"])
        valid_df["ingested_at"] = pd.to_datetime(valid_df["ingested_at"])
        valid_df["is_planned_shutdown"] = valid_df["is_planned_shutdown"].astype(bool)
        valid_df["tz_adjusted"] = valid_df["tz_adjusted"].astype(bool)
        valid_df = STAGED_DOCKET_SCHEMA.validate(valid_df)

    reject_cols = [
        "reject_id",
        "source_file",
        "row_num",
        "docket_no",
        "logged_at_raw",
        "closed_at_raw",
        "nature_raw",
        "subdivision_raw",
        "status_raw",
        "mode_raw",
        "feeder_raw",
        "cons_cat_raw",
        "reason_code",
        "reason_detail",
        "rejected_at",
    ]
    rejects_df = pd.DataFrame(reject_rows, columns=reject_cols)
    return valid_df, rejects_df
