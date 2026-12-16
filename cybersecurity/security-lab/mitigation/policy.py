#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# IoT-SimLab security lab -- Modbus firewall: policy engine (network-free, testable)
# -----------------------------------------------------------------------------
"""Modbus-TCP frame parsing and the policy decision logic (standard library only).

Pure logic, no sockets, so it is unit-testable (tests/test_policy.py) and keeps
the proxy in modbus_firewall.py thin.

Modbus-TCP request framing
--------------------------
    MBAP header (7 bytes): transaction(2) protocol(2) length(2) unit(1)
    PDU: function(1) data(...)

Function codes used by the SWaT twin:
    0x03 read holding registers   (read)
    0x04 read input registers     (read)
    0x06 write single register    (write)
    0x10 write multiple registers (write)
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum

FC_READ_HOLDING = 0x03
FC_READ_INPUT = 0x04
FC_WRITE_SINGLE = 0x06
FC_WRITE_MULTIPLE = 0x10

READ_FCS = {FC_READ_HOLDING, FC_READ_INPUT}
WRITE_FCS = {FC_WRITE_SINGLE, FC_WRITE_MULTIPLE}
FC_NAMES = {
    0x03: "read_holding", 0x04: "read_input",
    0x06: "write_single", 0x10: "write_multiple",
}

# Modbus exception codes used when rejecting a frame
EXC_ILLEGAL_FUNCTION = 0x01
EXC_ILLEGAL_DATA_ADDRESS = 0x02
EXC_SERVER_FAILURE = 0x04


class Action(Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"            # reject this frame (Modbus exception), keep connection
    DROP_CONN = "DROP_CONN"  # close the connection (source not on allowlist / malformed)


@dataclass
class ModbusRequest:
    ok: bool
    transaction_id: int = 0
    unit_id: int = 0
    function_code: int = 0
    address: int | None = None
    quantity: int = 1
    error: str = ""

    @property
    def fc_name(self) -> str:
        return FC_NAMES.get(self.function_code, f"fc{self.function_code:#x}")

    @property
    def is_write(self) -> bool:
        return self.function_code in WRITE_FCS


def parse_request(data: bytes) -> ModbusRequest:
    if len(data) < 8:
        return ModbusRequest(ok=False, error="frame shorter than MBAP+FC")
    if int.from_bytes(data[2:4], "big") != 0:
        return ModbusRequest(ok=False, error="non-Modbus protocol id")
    length = int.from_bytes(data[4:6], "big")
    if length < 2 or len(data) < 6 + length:
        return ModbusRequest(ok=False, error="MBAP length mismatch")

    fc = data[7]
    address = None
    quantity = 1
    if fc in READ_FCS or fc in WRITE_FCS:
        if len(data) >= 10:
            address = int.from_bytes(data[8:10], "big")
        if fc in (FC_READ_HOLDING, FC_READ_INPUT, FC_WRITE_MULTIPLE) and len(data) >= 12:
            quantity = int.from_bytes(data[10:12], "big") or 1
    return ModbusRequest(
        ok=True,
        transaction_id=int.from_bytes(data[0:2], "big"),
        unit_id=data[6],
        function_code=fc,
        address=address,
        quantity=quantity,
    )


@dataclass
class Role:
    name: str
    allowed_function_codes: set[int]
    # inclusive holding-register ranges this role may write (default: none)
    allowed_holding_writes: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class Decision:
    action: Action
    reason: str
    exception_code: int | None = None


def _in_ranges(address: int | None, ranges: list[tuple[int, int]]) -> bool:
    return address is not None and any(lo <= address <= hi for lo, hi in ranges)


class PolicyEngine:
    def __init__(
        self,
        roles_by_ip: dict[str, Role],
        default_deny: bool = True,
        max_conns_per_ip: int = 4,
        rate_limit_per_sec: float = 20.0,
        rate_burst: int = 40,
    ):
        self.roles_by_ip = roles_by_ip
        self.default_deny = default_deny
        self.max_conns_per_ip = max_conns_per_ip
        self.rate_limit_per_sec = rate_limit_per_sec
        self.rate_burst = rate_burst
        self._buckets: dict[str, _TokenBucket] = {}

    def admit_connection(self, src_ip: str, current_conns: int) -> Decision:
        if self.roles_by_ip.get(src_ip) is None and self.default_deny:
            return Decision(Action.DROP_CONN, f"source {src_ip} not on allowlist")
        if current_conns >= self.max_conns_per_ip:
            return Decision(Action.DROP_CONN,
                            f"connection cap reached for {src_ip} "
                            f"({current_conns}/{self.max_conns_per_ip})")
        return Decision(Action.ALLOW, "connection admitted")

    def evaluate(self, src_ip: str, req: ModbusRequest) -> Decision:
        if not req.ok:
            return Decision(Action.DROP_CONN, f"malformed frame: {req.error}")

        role = self.roles_by_ip.get(src_ip)
        if role is None:
            if self.default_deny:
                return Decision(Action.DROP_CONN, f"source {src_ip} not on allowlist")
            role = _ALLOW_ALL

        bucket = self._buckets.setdefault(
            src_ip, _TokenBucket(self.rate_limit_per_sec, self.rate_burst))
        if not bucket.take():
            return Decision(Action.DENY, f"rate limit exceeded for {src_ip}",
                            exception_code=EXC_SERVER_FAILURE)

        if req.function_code not in role.allowed_function_codes:
            return Decision(Action.DENY,
                            f"function {req.fc_name} not permitted for role '{role.name}'",
                            exception_code=EXC_ILLEGAL_FUNCTION)

        if req.is_write and not _in_ranges(req.address, role.allowed_holding_writes):
            return Decision(Action.DENY,
                            f"write to holding register {req.address} not permitted "
                            f"for role '{role.name}'",
                            exception_code=EXC_ILLEGAL_DATA_ADDRESS)

        return Decision(Action.ALLOW, "permitted")


class _TokenBucket:
    def __init__(self, rate_per_sec: float, burst: int):
        self.rate = rate_per_sec
        self.capacity = float(burst)
        self.tokens = float(burst)
        self.updated = time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


_ALLOW_ALL = Role("allow_all", set(FC_NAMES), [(0, 65535)])


def build_exception_response(req: ModbusRequest, exception_code: int) -> bytes:
    pdu = bytes([req.function_code | 0x80, exception_code])
    mbap = (req.transaction_id.to_bytes(2, "big") + b"\x00\x00"
            + (1 + len(pdu)).to_bytes(2, "big") + bytes([req.unit_id]))
    return mbap + pdu
