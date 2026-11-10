import csv
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time

from fastapi.testclient import TestClient
import httpx
import pytest
from scapy.all import Ether, IP, PcapReader, Raw, TCP
from websockets.sync.client import connect as websocket_connect

from src.common.codec import float32_to_registers, parse_cip_response
from src.common.modbus import read_registers
from src.common.specs import load_network_topology, load_tag_catalog
from src.controllers.plc_node import PLCNode
from src.hil_physics.state import StateStore
from src.supervisory import hmi_poller
from src.supervisory.historian import Historian, create_app
from src.supervisory.hmi_poller import HMIPoller, PLCAddress
from src.tools.pcap_replayer import csv_to_pcap, replay_pcap


ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "datasets" / "swat_sample_normal_and_attack.csv"
LOOPBACK = socket.gethostbyname("localhost")


@pytest.fixture
def lab(tmp_path):
    store = StateStore(tmp_path / "lab.sqlite3")
    nodes = {}
    poller = None
    try:
        for number in range(1, 7):
            plc_id = f"PLC{number}"
            node = PLCNode(plc_id, store, host=LOOPBACK, modbus_port=0, cip_port=0)
            node.start(run_control=False)
            nodes[plc_id] = node
        endpoints = {
            plc_id: PLCAddress(LOOPBACK, node.modbus_port, node.cip_port)
            for plc_id, node in nodes.items()
        }
        poller = HMIPoller(store, peers=endpoints, source_port=0)
        yield store, nodes, poller
    finally:
        if poller is not None:
            poller.close()
        for node in nodes.values():
            node.stop()


def api_peers(nodes):
    return {plc_id: (LOOPBACK, node.modbus_port) for plc_id, node in nodes.items()}


def test_hmi_polls_all_68_tags_on_both_protocols(lab):
    store, _nodes, poller = lab
    for _ in range(2):
        results = poller.poll_once()
        assert set(results) == {f"PLC{number}" for number in range(1, 7)}
        assert all(not result.errors for result in results.values())
    observations = store.observations()
    assert len(observations) == 68
    assert all(observation.quality == "Good" for observation in observations.values())
    assert observations["LIT-101"].source == "CIP"
    assert observations["LIT-301"].source == "Modbus"
    assert observations["LIT-101"].value == 520.0
    assert store.metadata()["last_poll"]


def test_cip_spoof_changes_observed_state_not_physical_state(lab, tmp_path):
    store, nodes, poller = lab
    original = nodes["PLC1"].handle_cip

    def spoof(request):
        response = bytearray(original(request))
        struct.pack_into("<f", response, 0x38, 420.0)
        return bytes(response)

    nodes["PLC1"].handle_cip = spoof
    poller.poll_once()
    assert store.snapshot()["LIT-101"] == 520.0
    assert store.observations()["LIT-101"].value == 420.0
    app = create_app(store, log_path=tmp_path / "live.csv", peers=api_peers(nodes), start_logging=False)
    with TestClient(app) as client:
        result = client.get("/api/state")
        assert result.status_code == 200
        reading = result.json()["plcs"]["PLC1"]["LIT-101"]
        assert reading["value"] == 420.0
        assert reading["alarm"] == "L"
        assert reading["source"] == "CIP"


def test_unreachable_plc_is_reported_as_unavailable(lab, caplog):
    store, nodes, poller = lab
    poller.poll_once()
    old_value = store.observations()["LIT-401"].value
    nodes["PLC4"].stop()
    results = poller.poll_once()
    assert results["PLC4"].errors
    observation = store.observations()["LIT-401"]
    assert observation.quality == "Unavailable"
    assert observation.value == old_value
    assert "PLC4 polling failed" in caplog.text
    assert Historian(store).state()["quality"] == "Degraded"


def test_historian_marks_old_poll_data_stale(lab):
    store, _nodes, poller = lab
    poller.poll_once()
    with store.transaction() as connection:
        connection.execute(
            "UPDATE observations SET observed_at = ? WHERE tag_id = ?",
            ("2000-01-01T00:00:00Z", "LIT-101"),
        )
    state = Historian(store).state()
    assert state["plcs"]["PLC1"]["LIT-101"]["quality"] == "Stale"
    assert state["quality"] == "Degraded"


