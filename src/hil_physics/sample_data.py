"""Generate a small, synthetic 68-tag CSV for replay demonstrations."""

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.common.specs import load_tag_catalog


def write_sample(path: str | Path) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    catalog = load_tag_catalog()
    headers = ["Timestamp", *(tag["dataset_column"] for tag in catalog.values()), "Normal/Attack"]
    start = datetime(2026, 11, 10, 16, 0, tzinfo=timezone.utc)
    with destination.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=headers)
        writer.writeheader()
        for index in range(300):
            attack = index >= 200
            row: dict[str, int | float | str] = {
                tag["dataset_column"]: tag["initial_value"]
                for tag in catalog.values()
            }
            row["Timestamp"] = (start + timedelta(seconds=index)).isoformat().replace("+00:00", "Z")
            row["Normal/Attack"] = "Attack" if attack else "Normal"
            if attack:
                row[catalog["LIT-101"]["dataset_column"]] = 420.0
            writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write_sample(args.output)


if __name__ == "__main__":
    main()
