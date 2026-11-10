import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen

import pytest
from websockets.sync.client import connect as websocket_connect

from network.interface_plan import primary_addresses
from src.common.specs import load_network_topology


pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
SERVICES = {*(f"plc{number}" for number in range(1, 8)), "scada_hmi", "historian", "attacker"}


def docker_compose(*arguments: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert result.returncode == 0, f"{result.args}: {result.stderr}\n{result.stdout}"
    return result


def container_python(service: str, code: str, *, timeout: int = 60) -> dict:
    result = docker_compose("exec", "-T", service, "python", "-c", code, timeout=timeout)
    return json.loads(result.stdout)


def test_all_ten_containers_are_running():
    result = docker_compose("ps", "--services", "--filter", "status=running")
    assert set(result.stdout.splitlines()) == SERVICES


def test_all_65_documented_addresses_respond_to_ping():
    documented = {endpoint["ip"] for endpoint in load_network_topology()["endpoints"]}
    assert len(documented) == 65
    result = container_python(
        "plc1",
        """
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
from src.common.specs import load_network_topology
addresses = [entry["ip"] for entry in load_network_topology()["endpoints"]]
def ping(address):
    result = subprocess.run(["ping", "-c", "1", "-W", "2", address],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return address, result.returncode == 0
with ThreadPoolExecutor(max_workers=16) as pool:
    checks = list(pool.map(ping, addresses))
print(json.dumps({"checked": addresses, "failed": [address for address, ok in checks if not ok]}))
""",
        timeout=90,
    )
    assert len(result["checked"]) == len(documented)
    assert set(result["checked"]) == documented
    assert result["failed"] == []


def test_pcn_only_attacker_has_no_route_to_rio():
    rio_address = next(
        endpoint["ip"] for endpoint in load_network_topology()["endpoints"]
        if endpoint["name"] == "PLC1_RIO_Primary"
    )
    result = container_python(
        "attacker",
        f"""
import json
import subprocess
result = subprocess.run(["ip", "route", "get", {rio_address!r}], capture_output=True, text=True)
print(json.dumps({{"returncode": result.returncode}}))
""",
    )
    assert result["returncode"] != 0


def test_plc_ports_and_historian_api_are_reachable():
    result = container_python(
        "attacker",
        """
from concurrent.futures import ThreadPoolExecutor
import json
import socket
import time
import urllib.request
from src.common.specs import load_network_topology
topology = load_network_topology()
targets = [(name, topology["primary_container_ips"][name], port)
           for name in [f"PLC{i}" for i in range(1, 8)] for port in (502, 44818)]
def check(target):
    name, host, port = target
    try:
        with socket.create_connection((host, port), timeout=2):
            return None
    except OSError as error:
        return f"{name}:{port}: {error}"
with ThreadPoolExecutor(max_workers=14) as pool:
    failures = [item for item in pool.map(check, targets) if item]
deadline = time.monotonic() + 30
state = None
error = None
url = "http://" + topology["primary_container_ips"]["Historian"] + ":8000/api/state"
while time.monotonic() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            state = json.load(response)
        if state["quality"] == "Good":
            break
    except (OSError, ValueError) as exc:
        error = str(exc)
    time.sleep(0.5)
print(json.dumps({"failures": failures, "state": state, "error": error}))
""",
        timeout=50,
    )
    assert result["failures"] == []
    assert result["state"] is not None, result["error"]
    assert sum(len(tags) for tags in result["state"]["plcs"].values()) == 68
    assert result["state"]["quality"] == "Good"


def test_historian_api_is_published_on_host_loopback():
    with urlopen("http://127.0.0.1:8000/api/state", timeout=5) as response:
        state = json.load(response)
    assert sum(len(tags) for tags in state["plcs"].values()) == 68
    assert state["quality"] == "Good"


def test_historian_websocket_streams_at_one_hz_to_the_host():
    with websocket_connect("ws://127.0.0.1:8000/ws/live", open_timeout=5) as websocket:
        first = json.loads(websocket.recv(timeout=5))
        started = time.monotonic()
        second = json.loads(websocket.recv(timeout=5))
        elapsed = time.monotonic() - started
    assert sum(len(tags) for tags in first["plcs"].values()) == 68
    assert sum(len(tags) for tags in second["plcs"].values()) == 68
    assert 0.6 <= elapsed <= 2.5


def test_attacker_can_generate_a_synthetic_capture():
    result = container_python(
        "attacker",
        """
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from scapy.all import PcapReader
from src.tools.pcap_replayer import csv_to_pcap
with TemporaryDirectory() as directory:
    capture = Path(directory) / "sample.pcap"
    rows = csv_to_pcap("/app/datasets/swat_sample_normal_and_attack.csv", capture)
    with PcapReader(str(capture)) as reader:
        frames = sum(1 for _ in reader)
print(json.dumps({"rows": rows, "frames": frames}))
""",
        timeout=30,
    )
    assert result == {"rows": 300, "frames": 604}


def test_historian_container_can_replay_the_bundled_dataset():
    result = container_python(
        "historian",
        """
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from src.hil_physics.state import StateStore
sample = Path("/app/datasets/swat_sample_normal_and_attack.csv")
with sample.open(encoding="utf-8", newline="") as source:
    rows = csv.DictReader(source)
    next(rows)
    expected = next(rows)
with TemporaryDirectory() as directory:
    database = Path(directory) / "replay.sqlite3"
    subprocess.run([
        sys.executable, "-m", "src.hil_physics.swat_plant", "--mode", "csv-replay",
        "--csv-file", str(sample), "--db", str(database), "--steps", "2",
        "--interval", "0.001",
    ], check=True, capture_output=True, text=True)
    store = StateStore(database)
    print(json.dumps({
        "timestamp": store.metadata()["timestamp"],
        "expected_timestamp": expected["Timestamp"],
        "lit": store.snapshot()["LIT-101"],
        "expected_lit": float(expected["LIT101"]),
    }))
""",
        timeout=30,
    )
    assert result["timestamp"] == result["expected_timestamp"]
    assert result["lit"] == result["expected_lit"]


def test_historian_host_access_has_no_default_outbound_route():
    result = container_python(
        "historian",
        """
import json
import subprocess
routes = json.loads(subprocess.check_output(["ip", "-j", "-4", "route", "show", "default"], text=True))
print(json.dumps({"routes": routes}))
""",
    )
    assert result["routes"] == []


def test_specified_macs_promiscuous_interfaces_and_forwarding():
    topology = load_network_topology()
    endpoints = {endpoint["name"]: endpoint for endpoint in topology["endpoints"]}
    roles = {
        **{f"plc{number}": f"PLC{number}" for number in range(1, 8)},
        "scada_hmi": "SCADA_HMI",
        "historian": "Historian",
        "attacker": "attacker",
    }
    for service, role in roles.items():
        addresses = list(primary_addresses(topology, role).values())
        result = container_python(
            service,
            f"""
import json
import subprocess
interfaces = json.loads(subprocess.check_output(["ip", "-j", "-4", "address", "show"], text=True))
selected = {{}}
for address in {addresses!r}:
    interface = next(item for item in interfaces if any(
        info.get("local") == address for info in item.get("addr_info", [])
    ))
    link = json.loads(subprocess.check_output(
        ["ip", "-j", "link", "show", "dev", interface["ifname"]], text=True
    ))[0]
    selected[address] = {{"mac": link["address"], "flags": link["flags"]}}
with open("/proc/sys/net/ipv4/ip_forward") as source:
    forwarding = source.read().strip()
print(json.dumps({{"interfaces": selected, "forwarding": forwarding}}))
""",
        )
        for address in addresses:
            assert "PROMISC" in result["interfaces"][address]["flags"], (service, address)
        if role in {"PLC1", "SCADA_HMI"}:
            endpoint_name = "PLC1_PCN_Primary" if role == "PLC1" else "SCADA_HMI"
            endpoint = endpoints[endpoint_name]
            assert result["interfaces"][endpoint["ip"]]["mac"] == endpoint["mac"]
        assert result["forwarding"] == "1"


def test_poller_uses_the_specified_plc1_cip_source_port():
    topology = load_network_topology()
    hmi_address = topology["primary_container_ips"]["SCADA_HMI"]
    result = container_python(
        "plc1",
        f"""
import json
import subprocess
import time
needle = {hmi_address!r} + ":49667"
deadline = time.monotonic() + 10
found = False
while time.monotonic() < deadline:
    sockets = subprocess.check_output(["ss", "-tn"], text=True)
    if any(needle in line and ":44818" in line for line in sockets.splitlines()):
        found = True
        break
    time.sleep(0.25)
print(json.dumps({{"found": found}}))
""",
        timeout=15,
    )
    assert result["found"]
