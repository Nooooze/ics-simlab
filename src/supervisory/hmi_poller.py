"""Poll PLC1-PLC6 over Modbus and connected EtherNet/IP at 1 Hz."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
import math
import socket
import struct
import time
from collections.abc import Mapping

from src.common.codec import (
    build_cip_request,
    parse_cip_response,
    parse_connected_packet,
    registers_to_float32,
)
from src.common.modbus import ModbusException, read_registers, receive_exact
from src.common.specs import load_network_topology, load_register_map
from src.hil_physics.state import DEFAULT_DB, StateStore, TagValue, utc_timestamp


LOGGER = logging.getLogger(__name__)
_HEADER_SIZE = 24


@dataclass(frozen=True)
class PLCAddress:
    host: str
    modbus_port: int = 502
    cip_port: int = 44818


class CIPClient:
    def __init__(
        self,
        endpoint: PLCAddress,
        *,
        source_host: str = "",
        source_port: int = 0,
        timeout: float = 1.0,
    ):
        self.endpoint = endpoint
        self.source_host = source_host
        self.source_port = source_port
        self.timeout = timeout
        self._socket: socket.socket | None = None

    def close(self) -> None:
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def request(self) -> bytes:
        request = build_cip_request()
        try:
            if self._socket is None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._socket = sock
                sock.settimeout(self.timeout)
                if self.source_host or self.source_port:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.bind((self.source_host, self.source_port))
                sock.connect((self.endpoint.host, self.endpoint.cip_port))
            self._socket.sendall(request)
            header = receive_exact(self._socket, _HEADER_SIZE)
            if header is None:
                raise ConnectionError("Missing EtherNet/IP response header")
            length = struct.unpack_from("<H", header, 2)[0]
            body = receive_exact(self._socket, length)
            if body is None:
                raise ConnectionError("Missing EtherNet/IP response body")
            response = header + body
            expected = parse_connected_packet(request)
            actual = parse_connected_packet(response)
            if (
                actual.session_handle != expected.session_handle
                or actual.sender_context != expected.sender_context
                or actual.sequence != expected.sequence
            ):
                raise ValueError("EtherNet/IP response does not match the request")
            return response
        except (OSError, ConnectionError, ValueError, struct.error):
            self.close()
            raise


@dataclass
class PollResult:
    values: dict[str, TagValue]
    sources: dict[str, str]
    errors: list[str]


class HMIPoller:
    def __init__(
        self,
        store: StateStore,
        *,
        peers: Mapping[str, PLCAddress] | None = None,
        source_host: str = "",
        source_port: int = 49667,
    ):
        self.store = store
        topology = load_network_topology()
        self.plcs = load_register_map()["plcs"]
        self.peers = {
            plc_id: PLCAddress(topology["primary_container_ips"][plc_id])
            for plc_id in self.plcs
        }
        if peers:
            self.peers.update(peers)
        self.clients = {
            plc_id: CIPClient(
                self.peers[plc_id],
                source_host=source_host if plc_id == "PLC1" else "",
                source_port=source_port if plc_id == "PLC1" else 0,
            )
            for plc_id in self.plcs
        }
        self._pool = ThreadPoolExecutor(max_workers=len(self.plcs))
        self._reported_unsupported: set[str] = set()

    def close(self) -> None:
        self._pool.shutdown(wait=True)
        for client in self.clients.values():
            client.close()

    def _read_modbus(self, plc_id: str) -> dict[str, TagValue]:
        endpoint = self.peers[plc_id]
        tags = self.plcs[plc_id]["tags"]
        discrete = [tag for tag in tags if tag["data_type"] == "uint16"]
        continuous = [tag for tag in tags if tag["data_type"] == "float32"]
        discrete_start = discrete[0]["modbus"]["holding_register"]
        input_start = continuous[0]["modbus"]["input_register"]
        discrete_words = read_registers(
            endpoint.host, endpoint.modbus_port, 0x03, discrete_start, len(discrete)
        )
        input_words = read_registers(
            endpoint.host, endpoint.modbus_port, 0x04, input_start, 2 * len(continuous)
        )
        values: dict[str, TagValue] = {}
        for tag in discrete:
            index = tag["modbus"]["holding_register"] - discrete_start
            values[tag["tag_id"]] = self.store._validate_tag_value(
                tag["tag_id"], discrete_words[index]
            )
        for tag in continuous:
            index = tag["modbus"]["input_register"] - input_start
            value = registers_to_float32(input_words[index], input_words[index + 1])
            values[tag["tag_id"]] = self.store._validate_tag_value(tag["tag_id"], value)
        return values

    def _poll_plc(self, plc_id: str) -> PollResult:
        values: dict[str, TagValue] = {}
        sources: dict[str, str] = {}
        errors: list[str] = []
        try:
            values = self._read_modbus(plc_id)
            sources = {tag_id: "Modbus" for tag_id in values}
        except (OSError, ConnectionError, ModbusException, ValueError) as error:
            errors.append(f"Modbus: {error}")

        try:
            response = self.clients[plc_id].request()
            packet = parse_connected_packet(response)
            if plc_id == "PLC1":
                cip_values = parse_cip_response(response)
                cip_values = {
                    tag_id: self.store._validate_tag_value(tag_id, value)
                    for tag_id, value in cip_values.items()
                }
                values.update(cip_values)
                sources.update({tag_id: "CIP" for tag_id in cip_values})
            elif packet.cip_data == bytes.fromhex("cc 00 08 00"):
                if plc_id not in self._reported_unsupported:
                    LOGGER.info("%s CIP is not supported; using its Modbus registers", plc_id)
                    self._reported_unsupported.add(plc_id)
            else:
                raise ValueError("Unexpected CIP response for a PLC without a published layout")
        except (OSError, ConnectionError, ValueError, struct.error) as error:
            errors.append(f"CIP: {error}")
        return PollResult(values, sources, errors)

    def poll_once(self) -> dict[str, PollResult]:
        futures = {plc_id: self._pool.submit(self._poll_plc, plc_id) for plc_id in self.plcs}
        results = {plc_id: future.result() for plc_id, future in futures.items()}
        observed: dict[str, tuple[TagValue, str, str]] = {}
        for plc_id, result in results.items():
            quality = "Degraded" if result.errors else "Good"
            for error in result.errors:
                LOGGER.warning("%s polling failed: %s", plc_id, error)
            for tag_id, value in result.values.items():
                observed[tag_id] = (value, result.sources[tag_id], quality)
        unavailable = set(self.store.catalog) - set(observed)
        self.store.publish_observations(observed, unavailable, utc_timestamp())
        return results

    def run(self, *, interval: float = 1.0, steps: int | None = None) -> None:
        if not math.isfinite(interval) or interval <= 0 or (steps is not None and steps <= 0):
            raise ValueError("Polling interval and step count must be positive")
        deadline = time.monotonic()
        count = 0
        while steps is None or count < steps:
            self.poll_once()
            count += 1
            if steps is not None and count >= steps:
                break
            deadline += interval
            time.sleep(max(0.0, deadline - time.monotonic()))


def _peer_argument(value: str) -> tuple[str, PLCAddress]:
    try:
        plc_id, endpoint = value.split("=", 1)
        host, modbus_text, cip_text = endpoint.rsplit(":", 2)
        modbus_port, cip_port = int(modbus_text), int(cip_text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("peer must be PLCn=host:modbus-port:cip-port") from error
    if (
        plc_id not in {f"PLC{number}" for number in range(1, 7)}
        or not host
        or not 1 <= modbus_port <= 65535
        or not 1 <= cip_port <= 65535
    ):
        raise argparse.ArgumentTypeError("peer has an invalid PLC, host, or port")
    return plc_id, PLCAddress(host, modbus_port, cip_port)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--source-host", default="")
    parser.add_argument("--source-port", type=int, default=49667)
    parser.add_argument("--peer", type=_peer_argument, action="append", default=[])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    poller = HMIPoller(
        StateStore(args.db),
        peers=dict(args.peer),
        source_host=args.source_host,
        source_port=args.source_port,
    )
    try:
        poller.run(interval=args.interval, steps=args.steps)
    except KeyboardInterrupt:
        LOGGER.info("Stopping HMI poller")
    finally:
        poller.close()


if __name__ == "__main__":
    main()
