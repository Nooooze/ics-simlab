"""PLC component tests using local sockets and temporary state."""

from concurrent.futures import ThreadPoolExecutor
import socket
import struct

import pytest

from src.common.codec import (
    build_cip_request,
    float32_to_registers,
    parse_cip_response,
    parse_connected_packet,
    registers_to_float32,
)
from src.common.modbus import (
    ModbusException,
    exchange,
    read_registers,
    receive_exact,
    write_multiple_registers,
    write_single_register,
)
from src.controllers.plc_node import PLCNode
from src.hil_physics.state import StateStore


LOOPBACK = socket.gethostbyname("localhost")


@pytest.fixture
def cluster(tmp_path):
    store = StateStore(tmp_path / "cluster.sqlite3")
    nodes = {}
    try:
        for number in range(1, 8):
            plc_id = f"PLC{number}"
            node = PLCNode(plc_id, store, host=LOOPBACK, modbus_port=0, cip_port=0)
            node.start(run_control=False)
            nodes[plc_id] = node
        peers = {plc_id: (LOOPBACK, node.modbus_port) for plc_id, node in nodes.items()}
        for node in nodes.values():
            node.peers.update(peers)
        yield store, nodes
    finally:
        for node in nodes.values():
            node.stop()


def cip_exchange(node, request=None):
    request = build_cip_request() if request is None else request
    with socket.create_connection((LOOPBACK, node.cip_port), timeout=2.0) as sock:
        sock.sendall(request)
        header = receive_exact(sock, 24)
        assert header is not None
        length = struct.unpack_from("<H", header, 2)[0]
        body = receive_exact(sock, length)
        assert body is not None
        return header + body


def test_modbus_reads_and_writes_all_specified_plcs(cluster):
    store, nodes = cluster
    for number in range(1, 7):
        plc_id = f"PLC{number}"
        node = nodes[plc_id]
        discrete = [tag for tag in node.tags if tag["data_type"] == "uint16"]
        continuous = [tag for tag in node.tags if tag["data_type"] == "float32"]
        first = discrete[0]
        address = first["modbus"]["holding_register"]
        write_single_register(LOOPBACK, node.modbus_port, address, 2)
        assert read_registers(LOOPBACK, node.modbus_port, 0x03, address, 1) == [2]
        assert store.snapshot()[first["tag_id"]] == 2
        write_multiple_registers(LOOPBACK, node.modbus_port, address, [1, 2])
        assert read_registers(LOOPBACK, node.modbus_port, 0x03, address, 2) == [1, 2]

        sensor = continuous[0]
        input_address = sensor["modbus"]["input_register"]
        mirror = sensor["modbus"]["holding_register_mirror"]
        words = float32_to_registers(420.0)
        write_multiple_registers(LOOPBACK, node.modbus_port, mirror, words)
        assert read_registers(LOOPBACK, node.modbus_port, 0x04, input_address, 2) == list(words)
        assert read_registers(LOOPBACK, node.modbus_port, 0x03, mirror, 2) == list(words)
        assert store.snapshot()[sensor["tag_id"]] == 420.0
    with pytest.raises(ModbusException) as error:
        read_registers(LOOPBACK, nodes["PLC7"].modbus_port, 0x03, 0, 1)
    assert error.value.code == 0x02


def test_modbus_rejects_bad_requests_and_rolls_back_multiple_writes(cluster):
    store, nodes = cluster
    node = nodes["PLC1"]
    before = store.snapshot()
    with pytest.raises(ModbusException) as invalid:
        write_multiple_registers(LOOPBACK, node.modbus_port, 0, [2, 3])
    assert invalid.value.code == 0x03
    assert store.snapshot() == before
    with pytest.raises(ModbusException) as address:
        read_registers(LOOPBACK, node.modbus_port, 0x04, 99, 2)
    assert address.value.code == 0x02
    with pytest.raises(ModbusException) as function:
        exchange(LOOPBACK, node.modbus_port, b"\x02\x00\x00\x00\x01")
    assert function.value.code == 0x01
    with pytest.raises(ModbusException) as unit:
        exchange(LOOPBACK, node.modbus_port, b"\x03\x00\x00\x00\x01", unit_id=2)
    assert unit.value.code == 0x0B


def test_single_word_sensor_fault_injection_is_mirrored(cluster):
    _store, nodes = cluster
    node = nodes["PLC1"]
    low, high = float32_to_registers(420.0)
    write_single_register(LOOPBACK, node.modbus_port, 100, low)
    write_single_register(LOOPBACK, node.modbus_port, 101, high)
    registers = read_registers(LOOPBACK, node.modbus_port, 0x04, 100, 2)
    assert registers_to_float32(*registers) == 420.0


def test_plc1_cip_read_uses_documented_layout_and_live_state(cluster):
    store, nodes = cluster
    store.update_tags({"LIT-101": 420.0, "MV-101": 2, "P-101": 2, "P-102": 1})
    request = build_cip_request()
    response = cip_exchange(nodes["PLC1"], request)
    assert len(response) == 125
    assert response[0x38:0x3C] == bytes.fromhex("00 00 d2 43")
    assert response[0x3C:0x42] == bytes.fromhex("02 00 02 00 01 00")
    assert parse_cip_response(response)["LIT-101"] == 420.0
    request_packet = parse_connected_packet(request)
    response_packet = parse_connected_packet(response)
    assert response_packet.session_handle == request_packet.session_handle
    assert response_packet.sender_context == request_packet.sender_context
    assert response_packet.sequence == request_packet.sequence


