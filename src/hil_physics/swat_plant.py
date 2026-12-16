"""Run the specified tank mass balance or stream a SWaT CSV into SQLite."""

import argparse
from collections.abc import Generator, Mapping
import csv
import logging
import math
from pathlib import Path
import time
from typing import Any

from src.hil_physics.state import (
    DEFAULT_DB,
    StateStore,
    TagValue,
    utc_timestamp,
    validate_tag_value,
)


LOGGER = logging.getLogger(__name__)


class Plant:
    def __init__(self, store: StateStore, dt: float = 1.0):
        if not math.isfinite(dt) or dt <= 0:
            raise ValueError("Physics time step must be positive and finite")
        self.store = store
        self.dt = dt
        self.graph = store.graph

    def step(self) -> dict[str, TagValue]:
        with self.store.transaction() as connection:
            tags = self.store._read_values(connection)
            volumes = self.store._read_volumes(connection)
            capacities = {
                tank_id: float(tank["capacity_l"])
                for tank_id, tank in self.graph["storage_tanks"].items()
            }
            hours = self.dt / 3600.0

            def transfer(source: str | None, target: str | None, rate: float) -> float:
                requested_l = rate * hours * 1000.0
                available_l = volumes[source] if source is not None else requested_l
                space_l = capacities[target] - volumes[target] if target is not None else requested_l
                amount_l = max(0.0, min(requested_l, available_l, space_l))
                if source is not None:
                    volumes[source] -= amount_l
                if target is not None:
                    volumes[target] += amount_l
                return amount_l / (hours * 1000.0)

            def pump_rate(*pump_ids: str) -> float:
                total = 0.0
                for pump_id in pump_ids:
                    pump = self.graph["pumps"][pump_id]
                    if pump["flow_unit"] != "m3/h":
                        raise ValueError(f"Expected m3/h pump rate for {pump_id}")
                    if tags[pump_id] == 2:
                        total += float(pump["nominal_flow"])
                return total

            nominal = self.graph["nominal_sensor_values"]
            raw = transfer(
                None,
                "T-101",
                float(nominal["FIT-101"]) if tags["MV-101"] == 2 else 0.0,
            )
            transfer("T-601", "T-101", pump_rate("P-601"))
            p1 = transfer(
                "T-101",
                "T-301",
                pump_rate("P-101", "P-102") if tags["MV-201"] == 2 else 0.0,
            )

            chemical_tanks = {
                "T-201": ("P-201", "P-202"),
                "T-202": ("P-203", "P-204"),
                "T-203": ("P-205", "P-206", "P-207", "P-208"),
                "T-402": ("P-403", "P-404"),
            }
            for tank_id, pump_ids in chemical_tanks.items():
                for pump_id in pump_ids:
                    pump = self.graph["pumps"][pump_id]
                    if pump["flow_unit"] != "L/h":
                        raise ValueError(f"Expected L/h pump rate for {pump_id}")
                    rate = float(pump["nominal_flow"]) / 1000 if tags[pump_id] == 2 else 0.0
                    target = (
                        "T-301"
                        if pump_id in {"P-201", "P-202", "P-203", "P-204", "P-205", "P-206"}
                        and p1 > 0
                        else None
                    )
                    transfer(tank_id, target, rate)

            p3 = transfer(
                "T-301",
                "T-401",
                pump_rate("P-301", "P-302") if tags["MV-302"] == 2 else 0.0,
            )
            p4 = transfer("T-401", None, pump_rate("P-401", "P-402"))
            permeate_open = tags["MV-501"] == 2 or tags["MV-503"] == 2
            concentrate_open = tags["MV-502"] == 2 or tags["MV-504"] == 2
            p5 = (
                min(p4, pump_rate("P-501", "P-502"))
                if permeate_open and concentrate_open
                else 0.0
            )
            split = {
                edge["stream"]: float(edge["fraction"])
                for edge in self.graph["process_edges"]
                if edge.get("from") == "P5_split"
            }
            permeate = p5 * split["permeate"]
            concentrate = p5 * split["concentrate"]
            if tags["MV-501"] == 2:
                transfer(None, "T-601", permeate)
            if tags["MV-502"] == 2:
                transfer(None, "T-602", concentrate)
            backwash = transfer(
                "T-602",
                None,
                pump_rate("P-602") if tags["MV-301"] == 2 else 0.0,
            )
            transfer("T-603", None, pump_rate("P-603"))

            updates: dict[str, TagValue] = {
                "FIT-101": raw,
                "FIT-201": p1,
                "FIT-301": p3,
                "FIT-401": p4,
                "FIT-501": p5,
                "FIT-502": permeate,
                "FIT-503": concentrate,
                "FIT-504": float(nominal["FIT-504"]) if p5 > 0 else 0.0,
                "FIT-601": backwash,
            }

            def approach(current: float, target: float, step: float) -> float:
                if abs(target - current) <= step:
                    return target
                return current + step if target > current else current - step

            if p1 > 0:
                updates["AIT-201"] = approach(
                    float(tags["AIT-201"]),
                    260.0 if tags["P-201"] == 2 or tags["P-202"] == 2 else 200.0,
                    2.5,
                )
                updates["AIT-202"] = approach(
                    float(tags["AIT-202"]),
                    6.75 if tags["P-203"] == 2 or tags["P-204"] == 2 else 7.05,
                    0.02,
                )
                updates["AIT-203"] = approach(
                    float(tags["AIT-203"]),
                    360.0 if tags["P-205"] == 2 or tags["P-206"] == 2 else 310.0,
                    2.0,
                )
            if backwash > 0:
                updates["DPIT-301"] = max(0.95, float(tags["DPIT-301"]) - 2.0)
            elif p3 > 0:
                updates["DPIT-301"] = min(45.0, float(tags["DPIT-301"]) + 0.05)
            if p4 > 0:
                uv_on = tags["UV-401"] == 2
                updates["AIT-401"] = approach(float(tags["AIT-401"]), 0.12 if uv_on else 0.55, 0.01)
                updates["AIT-402"] = approach(float(tags["AIT-402"]), 250.0 if uv_on else 320.0, 1.5)
            if p5 > 0:
                updates["PIT-501"] = approach(float(tags["PIT-501"]), 250.0, 15.0)
                updates["PIT-502"] = approach(float(tags["PIT-502"]), 160.0, 10.0)
                updates["PIT-503"] = approach(float(tags["PIT-503"]), 240.0, 15.0)
                updates["AIT-501"] = approach(float(tags["AIT-501"]), float(updates.get("AIT-202", tags["AIT-202"])), 0.02)
                updates["AIT-502"] = approach(float(tags["AIT-502"]), 210.0, 1.0)
                updates["AIT-503"] = approach(float(tags["AIT-503"]), 220.0, 1.5)
                updates["AIT-504"] = approach(float(tags["AIT-504"]), 10.0, 0.2)
            elif float(tags["PIT-501"]) > 5.0:
                updates["PIT-501"] = approach(float(tags["PIT-501"]), 2.64, 25.0)
                updates["PIT-502"] = approach(float(tags["PIT-502"]), 0.0, 20.0)
                updates["PIT-503"] = approach(float(tags["PIT-503"]), 0.0, 25.0)
            for tank_id, tank in self.graph["storage_tanks"].items():
                volume = volumes[tank_id]
                if "level_tag" in tank:
                    updates[tank["level_tag"]] = (
                        volume / capacities[tank_id] * float(tank["height_mm"])
                    )
                elif "low_alarm_l" in tank:
                    updates[tank["level_switch"]] = (
                        2 if volume <= float(tank["low_alarm_l"]) else 1
                    )
                else:
                    level = volume / capacities[tank_id] * float(tank["height_mm"])
                    updates[tank["level_switch"]] = (
                        2
                        if level <= float(tank["low_mm"])
                        or level >= float(tank["high_mm"])
                        else 1
                    )
            self.store._write_values(connection, updates)
            connection.executemany(
                "UPDATE tank_volumes SET volume_l = ? WHERE tank_id = ?",
                [(volume, tank_id) for tank_id, volume in volumes.items()],
            )
            self.store._write_metadata(connection, {"timestamp": utc_timestamp()})
            tags.update(updates)
            return tags


