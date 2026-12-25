"""Generate deterministic synthetic CivicPulse demo data."""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "data" / "demo_raw"
RNG = random.Random(42)

FIELDS = [
    "DOCKET_NO", "LOGGED_AT", "CLOSED_AT", "NATURE", "SUBDIVISION",
    "STATUS", "MODE", "CONSUMER_NAME", "CONTACT", "FEEDER", "CONS_CAT",
]

TARGETS = [
    ("NO SUPPLY", 4, 24),
    ("LINE SNAPPED", 6, 24),
    ("TRANSFORMER", 24, 48),
    ("VOLTAGE", 240, 240),
    ("METER", 168, 360),
    ("STREET LIGHT", 72, 168),
]

SUBDIVISIONS = [
    "DHARAMPETH", "GANDHIBAGH", "MAHAL", "MANEWADA",
    "NANDANVAN", "SADAR", "SITABULDI", "TRIMURTI NAGAR",
    "KATOL", "SAONER", "UMRED", "BUTIBORI", "HINGNA", "KAMPTEE",
]

NATURES = [row[0] for row in TARGETS]
MODES = ["APP", "MISSED CALL", "CALL CENTRE", "SUBDIVISION"]
CONSUMER_CATEGORIES = ["RES", "COM", "AG", "IND", "UNKNOWN"]
FEEDERS = [f"DEMO-FEEDER-{i:02d}" for i in range(1, 16)]


def month_range(year, month):
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    return start, end


def make_row(number, logged, month_name):
    nature = RNG.choice(NATURES)
    subdivision = RNG.choice(SUBDIVISIONS)
    rural = subdivision in {"KATOL", "SAONER", "UMRED", "BUTIBORI", "HINGNA", "KAMPTEE"}

    status = RNG.choices(
        ["CLOSED", "IN PROGRESS", "OPEN"],
        weights=[78, 12, 10],
        k=1,
    )[0]

    closed = ""
    if status == "CLOSED":
        target = next(row[2 if rural else 1] for row in TARGETS if row[0] == nature)
        # Mix within-SLA and delayed restorations to make the dashboard useful.
        if RNG.random() < 0.72:
            hours = RNG.uniform(0.15, max(0.2, target * 0.9))
        else:
            hours = RNG.uniform(target * 1.05, target * 1.8)
        closed_at = logged + timedelta(hours=hours)

        # Keep closure timestamps inside the reporting period.
        if closed_at >= datetime(2026, 11, 1):
            closed_at = logged + timedelta(hours=1)
        closed = closed_at.strftime("%Y-%m-%d %H:%M:%S")

    # The August 2026 source is shifted by +05:30 in the real validator.
    raw_logged = logged
    if month_name == "2026_08":
        raw_logged = logged - timedelta(hours=5, minutes=30)

    return {
        "DOCKET_NO": f"DEMO-{month_name}-{number:05d}",
        "LOGGED_AT": raw_logged.strftime("%Y-%m-%d %H:%M:%S"),
        "CLOSED_AT": closed,
        "NATURE": nature,
        "SUBDIVISION": subdivision,
        "STATUS": status,
        "MODE": RNG.choice(MODES),
        "CONSUMER_NAME": "",
        "CONTACT": "",
        "FEEDER": RNG.choice(FEEDERS),
        "CONS_CAT": RNG.choice(CONSUMER_CATEGORIES),
    }


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    with (OUTPUT / "VUVL_dockets_targets.csv").open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["NATURE", "URBAN_HRS", "RURAL_HRS"])
        writer.writerows(TARGETS)

    with (OUTPUT / "planned_shutdowns.csv").open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["FEEDER", "START_AT", "END_AT", "REASON"])

    total = 0
    for year, month in [
        (2025, 11), (2025, 12),
        *[(2026, m) for m in range(1, 11)],
    ]:
        start, end = month_range(year, month)
        month_name = f"{year}_{month:02d}"
        path = OUTPUT / f"VUVL_dockets_{month_name}.csv"

        rows = []
        for number in range(1, 451):
            span_seconds = int((end - start).total_seconds())
            logged = start + timedelta(seconds=RNG.randrange(span_seconds))
            rows.append(make_row(number, logged, month_name))

        rows.sort(key=lambda row: row["LOGGED_AT"])

        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)

        total += len(rows)
        print(f"Created {path.name}: {len(rows)} synthetic rows")

    print(f"\nDone. Generated {total} synthetic complaint rows in {OUTPUT}")


if __name__ == "__main__":
    main()
