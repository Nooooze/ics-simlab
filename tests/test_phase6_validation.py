"""Handover evidence: passive live reads and explicitly isolated fixtures."""

from collections.abc import Callable
import csv
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
from urllib.request import urlopen

import pytest
from scapy.all import PcapReader

from src.common.codec import CIP_RESPONSE_FIELDS, build_cip_response, parse_cip_response
from src.common.specs import load_network_topology, load_tag_catalog
from src.controllers.plc_node import PLCNode
from src.hil_physics.state import StateStore, utc_timestamp
from src.hil_physics.swat_plant import CsvReplayer, Plant, iter_csv_rows
from src.supervisory.historian import Historian
from src.supervisory.hmi_poller import CIPClient, PLCAddress
from src.tools.handover_validation import (
    GROUP2_SCOPE,
    analyze_baseline,
    read_cip_messages,
    reference_policy_reasons,
)
from src.tools.pcap_replayer import csv_to_pcap, replay_pcap


pytestmark = pytest.mark.handover
ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "datasets" / "swat_sample_normal_and_attack.csv"


@pytest.fixture(scope="session")
def evidence() -> Callable[[str, dict[str, object]], None]:
    directory = os.environ.get("SWAT_HANDOVER_DIR")
    result: dict[str, object] = {
        "run_id": os.environ.get("SWAT_HANDOVER_RUN_ID"),
        "countermeasure_scope": GROUP2_SCOPE,
        "scenarios": {},
    }
    scenarios: dict[str, dict[str, object]] = {}
    result["scenarios"] = scenarios

    def record(name: str, values: dict[str, object]) -> None:
        scenarios[name] = values
        if directory:
            target = Path(directory) / "phase6_evidence.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            temporary.replace(target)

    return record


@pytest.fixture
def baseline_pcap() -> Path:
    if os.environ.get("SWAT_HANDOVER_LIVE") != "1":
        pytest.skip("HMI-assisted live evidence is opt-in; run prove_handover.sh")
    assert os.environ.get("SERVICE_ROLE") == "attacker", "Phase 6 live checks must run in attacker"
    assert os.environ.get("SWAT_HANDOVER_RUN_ID"), "The proof runner must supply a fresh run ID"
    path = Path(os.environ["SWAT_HANDOVER_PCAP"])
    assert path.is_file(), "The HMI-assisted capture is missing"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == os.environ["SWAT_HANDOVER_PCAP_SHA256"]
    return path


@pytest.mark.integration
def test_1_baseline_timing_and_live_tag_inventory(baseline_pcap, evidence):
    topology = load_network_topology()
    interfaces = json.loads(subprocess.check_output(["ip", "-j", "-4", "address", "show"], text=True))
    addresses = {
        address["local"] for interface in interfaces
        for address in interface.get("addr_info", [])
    }
    attacker_ip = topology["simulation_infrastructure"]["attacker"]["ip"]
    assert attacker_ip in addresses
    rio = ipaddress.ip_network(topology["networks"]["rio"]["cidr"])
    assert not any(ipaddress.ip_address(address) in rio for address in addresses)
    summary = analyze_baseline(baseline_pcap)
    historian = topology["primary_container_ips"]["Historian"]
    with urlopen(f"http://{historian}:8000/api/state", timeout=5) as response:
        state = json.load(response)
    assert state["quality"] == "Good", state
    assert state["historian_error"] is None
    catalog = load_tag_catalog()
    assert set(state["plcs"]) == {tag["plc_id"] for tag in catalog.values()}
    assert sum(map(len, state["plcs"].values())) == len(catalog) == 68
    rows = []
    for tag_id, tag in catalog.items():
        reading = state["plcs"][tag["plc_id"]][tag_id]
        assert isinstance(reading["value"], (int, float)) and not isinstance(reading["value"], bool)
        assert math.isfinite(reading["value"])
        assert reading["quality"] == "Good", (tag_id, reading)
        assert reading["source"] in {"CIP", "Modbus"}
        assert reading["observed_at"]
        rows.append({"tag_id": tag_id, "plc_id": tag["plc_id"], **reading})
    evidence("baseline", {
        "scope": "Live HMI-assisted passive PCN capture and read-only attacker API query",
        "capture": summary,
        "attacker_ip": attacker_ip,
        "tag_count": len(rows),
        "tags": rows,
    })