def test_poller_runs_at_one_second_cadence(lab, monkeypatch):
    _store, _nodes, poller = lab
    clock = [0.0]
    sleeps = []
    calls = []

    def sleep(duration):
        sleeps.append(duration)
        clock[0] += duration

    monkeypatch.setattr(hmi_poller.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(hmi_poller.time, "sleep", sleep)
    monkeypatch.setattr(poller, "poll_once", lambda: calls.append(True))
    poller.run(steps=3)
    assert len(calls) == 3
    assert sleeps == [1.0, 1.0]


def test_api_state_alarms_and_websocket_shape(lab, tmp_path):
    store, nodes, poller = lab
    initial = Historian(store).state()["plcs"]["PLC5"]
    assert initial["FIT-501"]["alarm"] == "L"
    assert initial["FIT-502"]["alarm"] == "HH"
    assert initial["FIT-503"]["alarm"] == "HH"
    assert initial["PIT-502"]["alarm"] == "H"
    store.update_tags({"LIT-101": 240.0, "P-101": 2})
    poller.poll_once()
    app = create_app(
        store,
        log_path=tmp_path / "state.csv",
        peers=api_peers(nodes),
        interval=0.01,
        start_logging=False,
    )
    with TestClient(app) as client:
        state = client.get("/api/state").json()
        assert set(state["plcs"]) == {f"PLC{number}" for number in range(1, 7)}
        assert sum(len(tags) for tags in state["plcs"].values()) == 68
        assert state["quality"] == "Good"
        assert state["plcs"]["PLC1"]["LIT-101"]["alarm"] == "LL"
        assert state["plcs"]["PLC1"]["P-101"]["state"] == "Running"
        assert state["plcs"]["PLC5"]["FIT-502"]["alarm"] == "HH"
        with client.websocket_connect("/ws/live") as websocket:
            live = websocket.receive_json()
            assert live["plcs"] == state["plcs"]
            assert live["plant_mode"] == state["plant_mode"]


def test_operator_commands_use_modbus_and_preserve_tank_volumes(lab, tmp_path):
    store, nodes, _poller = lab
    app = create_app(store, log_path=tmp_path / "control.csv", peers=api_peers(nodes), start_logging=False)
    before_volumes = store.tank_volumes()
    with TestClient(app) as client:
        denied = client.post(
            "/api/control", json={"command": "SetActuator", "tag_id": "MV-101", "value": 2}
        )
        assert denied.status_code == 409
        assert client.post("/api/control", json={"command": "Manual"}).json()["plant_mode"] == "Manual"
        changed = client.post(
            "/api/control", json={"command": "SetActuator", "tag_id": "MV-101", "value": 2}
        )
        assert changed.json() == {
            "ok": True,
            "applied_command": "SetActuator",
            "plant_mode": "Manual",
            "tag_id": "MV-101",
            "new_value": 2,
        }
        assert read_registers(LOOPBACK, nodes["PLC1"].modbus_port, 0x03, 2, 1) == [2]
        assert client.post(
            "/api/control", json={"command": "SetActuator", "tag_id": "LIT-101", "value": 2}
        ).status_code == 400
        assert client.post("/api/control", json={"command": "Start", "plant_mode": "Auto"}).status_code == 200
        assert store.metadata()["running"] == "1"
        assert client.post("/api/control", json={"command": "Stop"}).status_code == 200
        assert store.metadata()["running"] == "0"
        assert store.snapshot()["MV-101"] == 1
        store.update_tags({}, metadata={"ids_alert": "1"})
        assert client.post("/api/control", json={"command": "Reset"}).status_code == 200
        assert store.metadata()["ids_alert"] == "0"
        assert store.metadata()["alarm_latch:FIT-502"] == ""
        assert store.tank_volumes() == before_volumes


def test_stop_reports_unreachable_plc_and_stops_reachable_ones(lab, tmp_path):
    store, nodes, _poller = lab
    store.update_tags({"P-101": 2, "P-601": 2}, metadata={"running": "1"})
    app = create_app(store, log_path=tmp_path / "control.csv", peers=api_peers(nodes), start_logging=False)
    nodes["PLC6"].stop()
    with TestClient(app) as client:
        result = client.post("/api/control", json={"command": "Stop"})
    assert result.status_code == 503
    assert "PLC6" in str(result.json()["detail"])
    assert store.metadata()["running"] == "0"
    assert store.snapshot()["P-101"] == 1
    assert store.snapshot()["P-601"] == 2


def test_auto_control_does_not_commit_after_switch_to_manual(lab, monkeypatch):
    store, nodes, _poller = lab
    store.update_tags(
        {"LIT-101": 500.0, "MV-101": 1}, metadata={"plant_mode": "Auto", "running": "1"}
    )

    def switch_mode(_plc_id, _tag_id):
        store.update_tags({}, metadata={"plant_mode": "Manual"})
        return 800.0

    monkeypatch.setattr(nodes["PLC1"], "_network_read", switch_mode)
    nodes["PLC1"].control_step()
    assert store.snapshot()["MV-101"] == 1
    assert store.metadata()["plant_mode"] == "Manual"


def test_historian_csv_logging_and_header_validation(lab, tmp_path):
    store, _nodes, poller = lab
    poller.poll_once()
    path = tmp_path / "live.csv"
    historian = Historian(store, log_path=path)
    historian.record_once()
    historian.record_once()
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
    expected = [tag["dataset_column"] for tag in load_tag_catalog().values()]
    assert reader.fieldnames == ["Timestamp", *expected, "Normal/Attack", "Quality"]
    assert len(rows) == 2
    assert rows[0]["Quality"] == "Good"
    path.write_text("wrong,header\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        historian.record_once()


def test_historian_background_logging(lab, tmp_path):
    store, nodes, poller = lab
    poller.poll_once()
    path = tmp_path / "background.csv"
    app = create_app(store, log_path=path, peers=api_peers(nodes), interval=0.02)
    with TestClient(app):
        time.sleep(0.10)
    with path.open(encoding="utf-8", newline="") as source:
        assert len(list(csv.DictReader(source))) >= 2


def test_historian_serves_http_and_websocket_on_a_real_tcp_port(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind((LOOPBACK, 0))
        port = listener.getsockname()[1]
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "src.supervisory.historian",
            "--host",
            LOOPBACK,
            "--port",
            str(port),
            "--db",
            str(tmp_path / "server.sqlite3"),
            "--log",
            str(tmp_path / "server.csv"),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        response = None
        while time.monotonic() < deadline and process.poll() is None:
            try:
                response = httpx.get(
                    f"http://{LOOPBACK}:{port}/api/state", timeout=0.5, trust_env=False
                )
                break
            except (httpx.ConnectError, httpx.ConnectTimeout):
                time.sleep(0.05)
        assert response is not None, "Historian did not become ready"
        assert response.status_code == 200
        assert sum(len(tags) for tags in response.json()["plcs"].values()) == 68
        with websocket_connect(f"ws://{LOOPBACK}:{port}/ws/live", open_timeout=2) as websocket:
            assert "PLC1" in json.loads(websocket.recv(timeout=2))["plcs"]
        time.sleep(1.1)
    finally:
        process.terminate()
        try:
            _stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            _stdout, stderr = process.communicate(timeout=5)
    assert "Exception in ASGI application" not in stderr


def test_csv_to_pcap_has_reference_payloads_and_one_second_timing(tmp_path):
    capture = tmp_path / "capture.pcap"
    assert csv_to_pcap(SAMPLE, capture) == 300
    with PcapReader(str(capture)) as reader:
        frames = list(reader)
    assert len(frames) == 604
    topology = load_network_topology()
    endpoints = {endpoint["name"]: endpoint for endpoint in topology["endpoints"]}
    hmi, plc = endpoints["SCADA_HMI"], endpoints["PLC1_PCN_Primary"]
    first_request, first_response = frames[3:5]
    assert first_request[Ether].src == hmi["mac"]
    assert first_request[Ether].dst == plc["mac"]
    assert first_request[IP].src == hmi["ip"]
    assert first_request[IP].dst == plc["ip"]
    assert first_request[TCP].sport == 49667
    assert first_request[TCP].dport == 44818
    assert len(bytes(first_request[Raw])) == 54
    assert len(bytes(first_response[Raw])) == 125
    assert parse_cip_response(bytes(first_response[Raw]))["LIT-101"] == 520.0
    attack_response = frames[3 + 200 * 2 + 1]
    assert bytes(attack_response[Raw])[0x38:0x3C] == bytes.fromhex("00 00 d2 43")
    assert float(frames[5].time - frames[3].time) == pytest.approx(1.0)

    sent = []
    delays = []
    count = replay_pcap(
        capture,
        "test-interface",
        interval=0.1,
        sender=lambda frame, **kwargs: sent.append((frame, kwargs)),
        sleeper=delays.append,
    )
    assert count == len(sent) == 604
    assert len(delays) == 603
    assert all(item[1]["iface"] == "test-interface" for item in sent)


def test_csv_to_pcap_does_not_replace_output_on_invalid_input(tmp_path):
    bad_csv = tmp_path / "invalid.csv"
    bad_csv.write_text("LIT101\nnot-a-number\n", encoding="utf-8")
    capture = tmp_path / "capture.pcap"
    capture.write_bytes(b"existing")
    with pytest.raises(ValueError, match="invalid"):
        csv_to_pcap(bad_csv, capture)
    assert capture.read_bytes() == b"existing"
    assert list(tmp_path.glob("*.tmp")) == []
