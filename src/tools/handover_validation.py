"""Passive capture analysis and isolated reference-policy fixtures."""

import argparse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import logging
import math
import os
from pathlib import Path
import signal
import statistics
import struct
import subprocess
import sys
import time
from typing import Literal

from scapy.all import IP, PcapReader, TCP

from src.common.codec import parse_cip_request, parse_cip_response
from src.common.specs import load_network_topology


LOGGER = logging.getLogger(__name__)
GROUP2_SCOPE = (
    "The IDS/anomaly-guard countermeasure is Group 2's deliverable, not Group 1's "
    "(Networking). This handover proves the network, protocol mapping, and "
    "attack-surface fixtures are in place and correct; implementing and "
    "live-validating the countermeasure itself is intentionally left for "
    "Group 2 to build using this testbed."
)
KNOWN_LIMITATIONS = (
    "CIP TCP payloads are 54 bytes for the request and 125 bytes for the PLC1 response.",
    "Only PLC1 has a documented CIP tag layout; no CIP write format exists in the supplied specs.",
    "The attacker is PCN-only at 192.168.1.250; 192.168.1.101 is SCADA_Wireless_Client.",
    "The 65 documented addresses are primary addresses and aliases on 10 containers, not 65 independent devices.",
    "The bundled 300-row dataset and generated dataset captures are synthetic, not iTrust recordings.",
    "The Mininet wrapper is untested in live Mininet.",
    "Raw PCAP replay reproduces frame bytes, not a live interactive TCP session.",
    "HIL/PLC synchronization uses shared SQLite, not RIO fieldbus traffic; ISA99 roles are not independent gateways.",
    "Physics omits chemistry/pressure dynamics; the API is unauthenticated and must remain loopback-only.",
)


@dataclass(frozen=True)
class CIPMessage:
    direction: Literal["request", "response"]
    client_port: int
    timestamp: float
    payload: bytes


@dataclass
class _Stream:
    direction: Literal["request", "response"]
    client_port: int
    base_sequence: int
    octets: dict[int, tuple[int, float]] = field(default_factory=dict)

    def add(self, sequence: int, payload: bytes, timestamp: float) -> None:
        relative = (sequence - self.base_sequence + 2**31) % 2**32 - 2**31
        for index, value in enumerate(payload, relative):
            previous = self.octets.get(index)
            if previous is not None and previous[0] != value:
                raise ValueError("Conflicting TCP retransmission bytes in capture")
            if previous is None:
                self.octets[index] = (value, timestamp)

    def messages(self) -> list[CIPMessage]:
        if not self.octets:
            return []
        positions = sorted(self.octets)
        if positions[-1] - positions[0] + 1 != len(positions):
            raise ValueError("TCP sequence gap: cannot prove complete CIP messages")
        payload = bytes(self.octets[index][0] for index in positions)
        timestamps = [self.octets[index][1] for index in positions]
        result = []
        cursor = 0
        while cursor < len(payload):
            if len(payload) - cursor < 24:
                raise ValueError("Incomplete ENIP header at capture boundary")
            command, length = struct.unpack_from("<HH", payload, cursor)
            if command != 0x70:
                raise ValueError("Expected SendUnitData at an ENIP message boundary")
            end = cursor + 24 + length
            if end > len(payload):
                raise ValueError("Incomplete ENIP message at capture boundary")
            result.append(
                CIPMessage(
                    self.direction,
                    self.client_port,
                    max(timestamps[cursor:end]),
                    payload[cursor:end],
                )
            )
            cursor = end
        return result


