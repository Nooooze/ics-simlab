#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# IoT-SimLab security lab -- minimal Modbus-TCP client for the attack scripts
#
# Self-contained (standard library only) so it runs inside the `attacker`
# container without any import-path setup. Mirrors the register convention in
# specs/02_plc_register_map.json.
#
# Use ONLY against the local SWaT twin you run yourself, from the PCN-only
# `attacker` workstation. Never against real OT.
# -----------------------------------------------------------------------------
"""Tiny Modbus-TCP client: read/write holding and input registers, float32 codec.

Register convention (specs/02_plc_register_map.json)
----------------------------------------------------
- Port 502, Unit ID 1 on each PLC.
- Actuators/switches  -> holding registers, uint16 (1 = Stopped/Closed,
  2 = Running/Open). Read FC03, write FC06/FC16.
- Continuous sensors  -> input registers (read FC04), ALSO mirrored at holding
  registers 100+ "for fault injection". float32 little-endian, low word first:
  low, high = struct.unpack("<HH", struct.pack("<f", value)).
"""

from __future__ import annotations

import socket
import struct

MBAP = struct.Struct(">HHHB")  # transaction, protocol, length, unit


class ModbusError(Exception):
    def __init__(self, code: int):
        super().__init__(f"Modbus exception code {code}")
        self.code = code


def _exchange(host: str, port: int, pdu: bytes, *, unit: int = 1,
              timeout: float = 2.0) -> bytes:
    frame = MBAP.pack(1, 0, len(pdu) + 1, unit) + pdu
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(frame)
        header = _recv(sock, MBAP.size)
        _, protocol, length, _ = MBAP.unpack(header)
        if protocol != 0 or not 2 <= length <= 254:
            raise ValueError("Invalid Modbus response header")
        response = _recv(sock, length - 1)
    if response[0] == (pdu[0] | 0x80):
        raise ModbusError(response[1])
    if response[0] != pdu[0]:
        raise ValueError("Modbus function mismatch")
    return response


def _recv(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed mid-frame")
        buf.extend(chunk)
    return bytes(buf)


def read_holding(host: str, port: int, address: int, count: int = 1) -> list[int]:
    resp = _exchange(host, port, struct.pack(">BHH", 0x03, address, count))
    return list(struct.unpack(f">{count}H", resp[2:]))


def read_input(host: str, port: int, address: int, count: int = 1) -> list[int]:
    resp = _exchange(host, port, struct.pack(">BHH", 0x04, address, count))
    return list(struct.unpack(f">{count}H", resp[2:]))


def write_single_register(host: str, port: int, address: int, value: int) -> None:
    _exchange(host, port, struct.pack(">BHH", 0x06, address, value))


def write_multiple_registers(host: str, port: int, address: int,
                             values: list[int]) -> None:
    count = len(values)
    pdu = struct.pack(">BHHB", 0x10, address, count, count * 2)
    pdu += struct.pack(f">{count}H", *values)
    _exchange(host, port, pdu)


# ---- float32 sensor helpers (low word first, little-endian) -----------------
def float_to_words(value: float) -> list[int]:
    return list(struct.unpack("<HH", struct.pack("<f", value)))


def words_to_float(low: int, high: int) -> float:
    return struct.unpack("<f", struct.pack("<HH", low, high))[0]


def write_sensor_mirror(host: str, port: int, mirror_address: int,
                        value: float) -> None:
    """Spoof a float32 sensor via its holding-register mirror (addr 100+)."""
    write_multiple_registers(host, port, mirror_address, float_to_words(value))


def read_sensor(host: str, port: int, input_address: int) -> float:
    low, high = read_input(host, port, input_address, 2)
    return words_to_float(low, high)
