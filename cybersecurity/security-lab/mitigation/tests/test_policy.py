#!/usr/bin/env python3
"""Unit tests for the SWaT Modbus firewall policy engine (no network needed).

Run from security-lab/mitigation:
    python -m pytest tests/ -v
"""
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import policy as P  # noqa: E402

HMI_IP = "192.168.1.100"
PLC2_IP = "192.168.1.20"
ATTACKER_IP = "192.168.1.250"


def frame(fc: int, address: int = 0, extra: bytes = b"\x00\x00", tx=1, unit=1) -> bytes:
    pdu = bytes([fc]) + address.to_bytes(2, "big") + extra
    return (tx.to_bytes(2, "big") + b"\x00\x00"
            + (1 + len(pdu)).to_bytes(2, "big") + bytes([unit]) + pdu)


def write_multi_frame(address: int, values: list[int]) -> bytes:
    count = len(values)
    pdu = struct.pack(">BHHB", 0x10, address, count, count * 2) + struct.pack(f">{count}H", *values)
    return (b"\x00\x01\x00\x00" + (1 + len(pdu)).to_bytes(2, "big") + b"\x01" + pdu)


def make_engine(**kw) -> P.PolicyEngine:
    roles = {
        ip: P.Role("plant_read_only", {P.FC_READ_HOLDING, P.FC_READ_INPUT})
        for ip in (HMI_IP, PLC2_IP)
    }
    params = dict(roles_by_ip=roles, default_deny=True,
                  max_conns_per_ip=4, rate_limit_per_sec=1000, rate_burst=1000)
    params.update(kw)
    return P.PolicyEngine(**params)


# ---- parsing ----------------------------------------------------------------
def test_parse_write_single():
    req = P.parse_request(frame(P.FC_WRITE_SINGLE, address=2, extra=(2).to_bytes(2, "big")))
    assert req.ok and req.function_code == P.FC_WRITE_SINGLE and req.address == 2 and req.is_write


def test_parse_write_multiple_sensor_mirror():
    req = P.parse_request(write_multi_frame(100, [0x0000, 0x43d2]))  # float32 words
    assert req.ok and req.function_code == P.FC_WRITE_MULTIPLE and req.address == 100


def test_parse_rejects_short():
    assert not P.parse_request(b"\x00\x01\x00").ok


# ---- connection admission ---------------------------------------------------
def test_attacker_connection_dropped():
    assert make_engine().admit_connection(ATTACKER_IP, 0).action is P.Action.DROP_CONN


def test_hmi_connection_admitted():
    assert make_engine().admit_connection(HMI_IP, 0).action is P.Action.ALLOW


def test_connection_cap():
    assert make_engine(max_conns_per_ip=2).admit_connection(HMI_IP, 2).action is P.Action.DROP_CONN


# ---- Attack 1: command injection (actuator write) ---------------------------
def test_attacker_actuator_write_dropped():
    req = P.parse_request(frame(P.FC_WRITE_SINGLE, address=2, extra=(2).to_bytes(2, "big")))
    assert make_engine().evaluate(ATTACKER_IP, req).action is P.Action.DROP_CONN


def test_hmi_cannot_write_actuator():
    req = P.parse_request(frame(P.FC_WRITE_SINGLE, address=2, extra=(2).to_bytes(2, "big")))
    d = make_engine().evaluate(HMI_IP, req)
    assert d.action is P.Action.DENY and d.exception_code == P.EXC_ILLEGAL_FUNCTION


# ---- Attack 2: sensor FDI (write to mirror 100+) ----------------------------
def test_hmi_cannot_write_sensor_mirror():
    req = P.parse_request(write_multi_frame(100, [0x0000, 0x43d2]))
    d = make_engine().evaluate(HMI_IP, req)
    assert d.action is P.Action.DENY and d.exception_code == P.EXC_ILLEGAL_FUNCTION


def test_attacker_sensor_fdi_dropped():
    req = P.parse_request(write_multi_frame(100, [0x0000, 0x43d2]))
    assert make_engine().evaluate(ATTACKER_IP, req).action is P.Action.DROP_CONN


# ---- reads preserved (availability) -----------------------------------------
def test_hmi_read_holding_allowed():
    req = P.parse_request(frame(P.FC_READ_HOLDING, address=0, extra=(6).to_bytes(2, "big")))
    assert make_engine().evaluate(HMI_IP, req).action is P.Action.ALLOW


def test_hmi_read_input_allowed():
    req = P.parse_request(frame(P.FC_READ_INPUT, address=100, extra=(2).to_bytes(2, "big")))
    assert make_engine().evaluate(HMI_IP, req).action is P.Action.ALLOW


# ---- a role explicitly permitted to write one register ----------------------
def test_scoped_write_allowed_when_whitelisted():
    roles = {PLC2_IP: P.Role("maint", {P.FC_WRITE_SINGLE}, allowed_holding_writes=[(2, 2)])}
    eng = P.PolicyEngine(roles_by_ip=roles, rate_limit_per_sec=1000, rate_burst=1000)
    ok = P.parse_request(frame(P.FC_WRITE_SINGLE, address=2, extra=(2).to_bytes(2, "big")))
    bad = P.parse_request(frame(P.FC_WRITE_SINGLE, address=3, extra=(2).to_bytes(2, "big")))
    assert eng.evaluate(PLC2_IP, ok).action is P.Action.ALLOW
    d = eng.evaluate(PLC2_IP, bad)
    assert d.action is P.Action.DENY and d.exception_code == P.EXC_ILLEGAL_DATA_ADDRESS


# ---- rate limiting / DoS ----------------------------------------------------
def test_rate_limit_blocks_flood():
    eng = make_engine(rate_limit_per_sec=5, rate_burst=5)
    req = P.parse_request(frame(P.FC_READ_HOLDING, address=0, extra=(1).to_bytes(2, "big")))
    actions = [eng.evaluate(HMI_IP, req).action for _ in range(50)]
    assert actions.count(P.Action.ALLOW) <= 6
    assert actions.count(P.Action.DENY) >= 40


# ---- exception builder ------------------------------------------------------
def test_exception_response():
    req = P.parse_request(frame(P.FC_WRITE_SINGLE, address=2, extra=(2).to_bytes(2, "big")))
    resp = P.build_exception_response(req, P.EXC_ILLEGAL_FUNCTION)
    assert resp[7] == (P.FC_WRITE_SINGLE | 0x80) and resp[8] == P.EXC_ILLEGAL_FUNCTION


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
