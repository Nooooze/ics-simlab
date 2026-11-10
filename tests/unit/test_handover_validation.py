from pathlib import Path
import subprocess

import pytest
from scapy.all import Ether, IP, PcapWriter, Raw, TCP

from src.common.codec import build_cip_request, build_cip_response
from src.common.specs import load_network_topology
from src.tools import handover_validation
from src.tools.handover_validation import (
    GROUP2_SCOPE,
    analyze_baseline,
    capture_baseline,
    probe_addresses,
    read_cip_messages,
    reference_policy_reasons,
)


@pytest.fixture
def endpoints():
    return {
        endpoint["name"]: endpoint
        for endpoint in load_network_topology()["endpoints"]
    }


def frame(endpoints, payload, timestamp, sequence, *, response=False, client_port=49667):
    hmi, plc = endpoints["SCADA_HMI"], endpoints["PLC1_PCN_Primary"]
    source, target = (plc, hmi) if response else (hmi, plc)
    packet = (
        Ether(src=source["mac"], dst=target["mac"])
        / IP(src=source["ip"], dst=target["ip"])
        / TCP(
            sport=44818 if response else client_port,
            dport=client_port if response else 44818,
            seq=sequence % 2**32, flags="PA",
        )
        / Raw(payload)
    )
    packet.time = timestamp
    return packet


def write_capture(path, frames):
    with PcapWriter(str(path), sync=True) as writer:
        for packet in frames:
            writer.write(packet)
    return path


def baseline_frames(endpoints, *, response=None, client_port=49667):
    request = build_cip_request()
    response = build_cip_response() if response is None else response
    return [
        packet
        for index in range(10)
        for packet in (
            frame(endpoints, request, 1700000000 + index, 100 + index * len(request), client_port=client_port),
            frame(endpoints, response, 1700000000.003 + index, 1000 + index * len(response),
                  response=True, client_port=client_port),
        )
    ]


def test_baseline_measures_every_interval_and_request_response_latency(tmp_path, endpoints):
    path = write_capture(tmp_path / "baseline.pcap", baseline_frames(endpoints))
    result = analyze_baseline(path)
    assert result["matched_exchanges"] == 10
    assert result["request_intervals_seconds"] == pytest.approx([1.0] * 9)
    assert result["response_intervals_seconds"] == pytest.approx([1.0] * 9)
    assert result["latency_median_ms"] == pytest.approx(3.0, abs=0.001)
    assert result["response_payload_bytes"] == 125
    assert result["response_status_hex"] == "cc 00 00 00"


def test_one_bad_poll_interval_fails_even_when_the_median_is_one_second(tmp_path, endpoints):
    frames = baseline_frames(endpoints)
    frames[8].time += 0.5
    frames[9].time += 0.5
    path = write_capture(tmp_path / "irregular.pcap", frames)
    with pytest.raises(ValueError, match="intervals must all"):
        analyze_baseline(path)


@pytest.mark.parametrize("client_port", [49666, 49668])
def test_wrong_hmi_source_port_is_not_accepted(tmp_path, endpoints, client_port):
    path = write_capture(
        tmp_path / "port.pcap", baseline_frames(endpoints, client_port=client_port),
    )
    with pytest.raises(ValueError, match="49667"):
        analyze_baseline(path)


@pytest.mark.parametrize("response", [build_cip_response()[:-1], build_cip_response() + b"\x00"])
def test_wrong_response_size_is_not_hidden(tmp_path, endpoints, response):
    path = write_capture(tmp_path / "size.pcap", baseline_frames(endpoints, response=response))
    with pytest.raises(ValueError):
        analyze_baseline(path)


def test_failed_cip_status_is_rejected(tmp_path, endpoints):
    response = bytearray(build_cip_response())
    response[0x30] = 8
    path = write_capture(tmp_path / "status.pcap", baseline_frames(endpoints, response=bytes(response)))
    with pytest.raises(ValueError, match="CIP"):
        analyze_baseline(path)


@pytest.mark.parametrize("initial_sequence", [100, 2**32 - 40])
def test_tcp_reassembly_handles_segmentation_reordering_and_retransmission(
    tmp_path, endpoints, initial_sequence,
):
    payload = build_cip_response()
    frames = [
        frame(endpoints, payload[60:], 1700000000.002, initial_sequence + 60, response=True),
        frame(endpoints, payload[:60], 1700000000.003, initial_sequence, response=True),
        frame(endpoints, payload[:60], 1700000000.004, initial_sequence, response=True),
    ]
    messages = read_cip_messages(write_capture(tmp_path / "segments.pcap", frames))
    assert len(messages) == 1
    assert messages[0].payload == payload
    assert messages[0].timestamp == pytest.approx(1700000000.003, abs=1e-6, rel=0)


