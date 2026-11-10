"""Minimal Modbus-TCP client helpers for the specified register functions."""

import socket
import struct
from collections.abc import Sequence


MBAP_HEADER = struct.Struct(">HHHB")


class ModbusException(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def receive_exact(sock: socket.socket, length: int, *, allow_eof: bool = False) -> bytes | None:
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            if allow_eof and not data:
                return None
            raise ConnectionError("Connection closed in the middle of a protocol frame")
        data.extend(chunk)
    return bytes(data)


def exchange(
    host: str,
    port: int,
    pdu: bytes,
    *,
    unit_id: int = 1,
    timeout: float = 1.0,
) -> bytes:
    if not pdu:
        raise ValueError("Modbus request PDU must not be empty")
    transaction = 1
    frame = MBAP_HEADER.pack(transaction, 0, len(pdu) + 1, unit_id) + pdu
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(frame)
        header = receive_exact(sock, MBAP_HEADER.size)
        if header is None:
            raise ConnectionError("Missing Modbus response header")
        response_id, protocol, length, response_unit = MBAP_HEADER.unpack(header)
        if response_id != transaction or protocol != 0 or response_unit != unit_id:
            raise ValueError("Invalid Modbus response header")
        if not 2 <= length <= 254:
            raise ValueError("Invalid Modbus response length")
        response = receive_exact(sock, length - 1)
    if response is None or not response:
        raise ConnectionError("Missing Modbus response PDU")
    if response[0] == (pdu[0] | 0x80):
        if len(response) != 2:
            raise ValueError("Malformed Modbus exception response")
        raise ModbusException(response[1], f"Modbus exception code {response[1]}")
    if response[0] != pdu[0]:
        raise ValueError("Modbus response function does not match request")
    return response


def read_registers(
    host: str,
    port: int,
    function: int,
    address: int,
    count: int,
    *,
    timeout: float = 1.0,
) -> list[int]:
    if function not in (0x03, 0x04):
        raise ValueError("Read function must be 0x03 or 0x04")
    if not 0 <= address <= 0xFFFF or not 1 <= count <= 125 or address + count > 0x10000:
        raise ValueError("Invalid Modbus read address or count")
    response = exchange(
        host, port, struct.pack(">BHH", function, address, count), timeout=timeout
    )
    if len(response) != 2 + count * 2 or response[1] != count * 2:
        raise ValueError("Malformed Modbus register response")
    return list(struct.unpack(f">{count}H", response[2:]))


def write_single_register(
    host: str, port: int, address: int, value: int, *, timeout: float = 1.0
) -> None:
    request = struct.pack(">BHH", 0x06, address, value)
    if exchange(host, port, request, timeout=timeout) != request:
        raise ValueError("Malformed Modbus single-register write response")


def write_multiple_registers(
    host: str,
    port: int,
    address: int,
    values: Sequence[int],
    *,
    timeout: float = 1.0,
) -> None:
    count = len(values)
    if not 1 <= count <= 123 or not 0 <= address <= 0xFFFF or address + count > 0x10000:
        raise ValueError("Invalid Modbus write address or count")
    request = struct.pack(">BHHB", 0x10, address, count, count * 2)
    request += struct.pack(f">{count}H", *values)
    response = exchange(host, port, request, timeout=timeout)
    if response != struct.pack(">BHH", 0x10, address, count):
        raise ValueError("Malformed Modbus multiple-register write response")
