#!/usr/bin/env python3
"""
bridge.py - connects Group 1's simulation (Historian API) with ThingsBoard.

What it does
  1. It subscribes to the Historian's live stream (WebSocket /ws/live). The simulation
     pushes the complete plant state once per second.
  2. It sends every state to ThingsBoard over MQTT, as a ThingsBoard "gateway":
       - one device per tag, e.g. "LIT-101"   (68 devices, created automatically)
       - one device "SWaT Plant" for plant-wide values (mode, status, quality, ...)
  3. It receives operator commands from the dashboard (RPC to "SWaT Plant") and
     forwards them to the simulation (POST /api/control).

If the stream breaks, or no message arrives for a few seconds, every device is marked
"Unavailable" and the plant "Disconnected" - an old number never looks like live data.
The bridge reconnects automatically every second.

Start:  python scripts/bridge.py        (keep the terminal open, Ctrl+C to stop)

Settings come from .env: TB_URL, TB_MQTT_PORT, HISTORIAN_URL and the tenant admin
login (used once at start to create the gateway device "SWaT Bridge").
Tag kinds and units come from Group 1's register map, read directly from the simulation
folder (default ~/src/simulation/specs/02_plc_register_map.json, or REGISTER_MAP in .env).
"""
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import paho.mqtt.client as mqtt
import requests
import yaml
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as ws_connect

from tbconfig import ROOT, TB, ApiError, load_dotenv, secret

GATEWAY_NAME = "SWaT Bridge"
PLANT_DEVICE = "SWaT Plant"
STREAM_TIMEOUT_SECONDS = 5.0   # the stream sends every second; silence this long = disconnected
RECONNECT_SECONDS = 1.0
FULL_REFRESH_SECONDS = 60      # resend everything, even unchanged values
STATUS_LOG_SECONDS = 60
CONTROL_COMMANDS = {"Start", "Stop", "Auto", "Manual", "Reset", "SetActuator"}
# The simulation is checked out next to the project folder (README section 8):
#   ~/src/<project-folder>/dashboard  ->  ~/src/simulation
DEFAULT_REGISTER_MAP = ROOT.parent.parent / "simulation" / "specs" / "02_plc_register_map.json"

# Device type (= device profile in ThingsBoard) by tag kind from the register map
PROFILE_BY_KIND = {
    "pump": "SWaT Pump",
    "motorized_valve": "SWaT Valve",
    "uv_unit": "SWaT UV",
    "level_switch": "SWaT Switch",
    "pressure_switch": "SWaT Switch",
    "sensor": "SWaT Sensor",
}
ACTUATOR_KINDS = {"pump", "motorized_valve", "uv_unit"}   # the only tags SetActuator accepts
# Fallback if a tag is not in the register map: guess the kind from its name
KIND_BY_PREFIX = {"P": "pump", "MV": "motorized_valve", "UV": "uv_unit",
                  "LS": "level_switch", "PSH": "pressure_switch", "PSL": "pressure_switch",
                  "DPSH": "pressure_switch"}
PLANT_TYPE = "SWaT Plant"

# What the operator should read when the simulation rejects a command (Historian API reference)
HTTP_MEANING = {
    400: "The tag is not an actuator that can be set.",
    409: "Pumps and valves can only be set in Manual mode.",
    422: "Invalid command: tag_id and a value of 1 (stop/close) or 2 (run/open) are required.",
    503: "The simulation could not write to one or more PLCs.",
}


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def now_ms() -> int:
    return int(time.time() * 1000)


def utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def register_map_path() -> Path:
    return Path(os.environ.get("REGISTER_MAP") or DEFAULT_REGISTER_MAP).expanduser()


def load_register_map(path: Path | None = None) -> dict:
    """tag_id -> register map entry (kind, unit, dataset_column, ...), plus the PLC id.
    Returns {} (and warns) if the file can't be read - the bridge then guesses kinds from tag names."""
    path = path or register_map_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        tags = {tag["tag_id"]: {**tag, "plc": plc_id}
                for plc_id, plc in data["plcs"].items() for tag in plc["tags"]}
    except (OSError, ValueError, KeyError, TypeError) as err:
        log(f"WARNING: cannot read Group 1's register map at {path} ({err.__class__.__name__}). "
            f"Tag kinds are guessed from the tag names instead. "
            f"Set REGISTER_MAP in .env if the simulation is in another folder.")
        return {}
    log(f"Register map: {len(tags)} tags from {path}")
    return tags


