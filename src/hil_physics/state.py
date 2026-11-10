"""SQLite-backed shared plant state."""

from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import sqlite3
import struct
from typing import Any

from src.common.specs import load_process_graph, load_tag_catalog


TagValue = int | float
DEFAULT_DB = Path(os.environ.get("SWAT_STATE_DB", str(Path("data") / "swat_state.sqlite3")))


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Observation:
    value: TagValue
    quality: str
    source: str
    observed_at: str


def validate_tag_value(
    catalog: Mapping[str, Mapping[str, Any]], tag_id: str, value: TagValue
) -> TagValue:
    if tag_id not in catalog:
        raise ValueError(f"Unknown tag: {tag_id}")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Non-numeric value for {tag_id}: {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"Non-finite value for {tag_id}: {value!r}")
    if catalog[tag_id]["data_type"] == "uint16":
        if value not in (1, 2):
            raise ValueError(f"{tag_id} must have state code 1 or 2")
        return int(value)
    try:
        struct.pack("<f", value)
    except (OverflowError, struct.error) as error:
        raise ValueError(f"Value outside float32 range for {tag_id}: {value!r}") from error
    return float(value)


class StateStore:
    """Persist tag values, tank volumes and operator metadata across processes."""

    def __init__(self, path: str | Path = DEFAULT_DB):
        self.path = Path(path)
        self.catalog = load_tag_catalog()
        self.graph = load_process_graph()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10.0)

    def _initial_volumes(self) -> dict[str, float]:
        volumes = {}
        for tank_id, tank in self.graph["storage_tanks"].items():
            capacity = float(tank["capacity_l"])
            if "level_tag" in tank:
                level = float(self.catalog[tank["level_tag"]]["initial_value"])
                volumes[tank_id] = capacity * level / float(tank["height_mm"])
            elif "low_alarm_l" in tank:
                volumes[tank_id] = capacity
            else:
                initial = self.catalog[tank["level_switch"]]["initial_state"]
                if initial == "HIGH":
                    level = float(tank["high_mm"])
                elif initial == "LOW":
                    level = float(tank["low_mm"])
                elif initial == "Normal":
                    level = (float(tank["low_mm"]) + float(tank["high_mm"])) / 2
                else:
                    raise ValueError(f"Unsupported initial switch state for {tank_id}")
                volumes[tank_id] = capacity * level / float(tank["height_mm"])
        return volumes

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            with connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS tags "
                    "(tag_id TEXT PRIMARY KEY, value REAL NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS tank_volumes "
                    "(tank_id TEXT PRIMARY KEY, volume_l REAL NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS metadata "
                    "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS observations "
                    "(tag_id TEXT PRIMARY KEY, value REAL NOT NULL, "
                    "quality TEXT NOT NULL, source TEXT NOT NULL, observed_at TEXT NOT NULL)"
                )
                connection.executemany(
                    "INSERT OR IGNORE INTO tags (tag_id, value) VALUES (?, ?)",
                    [
                        (tag_id, tag["initial_value"])
                        for tag_id, tag in self.catalog.items()
                    ],
                )
                connection.executemany(
                    "INSERT OR IGNORE INTO tank_volumes (tank_id, volume_l) "
                    "VALUES (?, ?)",
                    list(self._initial_volumes().items()),
                )
                connection.executemany(
                    "INSERT OR IGNORE INTO observations "
                    "(tag_id, value, quality, source, observed_at) VALUES (?, ?, ?, ?, ?)",
                    [
                        (tag_id, tag["initial_value"], "Uninitialized", "", "")
                        for tag_id, tag in self.catalog.items()
                    ],
                )
                connection.executemany(
                    "INSERT OR IGNORE INTO metadata (key, value) VALUES (?, ?)",
                    [
                        ("timestamp", utc_timestamp()),
                        ("status", "Normal"),
                        ("plant_mode", "Auto"),
                        ("running", "0"),
                        ("ids_alert", "0"),
                        ("last_poll", ""),
                        ("alarm_latch:FIT-502", "HH"),
                    ],
                )

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                yield connection

    def _read_values(self, connection: sqlite3.Connection) -> dict[str, TagValue]:
        rows = dict(connection.execute("SELECT tag_id, value FROM tags"))
        if set(rows) != set(self.catalog):
            raise RuntimeError("SQLite tag catalog does not match the specification")
        return {
            tag_id: int(rows[tag_id]) if tag["data_type"] == "uint16" else float(rows[tag_id])
            for tag_id, tag in self.catalog.items()
        }

    def _read_volumes(self, connection: sqlite3.Connection) -> dict[str, float]:
        rows = dict(connection.execute("SELECT tank_id, volume_l FROM tank_volumes"))
        if set(rows) != set(self.graph["storage_tanks"]):
            raise RuntimeError("SQLite tank catalog does not match the specification")
        return {tank_id: float(volume) for tank_id, volume in rows.items()}

    def snapshot(self) -> dict[str, TagValue]:
        with closing(self._connect()) as connection:
            return self._read_values(connection)

    def tank_volumes(self) -> dict[str, float]:
        with closing(self._connect()) as connection:
            return self._read_volumes(connection)

    def metadata(self) -> dict[str, str]:
        with closing(self._connect()) as connection:
            return dict(connection.execute("SELECT key, value FROM metadata"))

    def _validate_tag_value(self, tag_id: str, value: TagValue) -> TagValue:
        return validate_tag_value(self.catalog, tag_id, value)

    def observation_snapshot(self) -> tuple[dict[str, Observation], dict[str, str]]:
        with closing(self._connect()) as connection:
            connection.execute("BEGIN")
            rows = list(
                connection.execute(
                    "SELECT tag_id, value, quality, source, observed_at FROM observations"
                )
            )
            metadata = dict(connection.execute("SELECT key, value FROM metadata"))
        if {row[0] for row in rows} != set(self.catalog):
            raise RuntimeError("SQLite observation catalog does not match the specification")
        observations = {
            tag_id: Observation(
                int(value) if self.catalog[tag_id]["data_type"] == "uint16" else float(value),
                quality,
                source,
                observed_at,
            )
            for tag_id, value, quality, source, observed_at in rows
        }
        return observations, metadata

    def observations(self) -> dict[str, Observation]:
        return self.observation_snapshot()[0]

    def publish_observations(
        self,
        values: Mapping[str, tuple[TagValue, str, str]],
        unavailable: set[str],
        timestamp: str,
    ) -> None:
        if not timestamp:
            raise ValueError("Observation timestamp must not be empty")
        if set(values) & unavailable or not unavailable <= set(self.catalog):
            raise ValueError("Invalid or overlapping unavailable observations")
        rows = []
        for tag_id, (value, source, quality) in values.items():
            if source not in {"Modbus", "CIP"} or quality not in {"Good", "Degraded"}:
                raise ValueError(f"Invalid observation source or quality for {tag_id}")
            rows.append((self._validate_tag_value(tag_id, value), quality, source, timestamp, tag_id))
        with self.transaction() as connection:
            connection.executemany(
                "UPDATE observations SET value = ?, quality = ?, source = ?, observed_at = ? "
                "WHERE tag_id = ?",
                rows,
            )
            connection.executemany(
                "UPDATE observations SET quality = 'Unavailable' WHERE tag_id = ?",
                [(tag_id,) for tag_id in unavailable],
            )
            self._write_metadata(connection, {"last_poll": timestamp})

    def _write_values(
        self, connection: sqlite3.Connection, values: Mapping[str, TagValue]
    ) -> None:
        validated = [
            (self._validate_tag_value(tag_id, value), tag_id)
            for tag_id, value in values.items()
        ]
        connection.executemany("UPDATE tags SET value = ? WHERE tag_id = ?", validated)

    @staticmethod
    def _write_metadata(connection: sqlite3.Connection, values: Mapping[str, str]) -> None:
        if any(not isinstance(key, str) or not isinstance(value, str) for key, value in values.items()):
            raise ValueError("Metadata keys and values must be strings")
        connection.executemany(
            "INSERT INTO metadata (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            list(values.items()),
        )

    def update_tags(
        self,
        values: Mapping[str, TagValue],
        *,
        metadata: Mapping[str, str] | None = None,
    ) -> None:
        with self.transaction() as connection:
            self._write_values(connection, values)
            if metadata is not None:
                self._write_metadata(connection, metadata)

    def update_tags_if_auto_running(self, values: Mapping[str, TagValue]) -> bool:
        with self.transaction() as connection:
            metadata = dict(connection.execute("SELECT key, value FROM metadata"))
            if metadata["plant_mode"] != "Auto" or metadata["running"] != "1":
                return False
            self._write_values(connection, values)
            return True

    def update_tank_volumes(self, volumes: Mapping[str, float]) -> None:
        validated = []
        for tank_id, volume in volumes.items():
            if tank_id not in self.graph["storage_tanks"]:
                raise ValueError(f"Unknown tank: {tank_id}")
            capacity = self.graph["storage_tanks"][tank_id]["capacity_l"]
            if not isinstance(volume, (int, float)) or not math.isfinite(volume):
                raise ValueError(f"Invalid volume for {tank_id}: {volume!r}")
            if not 0 <= volume <= capacity:
                raise ValueError(f"Volume outside tank capacity for {tank_id}")
            validated.append((float(volume), tank_id))
        with self.transaction() as connection:
            connection.executemany(
                "UPDATE tank_volumes SET volume_l = ? WHERE tank_id = ?", validated
            )