def iter_csv_rows(
    path: str | Path, catalog: Mapping[str, Mapping[str, Any]]
) -> Generator[tuple[dict[str, TagValue], dict[str, str]], None, None]:
    path = Path(path)
    columns = {tag["dataset_column"].casefold(): tag_id for tag_id, tag in catalog.items()}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"{path}: CSV has missing or duplicate headers")
        mapped: dict[str, str] = {}
        metadata_columns: dict[str, str] = {}
        for column in reader.fieldnames:
            name = column.strip()
            normalized = name.replace("-", "").casefold()
            for suffix in (".pv", ".status", ".alarm"):
                if normalized.endswith(suffix):
                    normalized = normalized[: -len(suffix)]
                    break
            if normalized in columns:
                tag_id = columns[normalized]
                if tag_id in mapped:
                    raise ValueError(f"{path}: multiple columns map to {tag_id}")
                mapped[tag_id] = column
            elif name.casefold() in {"timestamp", "t_stamp"}:
                if "timestamp" in metadata_columns:
                    raise ValueError(f"{path}: multiple timestamp columns")
                metadata_columns["timestamp"] = column
            elif name.casefold() in {"normal/attack", "status"}:
                if "status" in metadata_columns:
                    raise ValueError(f"{path}: multiple status columns")
                metadata_columns["status"] = column
        if not mapped:
            raise ValueError(f"{path}: CSV contains no specified tag columns")
        missing = sorted(set(catalog) - set(mapped))
        if missing:
            LOGGER.warning(
                "%s: %d unspecified CSV tags retain their current values: %s",
                path,
                len(missing),
                ", ".join(missing),
            )
        for row in reader:
            if None in row:
                raise ValueError(f"{path}:{reader.line_num}: extra CSV fields")
            values: dict[str, TagValue] = {}
            for tag_id, column in mapped.items():
                raw = row[column]
                if raw is None or not raw.strip():
                    raise ValueError(f"{path}:{reader.line_num}: empty {column}")
                text = raw.strip()
                tag = catalog[tag_id]
                if tag["kind"].endswith("_switch") and text.casefold() in {
                    "active",
                    "inactive",
                }:
                    value: TagValue = 2 if text.casefold() == "active" else 1
                else:
                    try:
                        value = float(text)
                    except ValueError as error:
                        raise ValueError(
                            f"{path}:{reader.line_num}: invalid {column}: {text!r}"
                        ) from error
                values[tag_id] = validate_tag_value(catalog, tag_id, value)
            metadata = {}
            for key, column in metadata_columns.items():
                text = row[column]
                if text is None or not text.strip():
                    raise ValueError(f"{path}:{reader.line_num}: empty {column}")
                metadata[key] = text.strip()
            yield values, metadata