def read_cip_messages(path: str | Path) -> list[CIPMessage]:
    path = Path(path)
    if not 0 < path.stat().st_size <= 8 * 1024 * 1024:
        raise ValueError("Expected a nonempty handover PCAP no larger than 8 MiB")
    topology = load_network_topology()
    hmi = topology["primary_container_ips"]["SCADA_HMI"]
    plc = topology["primary_container_ips"]["PLC1"]
    streams: dict[tuple[str, int, str, int], _Stream] = {}
    completed: list[_Stream] = []
    with PcapReader(str(path)) as reader:
        for frame in reader:
            if IP not in frame or TCP not in frame:
                continue
            ip, tcp = frame[IP], frame[TCP]
            source, destination = str(ip.src), str(ip.dst)
            sport, dport = int(tcp.sport), int(tcp.dport)
            if (source, destination, dport) == (hmi, plc, 44818):
                direction: Literal["request", "response"] = "request"
                client_port = sport
            elif (source, destination, sport) == (plc, hmi, 44818):
                direction = "response"
                client_port = dport
            else:
                continue
            if int(ip.frag) or int(ip.flags) & 1:
                raise ValueError("Fragmented IPv4 is not supported by the handover analyzer")
            timestamp = float(frame.time)
            if not math.isfinite(timestamp):
                raise ValueError("Invalid packet timestamp")
            key = (source, sport, destination, dport)
            sequence = (int(tcp.seq) + bool(int(tcp.flags) & 2)) % 2**32
            if int(tcp.flags) & 2:
                previous = streams.pop(key, None)
                if previous is not None:
                    completed.append(previous)
            stream = streams.setdefault(key, _Stream(direction, client_port, sequence))
            stream.add(sequence, bytes(tcp.payload), timestamp)
    completed.extend(streams.values())
    return sorted(
        (message for stream in completed for message in stream.messages()),
        key=lambda message: (message.timestamp, message.direction == "response"),
    )


def analyze_baseline(path: str | Path) -> dict[str, object]:
    messages = read_cip_messages(path)
    requests = [message for message in messages if message.direction == "request"]
    responses = [message for message in messages if message.direction == "response"]
    if min(len(requests), len(responses)) < 8:
        raise ValueError("A ten-second baseline must contain at least eight requests and responses")
    for message in messages:
        if message.client_port != 49667:
            raise ValueError("PLC1 polling must use the specified HMI source port 49667")
        if message.direction == "request":
            if len(message.payload) != 54:
                raise ValueError("Expected a 54-byte CIP request")
            parse_cip_request(message.payload)
        else:
            parse_cip_response(message.payload)
            if message.payload[0x2E:0x32] != bytes.fromhex("cc 00 00 00"):
                raise ValueError("CIP response service/status differs from the reference")
    intervals = {
        direction: [
            right.timestamp - left.timestamp
            for left, right in zip(group, group[1:])
        ]
        for direction, group in (("request", requests), ("response", responses))
    }
    for direction, gaps in intervals.items():
        if any(not 0.6 <= gap <= 1.4 for gap in gaps):
            raise ValueError(f"{direction} polling intervals must all be within 0.6-1.4 seconds")
        if not 0.8 <= statistics.median(gaps) <= 1.2:
            raise ValueError(f"{direction} median polling interval must be within 0.8-1.2 seconds")
    pending: dict[int, deque[CIPMessage]] = defaultdict(deque)
    latencies = []
    leading_responses = 0
    for message in messages:
        if message.direction == "request":
            pending[message.client_port].append(message)
        elif pending[message.client_port]:
            request = pending[message.client_port].popleft()
            latency = message.timestamp - request.timestamp
            if not 0 <= latency <= 1.0:
                raise ValueError("CIP request/response latency exceeds the one-second client timeout")
            latencies.append(latency)
        elif message.timestamp < requests[0].timestamp:
            leading_responses += 1
        else:
            raise ValueError("Unmatched CIP response inside the capture window")
    trailing_requests = sum(map(len, pending.values()))
    if len(latencies) < 8 or trailing_requests > 1 or leading_responses > 1:
        raise ValueError("Insufficient matched exchanges or unexplained capture loss")
    ordered_latencies = sorted(latencies)
    return {
        "request_count": len(requests),
        "response_count": len(responses),
        "matched_exchanges": len(latencies),
        "request_payload_bytes": 54,
        "response_payload_bytes": 125,
        "response_status_offset": "0x2e",
        "response_status_hex": "cc 00 00 00",
        "observed_span_seconds": messages[-1].timestamp - messages[0].timestamp,
        "request_intervals_seconds": intervals["request"],
        "response_intervals_seconds": intervals["response"],
        "request_interval_median_seconds": statistics.median(intervals["request"]),
        "response_interval_median_seconds": statistics.median(intervals["response"]),
        "latency_min_ms": min(latencies) * 1000,
        "latency_median_ms": statistics.median(latencies) * 1000,
        "latency_p95_ms": ordered_latencies[math.ceil(0.95 * len(latencies)) - 1] * 1000,
        "latency_max_ms": max(latencies) * 1000,
        "leading_boundary_responses": leading_responses,
        "trailing_boundary_requests": trailing_requests,
    }


