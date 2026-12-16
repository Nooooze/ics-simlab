#!/usr/bin/env python3
"""End-to-end check: a stub Modbus-TCP PLC behind the real firewall proxy.

Everything runs on 127.0.0.1 (no Docker). Loopback cannot show different source
IPs, so the firewall is started twice with different roles for 127.0.0.1:

  1. role plant_read_only: a read passes THROUGH the proxy; an actuator write
     (FC06) and a sensor-mirror write (FC16) are both rejected with a Modbus
     exception.
  2. default-deny, 127.0.0.1 not listed: the connection is dropped.

Run from security-lab/mitigation:
    python tests/integration_check.py
"""
import asyncio
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import policy as P                    # noqa: E402
from modbus_firewall import Firewall  # noqa: E402

BACKEND = ("127.0.0.1", 15502)
PROXY = ("127.0.0.1", 15503)

results = []


def check(name, ok):
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")


# ---- stub Modbus PLC: FC03/04 return zeros, FC06/16 echo --------------------
async def stub_plc(reader, writer):
    try:
        while True:
            header = await reader.readexactly(6)
            length = int.from_bytes(header[4:6], "big")
            rest = await reader.readexactly(length)
            tx = header[0:2]
            unit = rest[0:1]
            pdu = rest[1:]
            fc = pdu[0]
            if fc in (0x03, 0x04):
                count = int.from_bytes(pdu[3:5], "big")
                body = bytes([fc, count * 2]) + b"\x00" * (count * 2)
            elif fc == 0x06:
                body = pdu
            elif fc == 0x10:
                body = pdu[0:5]
            else:
                body = bytes([fc | 0x80, 0x01])
            resp = tx + b"\x00\x00" + (1 + len(body)).to_bytes(2, "big") + unit + body
            writer.write(resp)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionResetError):
        pass
    finally:
        writer.close()


async def modbus_request(pdu: bytes) -> bytes:
    reader, writer = await asyncio.open_connection(*PROXY)
    frame = b"\x00\x01\x00\x00" + (1 + len(pdu)).to_bytes(2, "big") + b"\x01" + pdu
    writer.write(frame)
    await writer.drain()
    try:
        header = await asyncio.wait_for(reader.readexactly(6), timeout=2.0)
        length = int.from_bytes(header[4:6], "big")
        rest = await reader.readexactly(length)
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
        writer.close()
        return b""  # connection dropped by firewall
    writer.close()
    return rest[1:]  # strip unit id


def make_fw(role):
    roles = {"127.0.0.1": role} if role else {}
    engine = P.PolicyEngine(roles_by_ip=roles, default_deny=True,
                            rate_limit_per_sec=1000, rate_burst=1000)
    return Firewall({"host": PROXY[0], "port": PROXY[1]},
                    {"host": BACKEND[0], "port": BACKEND[1]}, engine, {})


async def run_proxy(fw):
    server = await asyncio.start_server(fw.handle_client, *PROXY)
    asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.2)
    return server


async def main():
    backend = await asyncio.start_server(stub_plc, *BACKEND)
    asyncio.create_task(backend.serve_forever())
    await asyncio.sleep(0.2)

    read_role = P.Role("plant_read_only", {P.FC_READ_HOLDING, P.FC_READ_INPUT})

    print("Scenario 1: role plant_read_only through the proxy")
    fw = make_fw(read_role)
    server = await run_proxy(fw)
    # read holding (FC03) -> should pass
    resp = await modbus_request(struct.pack(">BHH", 0x03, 0, 6))
    check("read_holding passes through proxy", bool(resp) and resp[0] == 0x03)
    # actuator write (FC06) -> exception
    resp = await modbus_request(struct.pack(">BHH", 0x06, 2, 2))
    check("actuator write (FC06) rejected with exception", bool(resp) and resp[0] == (0x06 | 0x80))
    # sensor mirror write (FC16) -> exception
    pdu = struct.pack(">BHHB", 0x10, 100, 2, 4) + struct.pack(">HH", 0x0000, 0x43d2)
    resp = await modbus_request(pdu)
    check("sensor FDI write (FC16) rejected with exception", bool(resp) and resp[0] == (0x10 | 0x80))
    server.close()
    await server.wait_closed()
    await asyncio.sleep(0.1)

    print("Scenario 2: default-deny, source not on allowlist")
    fw = make_fw(None)
    server = await run_proxy(fw)
    resp = await modbus_request(struct.pack(">BHH", 0x03, 0, 6))
    check("unlisted source cannot read (connection dropped)", resp == b"")
    server.close()
    await server.wait_closed()

    print()
    passed = sum(results)
    print(f"RESULT: {passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