class CsvReplayer:
    """Stream mapped CSV rows; missing columns retain state and are reported."""

    def __init__(self, store: StateStore, path: str | Path):
        self.store = store
        self.path = Path(path)
        self._rows = iter_csv_rows(self.path, self.store.catalog)

    def step(self) -> bool:
        try:
            values, metadata = next(self._rows)
        except StopIteration:
            return False
        self.store.update_tags(values, metadata=metadata)
        return True

    def close(self) -> None:
        self._rows.close()


def _positive_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be positive and finite")
    return number


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("physics", "csv-replay"), required=True)
    parser.add_argument("--csv-file", type=Path)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--dt", type=_positive_number, default=1.0)
    parser.add_argument("--interval", type=_positive_number, default=1.0)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--loop", action="store_true", help="repeat CSV after EOF")
    args = parser.parse_args(argv)
    if args.mode == "csv-replay" and args.csv_file is None:
        parser.error("--csv-file is required in csv-replay mode")
    if args.steps is not None and args.steps <= 0:
        parser.error("--steps must be positive")
    if args.loop and args.mode != "csv-replay":
        parser.error("--loop is only available in csv-replay mode")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    store = StateStore(args.db)
    plant = Plant(store, args.dt) if args.mode == "physics" else None
    replayer = CsvReplayer(store, args.csv_file) if args.csv_file is not None else None
    interval = args.dt if plant is not None else args.interval
    deadline = time.monotonic()
    steps = 0
    try:
        while args.steps is None or steps < args.steps:
            if plant is not None:
                plant.step()
            elif replayer is not None and not replayer.step():
                if steps == 0:
                    raise ValueError(f"{args.csv_file}: CSV contains no data rows")
                if not args.loop:
                    LOGGER.info("CSV replay reached end of file")
                    break
                replayer.close()
                replayer = CsvReplayer(store, args.csv_file)
                if not replayer.step():
                    raise ValueError(f"{args.csv_file}: CSV contains no data rows")
            steps += 1
            if args.steps is not None and steps >= args.steps:
                break
            deadline += interval
            time.sleep(max(0.0, deadline - time.monotonic()))
    finally:
        if replayer is not None:
            replayer.close()


if __name__ == "__main__":
    main()