def test_plc2_through_plc7_explicitly_reject_cip_service(cluster):
    _store, nodes = cluster
    for number in range(2, 8):
        response = cip_exchange(nodes[f"PLC{number}"])
        packet = parse_connected_packet(response)
        assert packet.cip_data == bytes.fromhex("cc 00 08 00")
        assert len(response) == 50


def test_plc1_rejects_unspecified_cip_service_without_writing(cluster):
    store, nodes = cluster
    before = store.snapshot()
    request = bytearray(build_cip_request())
    request[0x2E] = 0x4D
    response = cip_exchange(nodes["PLC1"], bytes(request))
    assert parse_connected_packet(response).cip_data == bytes.fromhex("cd 00 08 00")
    assert store.snapshot() == before


def test_fragmented_and_pipelined_cip_requests(cluster):
    _store, nodes = cluster
    request = build_cip_request()
    with socket.create_connection((LOOPBACK, nodes["PLC1"].cip_port), timeout=2.0) as sock:
        sock.sendall(request[:7])
        sock.sendall(request[7:] + request)
        for _ in range(2):
            header = receive_exact(sock, 24)
            assert header is not None
            body = receive_exact(sock, struct.unpack_from("<H", header, 2)[0])
            assert body is not None
            assert len(header + body) == 125
            assert parse_cip_response(header + body)["LIT-101"] == 520.0


def test_modbus_and_cip_run_concurrently(cluster):
    _store, nodes = cluster
    node = nodes["PLC1"]

    def modbus_operations():
        for value in (2, 1, 2, 1):
            write_single_register(LOOPBACK, node.modbus_port, 0, value)
            assert read_registers(LOOPBACK, node.modbus_port, 0x03, 0, 1) == [value]

    def cip_operations():
        for _ in range(4):
            assert parse_cip_response(cip_exchange(node))["P-101"] in (1, 2)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(modbus_operations), pool.submit(cip_operations)]
        for future in futures:
            future.result()


def test_auto_interlocks_use_network_reads_and_hysteresis(cluster):
    store, nodes = cluster
    store.update_tags(
        {"LIT-101": 500.0, "LIT-301": 800.0, "LIT-401": 800.0},
        metadata={"plant_mode": "Auto", "running": "1"},
    )
    nodes["PLC1"].control_step()
    nodes["PLC2"].control_step()
    nodes["PLC3"].control_step()
    state = store.snapshot()
    assert (state["MV-101"], state["P-101"], state["MV-201"]) == (2, 2, 2)
    assert (state["P-301"], state["MV-302"]) == (2, 2)

    store.update_tags({"LIT-301": 900.0})
    nodes["PLC1"].control_step()
    assert store.snapshot()["P-101"] == 2
    store.update_tags({"LIT-101": 800.0, "LIT-301": 1000.0, "LIT-401": 1000.0})
    nodes["PLC1"].control_step()
    nodes["PLC2"].control_step()
    nodes["PLC3"].control_step()
    state = store.snapshot()
    assert (state["MV-101"], state["P-101"], state["MV-201"]) == (1, 1, 1)
    assert (state["P-301"], state["MV-302"]) == (1, 1)


def test_backwash_trigger_and_network_valve_interlock(cluster):
    store, nodes = cluster
    store.update_tags(
        {"DPIT-301": 40.0, "LIT-401": 1000.0},
        metadata={"plant_mode": "Auto", "running": "1"},
    )
    nodes["PLC3"].control_step()
    nodes["PLC6"].control_step()
    assert store.snapshot()["MV-301"] == 2
    assert store.snapshot()["P-602"] == 2
    store.update_tags({"MV-301": 1})
    nodes["PLC6"].control_step()
    assert store.snapshot()["P-602"] == 1


def test_failed_cross_plc_read_stops_pump_and_closes_valve(cluster, caplog):
    store, nodes = cluster
    store.update_tags(
        {"LIT-301": 800.0, "P-101": 2, "MV-201": 2},
        metadata={"plant_mode": "Auto", "running": "1"},
    )
    nodes["PLC3"].stop()
    nodes["PLC1"].control_step()
    nodes["PLC2"].control_step()
    assert store.snapshot()["P-101"] == 1
    assert store.snapshot()["MV-201"] == 1
    assert "could not read LIT-301 from PLC3" in caplog.text


@pytest.mark.parametrize("mode,running", [("Manual", "1"), ("Auto", "0")])
def test_auto_interlocks_do_not_override_manual_or_stopped_mode(cluster, mode, running):
    store, nodes = cluster
    store.update_tags(
        {"LIT-101": 100.0, "MV-101": 1},
        metadata={"plant_mode": mode, "running": running},
    )
    nodes["PLC1"].control_step()
    assert store.snapshot()["MV-101"] == 1


def test_plc4_and_plc5_auto_cascade_and_interlock(cluster):
    store, nodes = cluster
    store.update_tags(
        {"LIT-401": 1008.0, "FIT-401": 2.5},
        metadata={"plant_mode": "Auto", "running": "1"},
    )
    nodes["PLC4"].control_step()
    nodes["PLC5"].control_step()
    state = store.snapshot()
    assert (state["P-401"], state["UV-401"]) == (2, 2)
    assert (state["P-501"], state["MV-501"], state["MV-502"]) == (2, 2, 2)

    store.update_tags({"LIT-401": 250.0, "FIT-401": 0.0})
    nodes["PLC4"].control_step()
    nodes["PLC5"].control_step()
    state = store.snapshot()
    assert (state["P-401"], state["UV-401"]) == (1, 1)
    assert (state["P-501"], state["MV-501"], state["MV-502"]) == (1, 1, 1)