def test_2_value_modification_isolated_fixture(tmp_path, evidence):
    store = StateStore(tmp_path / "value-fixture.sqlite3")
    tank = store.graph["storage_tanks"]["T-101"]
    high = store.graph["alarm_thresholds"]["thresholds"]["LIT-101"]["H"]
    initial = high - 0.1
    store.update_tank_volumes({"T-101": tank["capacity_l"] * initial / tank["height_mm"]})
    store.update_tags({"LIT-101": initial, "MV-101": 2, "P-101": 1})
    plant = Plant(store)
    physical = plant.step()
    assert physical["LIT-101"] > high
    original = build_cip_response({tag_id: physical[tag_id] for tag_id in CIP_RESPONSE_FIELDS})
    modified = bytearray(original)
    offset, _encoding = CIP_RESPONSE_FIELDS["LIT-101"]
    modified[offset:offset + 4] = bytes.fromhex("00 00 d2 43")
    observed = parse_cip_response(bytes(modified))
    assert len(modified) == 125 and observed["LIT-101"] == 420.0
    store.publish_observations(
        {tag_id: (value, "CIP", "Good") for tag_id, value in observed.items()},
        set(store.catalog) - set(observed), utc_timestamp(),
    )
    physical_after = plant.step()["LIT-101"]
    displayed = Historian(store).state()["plcs"]["PLC1"]["LIT-101"]["value"]
    assert displayed == 420.0
    assert physical_after > physical["LIT-101"] > high
    evidence("value_modification", {
        "scope": "Non-transmitting bytes and temporary SQLite/Historian fixture",
        "displayed_lit101_mm": displayed,
        "physical_lit101_mm": physical_after,
        "physical_high_threshold_mm": high,
        "replacement_hex": bytes(modified[offset:offset + 4]).hex(" "),
        "live_interception_performed": False,
    })


def test_3_out_of_policy_write_isolated_fixture(tmp_path, evidence):
    store = StateStore(tmp_path / "write-fixture.sqlite3")
    high_high = store.graph["alarm_thresholds"]["thresholds"]["LIT-101"]["HH"]
    store.update_tags({"LIT-101": high_high, "MV-101": 1, "P-101": 2})
    node = PLCNode("PLC1", store)
    for tag_id, value in (("MV-101", 2), ("P-101", 1)):
        address = store.catalog[tag_id]["modbus"]["holding_register"]
        pdu = struct.pack(">BHH", 0x06, address, value)
        assert node.handle_modbus(pdu) == pdu
    state = store.snapshot()
    assert state["MV-101"] == 2 and state["P-101"] == 1
    assert state["LIT-101"] == high_high
    assert not node._servers
    evidence("out_of_policy_write", {
        "scope": "Direct parser calls on a temporary PLC object; no socket or live PLC write",
        "lit101_mm": high_high, "mv101": state["MV-101"], "p101": state["P-101"],
        "protocol_acknowledged_in_fixture": True,
        "live_write_performed": False,
    })