def stream_url(api: str) -> str:
    """http://host:8000 -> ws://host:8000/ws/live"""
    parsed = urlparse(api)
    scheme = "wss" if parsed.scheme == "https" else "ws"
    return f"{scheme}://{parsed.netloc}{parsed.path.rstrip('/')}/ws/live"


# ----------------------------------------------------------------------------- ThingsBoard setup
def gateway_token(url: str) -> str:
    """Find or create the gateway device and return its access token (MQTT username)."""
    cfg = yaml.safe_load((ROOT / "config" / "thingsboard.yaml").read_text(encoding="utf-8"))
    admin = cfg["tenant"]["admin"]
    tb = TB(url)
    tb.login(admin["email"], secret(admin["password_env"]))
    try:
        device = tb.get("/api/tenant/devices", deviceName=GATEWAY_NAME)
    except ApiError:
        device = None
    if not device:
        device = tb.post("/api/device", {"name": GATEWAY_NAME, "type": "SWaT Gateway",
                                         "additionalInfo": {"gateway": True}})
        log(f"Created gateway device '{GATEWAY_NAME}' in ThingsBoard")
    creds = tb.get(f"/api/device/{device['id']['id']}/credentials")
    return creds["credentialsId"]


# ----------------------------------------------------------------------------- bridge
class Bridge:
    def __init__(self, register_map: dict | None = None):
        self.tb_url = os.environ.get("TB_URL", "http://localhost:8080")
        self.mqtt_host = urlparse(self.tb_url).hostname or "localhost"
        self.mqtt_port = int(os.environ.get("TB_MQTT_PORT", "1883"))
        self.api = os.environ.get("HISTORIAN_URL", "http://127.0.0.1:8000").rstrip("/")
        self.ws_url = stream_url(self.api)
        self.tags = register_map if register_map is not None else load_register_map()
        self.unknown_tags = set()      # tags in the live data but not in the register map
        self.http = requests.Session()
        self.client = None
        self.connected_devices = set()
        self.last_sent = {}            # device -> values dict last sent
        self.last_full = 0.0
        self.api_ok = None             # None = unknown, True/False = stream state
        self.stop = threading.Event()
        self.sent_updates = 0
        self.last_status_log = time.time()

    # --- MQTT
    def start_mqtt(self, token: str) -> None:
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="swat-bridge")
        self.client.username_pw_set(token)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 30)
        self.client.connect_async(self.mqtt_host, self.mqtt_port, keepalive=30)
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log(f"ThingsBoard MQTT refused the connection: {reason_code}")
            return
        log(f"Connected to ThingsBoard MQTT at {self.mqtt_host}:{self.mqtt_port}")
        client.subscribe("v1/gateway/rpc", qos=1)
        # After a reconnect, announce all devices and send everything again
        self.connected_devices.clear()
        self.last_sent.clear()

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        if not self.stop.is_set():
            log(f"Lost connection to ThingsBoard MQTT ({reason_code}), reconnecting ...")

    def publish(self, topic: str, payload: dict) -> None:
        if self.client and self.client.is_connected():
            self.client.publish(topic, json.dumps(payload), qos=1)

    def ensure_device(self, name: str, dev_type: str, attributes: dict) -> None:
        if name in self.connected_devices:
            return
        self.publish("v1/gateway/connect", {"device": name, "type": dev_type})
        self.publish("v1/gateway/attributes", {name: attributes})
        self.connected_devices.add(name)

    def tag_info(self, tag_id: str, plc: str, unit) -> tuple[str, dict]:
        """Device profile and static attributes of a tag, from the register map."""
        entry = self.tags.get(tag_id)
        if entry is None:
            if self.tags and tag_id not in self.unknown_tags:   # empty map: already warned at start
                self.unknown_tags.add(tag_id)
                log(f"WARNING: {tag_id} is not in Group 1's register map ({register_map_path()}) - "
                    f"is the simulation folder up to date?")
            kind = KIND_BY_PREFIX.get(tag_id.split("-")[0], "sensor")
            entry = {"kind": kind, "unit": unit, "dataset_column": tag_id.replace("-", ""),
                     "data_type": None, "plc": plc}
        kind = entry["kind"]
        return PROFILE_BY_KIND.get(kind, "SWaT Sensor"), {
            "tag_id": tag_id, "plc": plc, "stage": "P" + plc[-1],
            "kind": kind, "unit": entry.get("unit") or unit,
            "dataset_column": entry.get("dataset_column"), "data_type": entry.get("data_type"),
            "controllable": kind in ACTUATOR_KINDS,
        }

    # --- operator commands from the dashboard (RPC)
    def on_message(self, client, userdata, msg):
        try:
            request = json.loads(msg.payload)
        except ValueError:
            return
        threading.Thread(target=self.handle_rpc, args=(request,), daemon=True).start()

    def handle_rpc(self, request: dict) -> None:
        device = request.get("device")
        data = request.get("data") or {}
        rpc_id, method = data.get("id"), data.get("method")
        params = data.get("params") or {}
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except ValueError:
                params = {"command": params}

        # The command can come as method name ("Start") or as method "control" + params.command
        command = params.get("command") if method == "control" else method
        body = {**params, "command": command}
        if command not in CONTROL_COMMANDS:
            reply = {"ok": False, "error": f"Unknown command '{command}'. "
                                           f"Allowed: {', '.join(sorted(CONTROL_COMMANDS))}"}
        else:
            # Sent exactly once. Operator writes are never retried automatically.
            try:
                r = self.http.post(f"{self.api}/api/control", json=body, timeout=10)
                try:
                    reply = r.json()
                except ValueError:
                    reply = {"detail": r.text[:300]}
                if not isinstance(reply, dict):
                    reply = {"detail": reply}
                reply.setdefault("ok", r.ok)
                reply["http_status"] = r.status_code
                if not r.ok:
                    reply["message"] = HTTP_MEANING.get(r.status_code, "The simulation rejected the command.")
                    if command in ("Stop", "Reset") and r.status_code == 503:
                        reply["partial"] = True
                        reply["message"] = (f"{command} was only PARTLY done: reachable equipment was "
                                            f"stopped, but not all PLCs answered. The plant is NOT "
                                            f"completely stopped.")
            except requests.RequestException as err:
                reply = {"ok": False, "error": f"Simulation not reachable: {err}",
                         "message": "The simulation is not reachable. The command was not executed."}
        log(f"Command {body} -> {'OK' if reply.get('ok') else 'FAILED'} {reply.get('http_status', '')}")
        self.publish("v1/gateway/rpc", {"device": device, "id": rpc_id, "data": reply})
        self.report_command(body, reply)

    def report_command(self, body: dict, reply: dict) -> None:
        """Remember the last command on 'SWaT Plant', so the dashboard can show its result.
        An OK only means the simulation accepted it - the next live values show the real effect."""
        if reply.get("ok"):
            result = "OK"
        elif reply.get("partial"):
            result = "PARTIAL"
        else:
            result = "FAILED"
        detail = reply.get("message") or reply.get("error") or ""
        if not reply.get("ok") and reply.get("detail"):
            detail = f"{detail} ({json.dumps(reply['detail']) if not isinstance(reply['detail'], str) else reply['detail']})"
        target = f" {body.get('tag_id')}={body.get('value')}" if body.get("command") == "SetActuator" else ""
        self.ensure_device(PLANT_DEVICE, PLANT_TYPE, {"description": "SWaT plant (Group 1 simulation)"})
        self.publish("v1/gateway/telemetry", {PLANT_DEVICE: [{"ts": now_ms(), "values": {
            "last_command": f"{body.get('command')}{target}",
            "last_command_result": result,
            "last_command_http_status": reply.get("http_status", 0),
            "last_command_detail": detail[:500],
            "last_command_at": utc_iso(),
        }}]})

    # --- the live stream from the simulation
    def stream_once(self) -> None:
        """Connect to /ws/live and forward every message until the stream breaks."""
        try:
            with ws_connect(self.ws_url, open_timeout=5, close_timeout=1) as ws:
                while not self.stop.is_set():
                    try:
                        message = ws.recv(timeout=STREAM_TIMEOUT_SECONDS)
                    except TimeoutError:
                        self.mark_disconnected(f"no data for {STREAM_TIMEOUT_SECONDS:.0f} s")
                        return
                    try:
                        state = json.loads(message)
                    except ValueError:
                        log("Ignored a message from the simulation that is not valid JSON")
                        continue
                    if self.api_ok is not True:
                        log(f"Receiving live data from the simulation at {self.ws_url}")
                    self.api_ok = True
                    self.send_state(state)
                    self.status_log()
        except (OSError, WebSocketException) as err:
            self.mark_disconnected(err.__class__.__name__)

    def mark_disconnected(self, reason: str) -> None:
        if self.api_ok is not False:
            log(f"Simulation stream not available at {self.ws_url} ({reason}). "
                f"Is it running? Reconnecting every second ...")
        self.api_ok = False
        self.send_disconnected()

    def send_values(self, device: str, ts: int, values: dict, full: bool) -> dict | None:
        if not full and self.last_sent.get(device) == values:
            return None
        self.last_sent[device] = values
        return {device: [{"ts": ts, "values": values}]}

    def send_state(self, state: dict) -> None:
        now = time.time()
        full = now - self.last_full >= FULL_REFRESH_SECONDS
        if full:
            self.last_full = now
        # Time of arrival. The time each value was really read is in "observed_at".
        ts = int(now * 1000)
        telemetry = {}

        alarms = bad = total = 0
        for plc, tags in (state.get("plcs") or {}).items():
            for tag_id, t in tags.items():
                total += 1
                alarms += t.get("alarm") not in (None, "Normal")
                bad += t.get("quality") != "Good"
                profile, attributes = self.tag_info(tag_id, plc, t.get("unit"))
                self.ensure_device(tag_id, profile, attributes)
                values = {"value": t.get("value"), "state": t.get("state"), "alarm": t.get("alarm"),
                          "quality": t.get("quality"), "source": t.get("source") or "",
                          "observed_at": t.get("observed_at") or ""}
                telemetry.update(self.send_values(tag_id, ts, values, full) or {})

        self.ensure_device(PLANT_DEVICE, PLANT_TYPE, {"description": "SWaT plant (Group 1 simulation)"})
        plant = {"plant_mode": state.get("plant_mode"), "status": state.get("status"),
                 "ids_alert": state.get("ids_alert"), "quality": state.get("quality"),
                 "historian_error": state.get("historian_error") or "",
                 "timestamp": state.get("timestamp") or "",
                 "connection": "Connected", "active_alarms": alarms,
                 "tags_not_good": bad, "tag_count": total}
        telemetry.update(self.send_values(PLANT_DEVICE, ts, plant, full) or {})

        if telemetry:
            self.publish("v1/gateway/telemetry", telemetry)
            self.sent_updates += len(telemetry)

    def send_disconnected(self) -> None:
        """Simulation unreachable: never leave old numbers looking like healthy live data."""
        ts = now_ms()
        telemetry = {}
        for device in list(self.last_sent):
            if device == PLANT_DEVICE:
                values = {**self.last_sent[device], "connection": "Disconnected", "quality": "Unavailable"}
            else:
                values = {**self.last_sent[device], "quality": "Unavailable"}
            telemetry.update(self.send_values(device, ts, values, full=False) or {})
        if PLANT_DEVICE not in self.last_sent:
            self.ensure_device(PLANT_DEVICE, PLANT_TYPE, {"description": "SWaT plant (Group 1 simulation)"})
            telemetry.update(self.send_values(
                PLANT_DEVICE, ts, {"connection": "Disconnected", "quality": "Unavailable"}, full=False) or {})
        if telemetry:
            self.publish("v1/gateway/telemetry", telemetry)

    # --- main loop
    def status_log(self) -> None:
        if time.time() - self.last_status_log >= STATUS_LOG_SECONDS:
            log(f"Running: {len(self.connected_devices)} devices, "
                f"{self.sent_updates} device updates sent in the last minute")
            self.sent_updates = 0
            self.last_status_log = time.time()

    def run(self) -> None:
        while not self.stop.is_set():
            self.stream_once()
            self.status_log()
            self.stop.wait(RECONNECT_SECONDS)

    def shutdown(self) -> None:
        self.stop.set()
        if self.client:
            self.publish("v1/gateway/telemetry", {PLANT_DEVICE: [{"ts": now_ms(), "values": {
                "connection": "Bridge stopped", "quality": "Unavailable"}}]})
            time.sleep(0.5)
            self.client.loop_stop()
            self.client.disconnect()


def main() -> int:
    load_dotenv(ROOT / ".env")
    bridge = Bridge()
    log(f"Simulation: {bridge.ws_url} (commands: {bridge.api}/api/control)   "
        f"ThingsBoard: {bridge.tb_url} (MQTT port {bridge.mqtt_port})")
    try:
        token = gateway_token(bridge.tb_url)
    except (ApiError, requests.RequestException) as err:
        log(f"ERROR: {err}")
        return 1
    bridge.start_mqtt(token)
    signal.signal(signal.SIGTERM, lambda *_: bridge.stop.set())
    try:
        bridge.run()
    except KeyboardInterrupt:
        pass
    log("Stopping ...")
    bridge.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
