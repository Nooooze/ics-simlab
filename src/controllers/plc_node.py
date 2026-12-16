"""Serve a specified PLC's Modbus registers and supported EtherNet/IP CIP service."""

import argparse
import logging
import math
import socketserver
import struct
import threading
from collections.abc import Mapping, Sequence

from src.common.codec import (
    CIP_RESPONSE_FIELDS,
    build_cip_response,
    build_cip_service_not_supported,
    float32_to_registers,
    parse_cip_request,
    parse_connected_packet,
    registers_to_float32,
)
from src.common.modbus import MBAP_HEADER, ModbusException, read_registers, receive_exact
from src.common.specs import load_network_topology, load_register_map
from src.hil_physics.state import DEFAULT_DB, StateStore, TagValue


LOGGER = logging.getLogger(__name__)
_ENIP_HEADER_SIZE = 24
_ENIP_HEADER_PREFIX = struct.Struct("<HH")


class _PLCServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, handler, node):
        self.node = node
        super().__init__(address, handler)


class _ModbusHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(10.0)
        try:
            while True:
                header = receive_exact(self.request, MBAP_HEADER.size, allow_eof=True)
                if header is None:
                    return
                transaction, protocol, length, unit = MBAP_HEADER.unpack(header)
                if protocol != 0 or not 2 <= length <= 254:
                    raise ValueError("Invalid Modbus TCP header")
                pdu = receive_exact(self.request, length - 1)
                if pdu is None:
                    raise ConnectionError("Missing Modbus request PDU")
                if unit != 1:
                    LOGGER.warning("%s rejected Modbus unit ID %s", self.server.node.plc_id, unit)
                    response = bytes((pdu[0] | 0x80, 0x0B))
                else:
                    response = self.server.node.handle_modbus(pdu)
                self.request.sendall(
                    MBAP_HEADER.pack(transaction, 0, len(response) + 1, unit) + response
                )
        except (ConnectionError, OSError, ValueError, struct.error) as error:
            LOGGER.warning("%s Modbus connection ended: %s", self.server.node.plc_id, error)


class _CIPHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(10.0)
        try:
            while True:
                header = receive_exact(self.request, _ENIP_HEADER_SIZE, allow_eof=True)
                if header is None:
                    return
                length = _ENIP_HEADER_PREFIX.unpack_from(header)[1]
                body = receive_exact(self.request, length)
                if body is None:
                    raise ConnectionError("Missing EtherNet/IP request body")
                self.request.sendall(self.server.node.handle_cip(header + body))
        except (ConnectionError, OSError, ValueError, struct.error) as error:
            LOGGER.warning("%s CIP connection ended: %s", self.server.node.plc_id, error)