def test_tcp_coalescing_preserves_two_application_messages(tmp_path, endpoints):
    payload = build_cip_response()
    frames = [frame(endpoints, payload * 2, 1700000000, 100, response=True)]
    messages = read_cip_messages(write_capture(tmp_path / "coalesced.pcap", frames))
    assert [message.payload for message in messages] == [payload, payload]


def test_tcp_sequence_gaps_and_conflicting_retransmissions_fail(tmp_path, endpoints):
    payload = build_cip_response()
    missing = [
        frame(endpoints, payload[:60], 1700000000, 100, response=True),
        frame(endpoints, payload[61:], 1700000000.001, 161, response=True),
    ]
    with pytest.raises(ValueError, match="sequence gap"):
        read_cip_messages(write_capture(tmp_path / "gap.pcap", missing))
    conflicting = [
        frame(endpoints, payload, 1700000000, 100, response=True),
        frame(endpoints, payload[:56] + b"\x00" + payload[57:], 1700000000.001, 100, response=True),
    ]
    with pytest.raises(ValueError, match="Conflicting"):
        read_cip_messages(write_capture(tmp_path / "conflict.pcap", conflicting))


def test_empty_and_insufficient_captures_do_not_pass(tmp_path, endpoints):
    empty = tmp_path / "empty.pcap"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="nonempty"):
        read_cip_messages(empty)
    short = write_capture(tmp_path / "short.pcap", baseline_frames(endpoints)[:4])
    with pytest.raises(ValueError, match="at least eight"):
        analyze_baseline(short)


@pytest.mark.parametrize("delta, expected_rejection", [(14.99, False), (15.0, False), (15.01, True), (-15.01, True)])
def test_reference_rate_policy_enforces_the_exact_boundary(endpoints, delta, expected_rejection):
    plc = endpoints["PLC1_PCN_Primary"]
    reasons = reference_policy_reasons(
        "cip-response", plc["ip"], plc["mac"],
        previous_value=800.0, next_value=800.0 + delta, elapsed_seconds=1.0,
    )
    assert bool(reasons) is expected_rejection


@pytest.mark.parametrize("elapsed", [0.0, -1.0, float("nan"), float("inf")])
def test_reference_policy_rejects_invalid_timing(endpoints, elapsed):
    plc = endpoints["PLC1_PCN_Primary"]
    with pytest.raises(ValueError, match="positive elapsed"):
        reference_policy_reasons(
            "cip-response", plc["ip"], plc["mac"],
            previous_value=800.0, next_value=800.0, elapsed_seconds=elapsed,
        )


def test_reference_allowlist_checks_the_pair_not_just_ip(endpoints):
    hmi, plc = endpoints["SCADA_HMI"], endpoints["PLC1_PCN_Primary"]
    assert reference_policy_reasons("modbus-write", hmi["ip"], hmi["mac"]) == []
    assert reference_policy_reasons("modbus-write", hmi["ip"], plc["mac"])
    assert reference_policy_reasons("modbus-write", plc["ip"], hmi["mac"])
    assert "Group 2's deliverable" in GROUP2_SCOPE


def test_address_inventory_is_spec_bounded_and_runs_only_from_plc1(monkeypatch):
    monkeypatch.setenv("SERVICE_ROLE", "attacker")
    with pytest.raises(ValueError, match="dual-homed PLC1"):
        probe_addresses()
    monkeypatch.setenv("SERVICE_ROLE", "PLC1")
    invoked = []

    def ping(arguments, **_kwargs):
        invoked.append(arguments[-1])
        return subprocess.CompletedProcess(arguments, 0, "reply", "")

    monkeypatch.setattr(handover_validation.subprocess, "run", ping)
    results = probe_addresses()
    topology = load_network_topology()
    expected = {endpoint["ip"] for endpoint in topology["endpoints"]}
    assert len(results) == 65 and set(invoked) == expected
    assert all(result["reachable"] for result in results)
    assert topology["simulation_infrastructure"]["attacker"]["ip"] not in expected


def test_capture_rejects_wrong_role_before_starting_any_process(monkeypatch):
    monkeypatch.setenv("SERVICE_ROLE", "attacker")
    with pytest.raises(ValueError, match="scada_hmi"):
        capture_baseline()
    monkeypatch.setenv("SERVICE_ROLE", "SCADA_HMI")
    with pytest.raises(ValueError, match="between 10 and 60"):
        capture_baseline(9.9)