def reference_policy_reasons(
    kind: Literal["cip-response", "modbus-write"],
    source_ip: str,
    source_mac: str,
    *,
    previous_value: float | None = None,
    next_value: float | None = None,
    elapsed_seconds: float | None = None,
) -> list[str]:
    """Evaluate an offline fixture oracle, not an installed IDS or packet filter."""
    names = {"cip-response": "PLC1_PCN_Primary", "modbus-write": "SCADA_HMI"}
    if kind not in names:
        raise ValueError(f"Unknown reference-policy fixture kind: {kind}")
    expected = next(
        endpoint for endpoint in load_network_topology()["endpoints"]
        if endpoint["name"] == names[kind]
    )
    reasons = []
    if source_ip != expected["ip"] or source_mac.lower() != expected["mac"].lower():
        reasons.append("MAC/IP pair is not allowlisted in the reference fixture")
    if kind == "cip-response":
        if (
            previous_value is None or next_value is None or elapsed_seconds is None
            or not all(math.isfinite(value) for value in (previous_value, next_value, elapsed_seconds))
            or elapsed_seconds <= 0
        ):
            raise ValueError("Rate fixture requires finite values and positive elapsed time")
        if abs(next_value - previous_value) / elapsed_seconds > 15.0:
            reasons.append("LIT-101 rate exceeds the reference 15 mm/s limit")
    return reasons


def capture_baseline(seconds: float = 10.0) -> None:
    if os.environ.get("SERVICE_ROLE") != "SCADA_HMI":
        raise ValueError("Passive baseline capture must run in scada_hmi")
    if not math.isfinite(seconds) or not 10 <= seconds <= 60:
        raise ValueError("Capture duration must be between 10 and 60 seconds")
    topology = load_network_topology()
    hmi = topology["primary_container_ips"]["SCADA_HMI"]
    plc = topology["primary_container_ips"]["PLC1"]
    interfaces = json.loads(subprocess.check_output(["ip", "-j", "-4", "address", "show"], text=True))
    matches = [
        interface["ifname"] for interface in interfaces
        if any(address.get("local") == hmi for address in interface.get("addr_info", []))
    ]
    if len(matches) != 1:
        raise ValueError("Cannot identify the HMI's unique PCN interface")
    process = subprocess.Popen(
        ["tcpdump", "-i", matches[0], "-nn", "-s", "0", "-U", "-w", "-",
         f"tcp and host {hmi} and host {plc} and port 44818"],
        stdout=sys.stdout.buffer,
    )
    try:
        time.sleep(seconds)
        if process.poll() is not None:
            raise RuntimeError(f"tcpdump exited before the capture deadline: {process.returncode}")
        process.send_signal(signal.SIGINT)
        if process.wait(timeout=5) != 0:
            raise RuntimeError(f"tcpdump failed: exit {process.returncode}")
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def probe_addresses() -> list[dict[str, object]]:
    if os.environ.get("SERVICE_ROLE") != "PLC1":
        raise ValueError("The 65-address check must run from dual-homed PLC1")
    endpoints = load_network_topology()["endpoints"]

    def probe(endpoint: dict) -> dict[str, object]:
        try:
            result = subprocess.run(
                ["ping", "-c", "1", "-W", "2", endpoint["ip"]],
                capture_output=True, text=True, timeout=3, check=False,
            )
            reachable = result.returncode == 0
            detail = result.stdout.strip() if reachable else (result.stderr or result.stdout).strip()
        except subprocess.TimeoutExpired as error:
            reachable, detail = False, str(error)
        if not reachable:
            LOGGER.error("Endpoint %s (%s) is unreachable: %s", endpoint["name"], endpoint["ip"], detail)
        return {
            "name": endpoint["name"], "ip": endpoint["ip"], "role": endpoint["role"],
            "layer": endpoint["layer"], "zone": endpoint["zone"],
            "reachable": reachable, "detail": detail,
        }

    with ThreadPoolExecutor(max_workers=16) as pool:
        return list(pool.map(probe, endpoints))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    capture = subparsers.add_parser("capture")
    capture.add_argument("--seconds", type=float, default=10.0)
    subparsers.add_parser("probe-addresses")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "capture":
        capture_baseline(args.seconds)
    else:
        results = probe_addresses()
        print(json.dumps(results))
        if not all(result["reachable"] for result in results):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