def test_4_expected_guard_policy_and_fixture_logging(tmp_path, evidence):
    topology = load_network_topology()
    endpoints = {endpoint["name"]: endpoint for endpoint in topology["endpoints"]}
    plc, hmi = endpoints["PLC1_PCN_Primary"], endpoints["SCADA_HMI"]
    value_reasons = reference_policy_reasons(
        "cip-response", plc["ip"], plc["mac"],
        previous_value=800.0, next_value=420.0, elapsed_seconds=1.0,
    )
    write_reasons = reference_policy_reasons(
        "modbus-write", topology["simulation_infrastructure"]["attacker"]["ip"], hmi["mac"],
    )
    assert any("15 mm/s" in reason for reason in value_reasons)
    assert any("MAC/IP" in reason for reason in write_reasons)
    assert reference_policy_reasons(
        "cip-response", plc["ip"], plc["mac"],
        previous_value=800.0, next_value=815.0, elapsed_seconds=1.0,
    ) == []
    assert reference_policy_reasons("modbus-write", hmi["ip"], hmi["mac"]) == []
    directory = Path(os.environ["SWAT_HANDOVER_DIR"]) if os.environ.get("SWAT_HANDOVER_DIR") else tmp_path
    log_path = directory / "guard_policy_fixture.csv"
    assert log_path.name != "swat_live_dataset.csv"
    store = StateStore(tmp_path / "policy-fixture.sqlite3")
    before = store.snapshot()
    historian = Historian(store, log_path=log_path)
    for reasons in (value_reasons, write_reasons):
        assert reasons
        store.update_tags({}, metadata={"status": "Attack", "ids_alert": "1"})
        historian.record_once()
        assert store.snapshot() == before
    with log_path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 2 and all(row["Normal/Attack"] == "Attack" for row in rows)
    evidence("guard_policy", {
        "scope": "Offline expected-decision oracle and separate fixture CSV; not a runtime countermeasure",
        "value_modification_expected_action": "reject",
        "value_modification_reasons": value_reasons,
        "out_of_policy_write_expected_action": "reject",
        "out_of_policy_write_reasons": write_reasons,
        "fixture_log": log_path.name,
        "fixture_attack_rows": len(rows),
        "live_historian_csv_modified": False,
        "countermeasure_scope": GROUP2_SCOPE,
    })


@pytest.mark.integration
def test_5_csv_replay_and_byte_accurate_nontransmitting_pcap_replay(
    baseline_pcap, tmp_path, evidence,
):
    database = tmp_path / "csv-cli-fixture.sqlite3"
    subprocess.run(
        [sys.executable, "-m", "src.hil_physics.swat_plant", "--mode=csv-replay",
         "--csv-file", str(SAMPLE), "--db", str(database), "--steps", "2", "--interval", "0.001"],
        check=True, capture_output=True, text=True, timeout=30, cwd=ROOT,
    )
    expected_rows = list(iter_csv_rows(SAMPLE, load_tag_catalog()))
    assert len(expected_rows) == 300
    cli_store = StateStore(database)
    assert cli_store.snapshot() == expected_rows[1][0]
    store = StateStore(tmp_path / "csv-network-fixture.sqlite3")
    loopback = socket.gethostbyname("localhost")
    node = PLCNode("PLC1", store, host=loopback, modbus_port=0, cip_port=0)
    client = None
    replayer = CsvReplayer(store, SAMPLE)
    checked = 0
    try:
        node.start(run_control=False)
        client = CIPClient(PLCAddress(loopback, node.modbus_port, node.cip_port))
        for values, _metadata in expected_rows:
            assert replayer.step()
            response = parse_cip_response(client.request())
            for tag_id in CIP_RESPONSE_FIELDS:
                assert response[tag_id] == pytest.approx(values[tag_id], rel=1e-6)
            checked += 1
        assert not replayer.step()
    finally:
        replayer.close()
        if client is not None:
            client.close()
        node.stop()
    synthetic = tmp_path / "dataset-fixture.pcap"
    assert csv_to_pcap(SAMPLE, synthetic) == checked == 300
    synthetic_responses = [
        message for message in read_cip_messages(synthetic) if message.direction == "response"
    ]
    assert len(synthetic_responses) == checked
    for message, (values, _metadata) in zip(synthetic_responses, expected_rows):
        parsed = parse_cip_response(message.payload)
        assert all(parsed[tag_id] == pytest.approx(values[tag_id], rel=1e-6) for tag_id in parsed)
    with PcapReader(str(baseline_pcap)) as reader:
        captured_frames = [bytes(frame) for frame in reader]
    replayed_frames: list[bytes] = []
    count = replay_pcap(
        baseline_pcap, "non-transmitting-fixture", interval=0,
        sender=lambda frame, **_kwargs: replayed_frames.append(bytes(frame)),
    )
    assert count == len(captured_frames) > 0
    assert replayed_frames == captured_frames
    evidence("replay", {
        "scope": "CSV CLI, isolated loopback PLC reads, synthetic capture, and in-memory replay sink",
        "synthetic_dataset_rows": checked,
        "loopback_cip_reads": checked,
        "live_plant_producer_changed": False,
        "replayed_baseline_frames": count,
        "frame_bytes_identical": True,
        "raw_frame_network_transmission": False,
        "session_scope": "Byte-accurate dataset/training content, not a live interactive TCP session",
    })
