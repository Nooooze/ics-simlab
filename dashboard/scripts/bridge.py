#!/usr/bin/env python3
"""
bridge.py - connects Group 1's simulation (Historian API) with ThingsBoard.

What it does
  1. Every second it reads all values from the Historian API (GET /api/state).
  2. It sends them to ThingsBoard over MQTT, as a ThingsBoard "gateway":
       - one device per tag, e.g. "LIT-101"   (68 devices, created automatically)
       - one device "SWaT Plant" for plant-wide values (mode, status, quality, ...)
  3. It receives operator commands from the dashboard (RPC to "SWaT Plant") and
     forwards them to the simulation (POST /api/control).

Start:  python scripts/bridge.py        (keep the terminal open, Ctrl+C to stop)

Settings come from .env: TB_URL, TB_MQTT_PORT, HISTORIAN_URL and the tenant admin
login (used once at start to create the gateway device "SWaT Bridge").
"""
import json
import os
import signal
import sys
import threading
import time
from datetime import datetime
from urllib.parse import urlparse

import paho.mqtt.client as mqtt
import requests
import yaml

from tbconfig import ROOT, TB, ApiError, load_dotenv, secret

GATEWAY_NAME = "SWaT Bridge"
PLANT_DEVICE = "SWaT Plant"
POLL_SECONDS = 1.0
FULL_REFRESH_SECONDS = 60      # resend everything, even unchanged values
STATUS_LOG_SECONDS = 60
CONTROL_COMMANDS = {"Start", "Stop", "Auto", "Manual", "Reset", "SetActuator"}

# Device type (= device profile in ThingsBoard) by tag prefix
TYPES = {
    "P": "SWaT Pump",
    "MV": "SWaT Valve",
    "UV": "SWaT UV",
    "LS": "SWaT Switch", "PSH": "SWaT Switch", "PSL": "SWaT Switch", "DPSH": "SWaT Switch",
}
DEFAULT_TYPE = "SWaT Sensor"   # LIT, FIT, AIT, PIT, DPIT
PLANT_TYPE = "SWaT Plant"


def log(msg: str) -> None:
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def tag_type(tag_id: str) -> str:
    return TYPES.get(tag_id.split("-")[0], DEFAULT_TYPE)


def to_ms(iso: str) -> int:
    try:
        return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)
    except (AttributeError, ValueError):
        return int(time.time() * 1000)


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
    def __init__(self):
        self.tb_url = os.environ.get("TB_URL", "http://localhost:8080")
        self.mqtt_host = urlparse(self.tb_url).hostname or "localhost"
        self.mqtt_port = int(os.environ.get("TB_MQTT_PORT", "1883"))
        self.api = os.environ.get("HISTORIAN_URL", "http://127.0.0.1:8000").rstrip("/")
        self.http = requests.Session()
        self.client = None
        self.connected_devices = set()
        self.last_sent = {}            # device -> values dict last sent
        self.last_full = 0.0
        self.api_ok = None             # None = unknown, True/False = last poll result
        self.stop = threading.Event()
        self.sent_updates = 0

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
            except requests.RequestException as err:
                reply = {"ok": False, "error": f"Simulation not reachable: {err}"}
        log(f"Command {body} -> {'OK' if reply.get('ok') else 'FAILED'} {reply.get('http_status', '')}")
        self.publish("v1/gateway/rpc", {"device": device, "id": rpc_id, "data": reply})

    # --- polling the simulation
    def poll_once(self) -> None:
        try:
            r = self.http.get(f"{self.api}/api/state", timeout=5)
            r.raise_for_status()
            state = r.json()
        except (requests.RequestException, ValueError) as err:
            if self.api_ok is not False:
                log(f"Simulation not reachable at {self.api} ({err.__class__.__name__}). "
                    f"Is it running? Retrying every second ...")
            self.api_ok = False
            self.send_disconnected()
            return
        if self.api_ok is not True:
            log(f"Receiving data from the simulation at {self.api}")
        self.api_ok = True
        self.send_state(state)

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
        ts = to_ms(state.get("timestamp"))
        telemetry = {}

        alarms = bad = total = 0
        for plc, tags in (state.get("plcs") or {}).items():
            for tag_id, t in tags.items():
                total += 1
                alarms += t.get("alarm") not in (None, "Normal")
                bad += t.get("quality") != "Good"
                self.ensure_device(tag_id, tag_type(tag_id), {
                    "plc": plc, "stage": "P" + plc[-1], "unit": t.get("unit"), "tag_id": tag_id})
                values = {"value": t.get("value"), "state": t.get("state"), "alarm": t.get("alarm"),
                          "quality": t.get("quality"), "source": t.get("source")}
                telemetry.update(self.send_values(tag_id, ts, values, full) or {})

        self.ensure_device(PLANT_DEVICE, PLANT_TYPE, {"description": "SWaT plant (Group 1 simulation)"})
        plant = {"plant_mode": state.get("plant_mode"), "status": state.get("status"),
                 "ids_alert": state.get("ids_alert"), "quality": state.get("quality"),
                 "historian_error": state.get("historian_error") or "",
                 "connection": "Connected", "active_alarms": alarms,
                 "tags_not_good": bad, "tag_count": total}
        telemetry.update(self.send_values(PLANT_DEVICE, ts, plant, full) or {})

        if telemetry:
            self.publish("v1/gateway/telemetry", telemetry)
            self.sent_updates += len(telemetry)

    def send_disconnected(self) -> None:
        """Simulation unreachable: never leave old numbers looking like healthy live data."""
        ts = int(time.time() * 1000)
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
    def run(self) -> None:
        last_log = time.time()
        while not self.stop.is_set():
            started = time.time()
            self.poll_once()
            if time.time() - last_log >= STATUS_LOG_SECONDS:
                log(f"Running: {len(self.connected_devices)} devices, "
                    f"{self.sent_updates} device updates sent in the last minute")
                self.sent_updates = 0
                last_log = time.time()
            self.stop.wait(max(0.0, POLL_SECONDS - (time.time() - started)))

    def shutdown(self) -> None:
        self.stop.set()
        if self.client:
            ts = int(time.time() * 1000)
            self.publish("v1/gateway/telemetry", {PLANT_DEVICE: [{"ts": ts, "values": {
                "connection": "Bridge stopped", "quality": "Unavailable"}}]})
            time.sleep(0.5)
            self.client.loop_stop()
            self.client.disconnect()


def main() -> int:
    load_dotenv(ROOT / ".env")
    bridge = Bridge()
    log(f"Simulation: {bridge.api}   ThingsBoard: {bridge.tb_url} (MQTT port {bridge.mqtt_port})")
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