class PLCNode:
    def __init__(
        self,
        plc_id: str,
        store: StateStore,
        *,
        host: str = "0.0.0.0",
        modbus_port: int = 502,
        cip_port: int = 44818,
        peers: Mapping[str, tuple[str, int]] | None = None,
        control_interval: float = 1.0,
    ):
        if plc_id not in {f"PLC{number}" for number in range(1, 8)}:
            raise ValueError(f"Unsupported PLC ID: {plc_id}")
        if not math.isfinite(control_interval) or control_interval <= 0:
            raise ValueError("Control interval must be positive and finite")
        self.plc_id = plc_id
        self.store = store
        self.host = host
        self.modbus_port = modbus_port
        self.cip_port = cip_port
        self.control_interval = control_interval
        topology = load_network_topology()
        self.peers = {
            name: (address, 502)
            for name, address in topology["primary_container_ips"].items()
            if name.startswith("PLC")
        }
        if peers:
            self.peers.update(peers)
        register_map = load_register_map()
        self.tags = register_map["plcs"].get(plc_id, {}).get("tags", [])
        self.holding: dict[int, tuple[str, int | None]] = {}
        self.inputs: dict[int, tuple[str, int | None]] = {}
        for tag in self.tags:
            tag_id = tag["tag_id"]
            if tag["data_type"] == "uint16":
                self.holding[tag["modbus"]["holding_register"]] = (tag_id, None)
            else:
                for word in range(2):
                    self.inputs[tag["modbus"]["input_register"] + word] = (tag_id, word)
                    self.holding[tag["modbus"]["holding_register_mirror"] + word] = (
                        tag_id,
                        word,
                    )
        self._stop = threading.Event()
        self._servers: list[_PLCServer] = []
        self._threads: list[threading.Thread] = []
        self._reported_unsupported_cip = False

    def start(self, *, run_control: bool = True) -> None:
        if self._servers:
            raise RuntimeError(f"{self.plc_id} is already running")
        self._stop.clear()
        modbus = _PLCServer((self.host, self.modbus_port), _ModbusHandler, self)
        try:
            cip = _PLCServer((self.host, self.cip_port), _CIPHandler, self)
        except OSError:
            modbus.server_close()
            raise
        self._servers = [modbus, cip]
        self.modbus_port = modbus.server_address[1]
        self.cip_port = cip.server_address[1]
        for server in self._servers:
            thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.1},
                name=f"{self.plc_id}-{server.server_address[1]}",
                daemon=True,
            )
            thread.start()
            self._threads.append(thread)
        if run_control:
            thread = threading.Thread(
                target=self._control_loop, name=f"{self.plc_id}-control", daemon=True
            )
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        for server in self._servers:
            server.shutdown()
            server.server_close()
        for thread in self._threads:
            thread.join(timeout=3.0)
            if thread.is_alive():
                LOGGER.error("%s did not stop thread %s", self.plc_id, thread.name)
        self._servers.clear()
        self._threads.clear()

    def _read_registers(self, table: Mapping[int, tuple[str, int | None]], address: int, count: int) -> list[int]:
        if address + count > 0x10000 or any(index not in table for index in range(address, address + count)):
            raise ModbusException(0x02, "Undefined register address")
        values = self.store.snapshot()
        result = []
        for index in range(address, address + count):
            tag_id, word = table[index]
            value = values[tag_id]
            result.append(int(value) if word is None else float32_to_registers(float(value))[word])
        return result

    def _write_registers(self, address: int, words: Sequence[int]) -> None:
        if address + len(words) > 0x10000 or any(
            index not in self.holding for index in range(address, address + len(words))
        ):
            raise ModbusException(0x02, "Undefined holding register address")
        with self.store.transaction() as connection:
            current = self.store._read_values(connection)
            changes: dict[str, TagValue] = {}
            float_words: dict[str, list[int]] = {}
            for index, value in enumerate(words, start=address):
                tag_id, word = self.holding[index]
                if word is None:
                    changes[tag_id] = value
                else:
                    pair = float_words.setdefault(
                        tag_id, list(float32_to_registers(float(current[tag_id])))
                    )
                    pair[word] = value
            for tag_id, pair in float_words.items():
                changes[tag_id] = registers_to_float32(pair[0], pair[1])
            try:
                self.store._write_values(connection, changes)
            except ValueError as error:
                raise ModbusException(0x03, str(error)) from error

    def handle_modbus(self, pdu: bytes) -> bytes:
        if not pdu:
            raise ValueError("Empty Modbus PDU")
        function = pdu[0]
        try:
            if function in (0x03, 0x04):
                if len(pdu) != 5:
                    raise ModbusException(0x03, "Malformed read request")
                address, count = struct.unpack(">HH", pdu[1:])
                if not 1 <= count <= 125:
                    raise ModbusException(0x03, "Invalid read count")
                table = self.holding if function == 0x03 else self.inputs
                values = self._read_registers(table, address, count)
                return bytes((function, count * 2)) + struct.pack(f">{count}H", *values)
            if function == 0x06:
                if len(pdu) != 5:
                    raise ModbusException(0x03, "Malformed single write request")
                address, value = struct.unpack(">HH", pdu[1:])
                self._write_registers(address, [value])
                return pdu
            if function == 0x10:
                if len(pdu) < 6:
                    raise ModbusException(0x03, "Malformed multiple write request")
                address, count, byte_count = struct.unpack(">HHB", pdu[1:6])
                if not 1 <= count <= 123 or byte_count != count * 2 or len(pdu) != 6 + byte_count:
                    raise ModbusException(0x03, "Invalid multiple write count")
                values = struct.unpack(f">{count}H", pdu[6:])
                self._write_registers(address, values)
                return struct.pack(">BHH", function, address, count)
            raise ModbusException(0x01, "Unsupported Modbus function")
        except ModbusException as error:
            LOGGER.warning("%s rejected Modbus request: %s", self.plc_id, error)
            return bytes((function | 0x80, error.code))

    def handle_cip(self, payload: bytes) -> bytes:
        parse_connected_packet(payload)
        if self.plc_id == "PLC1":
            try:
                parse_cip_request(payload)
            except ValueError as error:
                LOGGER.warning("%s rejected CIP service or path: %s", self.plc_id, error)
            else:
                snapshot = self.store.snapshot()
                values = {tag_id: snapshot[tag_id] for tag_id in CIP_RESPONSE_FIELDS}
                return build_cip_response(values, request=payload)
        if self.plc_id != "PLC1" and not self._reported_unsupported_cip:
            LOGGER.info("%s CIP service is not supported; use Modbus", self.plc_id)
            self._reported_unsupported_cip = True
        return build_cip_service_not_supported(payload)

    def _peer_tag(self, plc_id: str, tag_id: str) -> TagValue:
        tag = self.store.catalog[tag_id]
        if tag["plc_id"] != plc_id:
            raise ValueError(f"{tag_id} does not belong to {plc_id}")
        host, port = self.peers[plc_id]
        if tag["data_type"] == "float32":
            registers = read_registers(host, port, 0x04, tag["modbus"]["input_register"], 2)
            value = registers_to_float32(registers[0], registers[1])
            if not math.isfinite(value):
                raise ValueError(f"Non-finite network reading for {tag_id}")
            return value
        return read_registers(host, port, 0x03, tag["modbus"]["holding_register"], 1)[0]

    def _network_read(self, plc_id: str, tag_id: str) -> TagValue | None:
        try:
            return self._peer_tag(plc_id, tag_id)
        except (OSError, ConnectionError, ModbusException, ValueError) as error:
            LOGGER.warning("%s could not read %s from %s: %s", self.plc_id, tag_id, plc_id, error)
            return None

    def control_step(self) -> None:
        metadata = self.store.metadata()
        if metadata["plant_mode"] != "Auto" or metadata["running"] != "1":
            return
        values = self.store.snapshot()
        thresholds = self.store.graph["alarm_thresholds"]["thresholds"]
        changes: dict[str, TagValue] = {}

        def hysteresis(measurement: float, tag_id: str, threshold_tag: str) -> None:
            limits = thresholds[threshold_tag]
            if measurement <= limits["L"]:
                changes[tag_id] = 2
            elif measurement >= limits["H"]:
                changes[tag_id] = 1

        if self.plc_id == "PLC1":
            hysteresis(float(values["LIT-101"]), "MV-101", "LIT-101")
            level = self._network_read("PLC3", "LIT-301")
            if level is None:
                changes["P-101"] = 1
            else:
                hysteresis(float(level), "P-101", "LIT-301")
        elif self.plc_id == "PLC2":
            level = self._network_read("PLC3", "LIT-301")
            if level is None:
                changes["MV-201"] = 1
            else:
                hysteresis(float(level), "MV-201", "LIT-301")
            flow = self._network_read("PLC1", "FIT-201")
            if flow is None or float(flow) <= thresholds["FIT-201"]["L"]:
                changes.update({"P-201": 1, "P-203": 1, "P-205": 1})
            else:
                changes["P-201"] = 2 if float(values["AIT-201"]) < 250.0 else 1
                changes["P-203"] = 2 if float(values["AIT-202"]) > 6.8 else 1
                changes["P-205"] = 2 if float(values["AIT-203"]) < 350.0 else 1
        elif self.plc_id == "PLC3":
            level = self._network_read("PLC4", "LIT-401")
            if level is None:
                changes.update({"P-301": 1, "MV-302": 1})
            else:
                hysteresis(float(level), "P-301", "LIT-401")
                hysteresis(float(level), "MV-302", "LIT-401")
            if float(values["DPIT-301"]) >= thresholds["DPIT-301"]["H"]:
                changes["MV-301"] = 2
            elif float(values["DPIT-301"]) <= thresholds["DPIT-301"]["L"]:
                changes["MV-301"] = 1
        elif self.plc_id == "PLC4":
            level = float(values["LIT-401"])
            if level >= thresholds["LIT-401"]["L"]:
                changes.update({"P-401": 2, "UV-401": 2})
            elif level <= thresholds["LIT-401"]["LL"]:
                changes.update({"P-401": 1, "UV-401": 1})
        elif self.plc_id == "PLC5":
            uv = self._network_read("PLC4", "UV-401")
            flow = self._network_read("PLC4", "FIT-401")
            active = uv == 2 and flow is not None and float(flow) > thresholds["FIT-401"]["L"]
            state = 2 if active else 1
            changes.update({"P-501": state, "MV-501": state, "MV-502": state})
        elif self.plc_id == "PLC6":
            valve = self._network_read("PLC3", "MV-301")
            changes["P-602"] = 2 if valve == 2 else 1
        if changes:
            self.store.update_tags_if_auto_running(changes)

    def _control_loop(self) -> None:
        while not self._stop.is_set():
            self.control_step()
            self._stop.wait(self.control_interval)


def _peer_argument(value: str) -> tuple[str, tuple[str, int]]:
    try:
        plc_id, endpoint = value.split("=", 1)
        host, port_text = endpoint.rsplit(":", 1)
        port = int(port_text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("peer must be PLCn=host:port") from error
    if plc_id not in {f"PLC{number}" for number in range(1, 8)} or not host or not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("peer must be PLCn=host:port with a valid port")
    return plc_id, (host, port)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plc-id", choices=[f"PLC{number}" for number in range(1, 8)], required=True)
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--modbus-port", type=int, default=502)
    parser.add_argument("--cip-port", type=int, default=44818)
    parser.add_argument("--peer", type=_peer_argument, action="append", default=[])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    node = PLCNode(
        args.plc_id,
        StateStore(args.db),
        host=args.host,
        modbus_port=args.modbus_port,
        cip_port=args.cip_port,
        peers=dict(args.peer),
    )
    node.start()
    LOGGER.info("%s listening on Modbus %s and CIP %s", args.plc_id, node.modbus_port, node.cip_port)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        LOGGER.info("Stopping %s", args.plc_id)
    finally:
        node.stop()


if __name__ == "__main__":
    main()
