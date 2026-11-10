"""Expose network-observed SWaT state and log it at 1 Hz."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import csv
from dataclasses import replace
from datetime import datetime, timezone
import logging
import math
from pathlib import Path
import sqlite3
import threading
from collections.abc import Mapping
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
import uvicorn

from src.common.modbus import ModbusException, write_multiple_registers, write_single_register
from src.common.specs import load_network_topology, load_register_map
from src.hil_physics.state import DEFAULT_DB, Observation, StateStore, TagValue, utc_timestamp


LOGGER = logging.getLogger(__name__)
DEFAULT_LOG = Path("logs") / "swat_live_dataset.csv"
ACTUATOR_KINDS = {"pump", "motorized_valve", "uv_unit"}


class ControlRequest(BaseModel):
    command: Literal["Start", "Stop", "Auto", "Manual", "Reset", "SetActuator"]
    plant_mode: Literal["Auto", "Manual"] | None = None
    tag_id: str | None = None
    value: int | None = None


class Historian:
    def __init__(
        self,
        store: StateStore,
        *,
        log_path: str | Path = DEFAULT_LOG,
        peers: Mapping[str, tuple[str, int]] | None = None,
        stale_after: float = 3.0,
    ):
        if not math.isfinite(stale_after) or stale_after <= 0:
            raise ValueError("Stale observation threshold must be positive and finite")
        self.store = store
        self.log_path = Path(log_path)
        self.stale_after = stale_after
        topology = load_network_topology()
        self.peers = {
            plc_id: (address, 502)
            for plc_id, address in topology["primary_container_ips"].items()
            if plc_id.startswith("PLC")
        }
        if peers:
            self.peers.update(peers)
        self.plcs = load_register_map()["plcs"]
        self.logging_error: str | None = None
        self._control_lock = threading.Lock()

    def _freshness(self, observations: dict[str, Observation]) -> dict[str, Observation]:
        now = datetime.now(timezone.utc)
        result = {}
        for tag_id, observation in observations.items():
            if observation.quality in {"Good", "Degraded"} and observation.observed_at:
                try:
                    observed = datetime.fromisoformat(observation.observed_at.replace("Z", "+00:00"))
                    if observed.tzinfo is None:
                        raise ValueError("observation timestamp has no timezone")
                    age = (now - observed).total_seconds()
                except ValueError as error:
                    LOGGER.error("Invalid observation timestamp for %s: %s", tag_id, error)
                    result[tag_id] = replace(observation, quality="Stale")
                    continue
                if age > self.stale_after:
                    observation = replace(observation, quality="Stale")
            result[tag_id] = observation
        return result

    def _alarm(self, tag_id: str, observation: Observation, metadata: Mapping[str, str]) -> str:
        tag = self.store.catalog[tag_id]
        value = observation.value
        if tag_id == "FIT-502" and metadata["alarm_latch:FIT-502"] == "HH":
            return "HH"
        if observation.quality == "Uninitialized":
            return tag["initial_alarm"] or "Normal"
        thresholds = self.store.graph["alarm_thresholds"]["thresholds"]
        if tag_id in thresholds:
            limits = thresholds[tag_id]
            if value <= limits["LL"]:
                return "LL"
            if value >= limits["HH"]:
                return "HH"
            if value <= limits["L"]:
                return "L"
            if value >= limits["H"]:
                return "H"
            return "Normal"
        if tag["kind"].endswith("_switch") and value == 2:
            if tag_id in {"LS-201", "LS-202", "LS-203", "LS-401", "PSL-501"}:
                return "L"
            if tag["kind"] == "pressure_switch":
                return "H"
            return "Triggered"
        return "Normal"

    def _tag_state(
        self, tag_id: str, observation: Observation, metadata: Mapping[str, str]
    ) -> dict[str, TagValue | str]:
        tag = self.store.catalog[tag_id]
        value = observation.value
        kind = tag["kind"]
        if tag["data_type"] == "float32":
            state = "Numeric"
            unit = tag["unit"]
        elif kind == "motorized_valve":
            state = "Open" if value == 2 else "Closed"
            unit = "enum"
        elif kind in {"pump", "uv_unit"}:
            state = "Running" if value == 2 else "Stopped"
            unit = "enum"
        else:
            state = "Triggered" if value == 2 else "Normal"
            unit = "enum"
        return {
            "value": value,
            "state": state,
            "unit": unit,
            "alarm": self._alarm(tag_id, observation, metadata),
            "quality": observation.quality,
            "source": observation.source,
            "observed_at": observation.observed_at,
        }

    def state(self) -> dict:
        observations, metadata = self.store.observation_snapshot()
        observations = self._freshness(observations)
        plcs = {
            plc_id: {
                tag["tag_id"]: self._tag_state(
                    tag["tag_id"], observations[tag["tag_id"]], metadata
                )
                for tag in plc["tags"]
            }
            for plc_id, plc in self.plcs.items()
        }
        quality = (
            "Good"
            if self.logging_error is None
            and all(observation.quality == "Good" for observation in observations.values())
            else "Degraded"
        )
        return {
            "timestamp": metadata["last_poll"] or metadata["timestamp"],
            "plant_mode": metadata["plant_mode"],
            "status": metadata["status"],
            "ids_alert": metadata["ids_alert"] == "1",
            "quality": quality,
            "historian_error": self.logging_error,
            "plcs": plcs,
        }

    def record_once(self) -> None:
        observations, metadata = self.store.observation_snapshot()
        observations = self._freshness(observations)
        fieldnames = [
            "Timestamp",
            *(tag["dataset_column"] for tag in self.store.catalog.values()),
            "Normal/Attack",
            "Quality",
        ]
        row: dict[str, TagValue | str] = {
            tag["dataset_column"]: observations[tag_id].value
            for tag_id, tag in self.store.catalog.items()
        }
        row["Timestamp"] = metadata["last_poll"] or utc_timestamp()
        row["Normal/Attack"] = metadata["status"]
        row["Quality"] = (
            "Good" if all(item.quality == "Good" for item in observations.values()) else "Degraded"
        )
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a+", encoding="utf-8", newline="") as output:
            output.seek(0)
            existing_header = next(csv.reader(output), None)
            if existing_header is not None and existing_header != fieldnames:
                raise ValueError(f"{self.log_path}: existing historian CSV header does not match")
            output.seek(0, 2)
            writer = csv.DictWriter(output, fieldnames=fieldnames)
            if existing_header is None:
                writer.writeheader()
            writer.writerow(row)

    def _stop_actuators(self) -> None:
        failures = []
        for plc_id, plc in self.plcs.items():
            actuator_addresses = sorted(
                tag["modbus"]["holding_register"]
                for tag in plc["tags"]
                if tag["kind"] in ACTUATOR_KINDS
            )
            groups: list[list[int]] = []
            for address in actuator_addresses:
                if not groups or address != groups[-1][-1] + 1:
                    groups.append([])
                groups[-1].append(address)
            host, port = self.peers[plc_id]
            for group in groups:
                try:
                    write_multiple_registers(host, port, group[0], [1] * len(group))
                except (OSError, ConnectionError, ModbusException, ValueError) as error:
                    LOGGER.error("Could not stop %s registers %s: %s", plc_id, group, error)
                    failures.append(f"{plc_id}: {error}")
        if failures:
            raise HTTPException(status_code=503, detail={"failed_stops": failures})

    def control(self, request: ControlRequest) -> dict:
        with self._control_lock:
            metadata = self.store.metadata()
            command = request.command
            if command == "SetActuator":
                if metadata["plant_mode"] != "Manual":
                    raise HTTPException(status_code=409, detail="SetActuator requires Manual mode")
                if request.tag_id is None or request.value not in (1, 2):
                    raise HTTPException(status_code=422, detail="A tag_id and state value 1 or 2 are required")
                tag = self.store.catalog.get(request.tag_id)
                if tag is None or tag["kind"] not in ACTUATOR_KINDS:
                    raise HTTPException(status_code=400, detail="tag_id must name a specified actuator")
                host, port = self.peers[tag["plc_id"]]
                try:
                    write_single_register(
                        host, port, tag["modbus"]["holding_register"], request.value
                    )
                except (OSError, ConnectionError, ModbusException, ValueError) as error:
                    LOGGER.error("Could not set %s: %s", request.tag_id, error)
                    raise HTTPException(status_code=503, detail=f"Actuator write failed: {error}") from error
                return {
                    "ok": True,
                    "applied_command": command,
                    "plant_mode": metadata["plant_mode"],
                    "tag_id": request.tag_id,
                    "new_value": request.value,
                }
            if command == "Start":
                changes = {"running": "1"}
                if request.plant_mode is not None:
                    changes["plant_mode"] = request.plant_mode
                self.store.update_tags({}, metadata=changes)
            elif command in {"Stop", "Reset"}:
                changes = {"running": "0"}
                if command == "Reset":
                    changes["ids_alert"] = "0"
                    changes["alarm_latch:FIT-502"] = ""
                self.store.update_tags({}, metadata=changes)
                self._stop_actuators()
            else:
                self.store.update_tags({}, metadata={"plant_mode": command})
            return {
                "ok": True,
                "applied_command": command,
                "plant_mode": self.store.metadata()["plant_mode"],
                "tag_id": None,
                "new_value": None,
            }


def create_app(
    store: StateStore,
    *,
    log_path: str | Path = DEFAULT_LOG,
    peers: Mapping[str, tuple[str, int]] | None = None,
    interval: float = 1.0,
    stale_after: float = 3.0,
    start_logging: bool = True,
) -> FastAPI:
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("Historian interval must be positive and finite")
    historian = Historian(store, log_path=log_path, peers=peers, stale_after=stale_after)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async def log_loop() -> None:
            loop = asyncio.get_running_loop()
            deadline = loop.time()
            while True:
                try:
                    await asyncio.to_thread(historian.record_once)
                    historian.logging_error = None
                except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
                    historian.logging_error = str(error)
                    LOGGER.exception("Historian logging failed")
                deadline += interval
                await asyncio.sleep(max(0.0, deadline - loop.time()))

        task = asyncio.create_task(log_loop()) if start_logging else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="IoT-SimLab Historian", lifespan=lifespan)
    app.state.historian = historian

    @app.get("/api/state")
    def get_state():
        return historian.state()

    @app.post("/api/control")
    def post_control(request: ControlRequest):
        return historian.control(request)

    @app.websocket("/ws/live")
    async def live(websocket: WebSocket):
        await websocket.accept()
        loop = asyncio.get_running_loop()
        deadline = loop.time()
        try:
            while True:
                await websocket.send_json(historian.state())
                deadline += interval
                await asyncio.sleep(max(0.0, deadline - loop.time()))
        except WebSocketDisconnect:
            return

    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--stale-after", type=float, default=3.0)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    uvicorn.run(
        create_app(
            StateStore(args.db),
            log_path=args.log,
            interval=args.interval,
            stale_after=args.stale_after,
        ),
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
