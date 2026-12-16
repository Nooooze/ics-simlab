#!/usr/bin/env python3
# -----------------------------------------------------------------------------
# IoT-SimLab security lab -- Modbus firewall / protective proxy for the SWaT twin
#
# Sits between Modbus-TCP clients and a PLC and enforces:
#   * source-IP allowlist (unknown sources refused at connect time)
#   * per-role function-code allowlist (plant clients may only READ, FC03/04)
#   * write policy: FC06/FC16 are denied for everyone by default, because no
#     legitimate actor writes a PLC over Modbus in this testbed (the control
#     logic writes the shared state DB directly; the HMI only polls)
#   * per-source rate limit + connection cap (anti-flood)
#   * logging of every denied frame, annotated with the target tag (IDS-style)
#
# Defends both lab attacks:
#   Attack 1 (command injection): FC06/FC16 writes to actuator registers -> denied.
#   Attack 2 (sensor FDI):        FC16 writes to the 100+ sensor mirror -> denied.
#   The attacker IP (192.168.1.250) is not on the allowlist -> dropped outright.
# -----------------------------------------------------------------------------
"""Async Modbus-TCP firewall proxy. Policy lives in policy.py / policy.json."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections import defaultdict
from pathlib import Path

import policy as P

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s [modbus-fw] %(message)s")
log = logging.getLogger("modbus-fw")

FC_BY_NAME = {name: code for code, name in P.FC_NAMES.items()}


def _load_register_annotations(plc_id: str | None) -> dict[int, str]:
    """Map holding-register address -> human label for the fronted PLC (best effort)."""
    if not plc_id:
        return {}
    here = Path(__file__).resolve()
    candidates = [
        here.parents[2] / "specs" / "02_plc_register_map.json",   # repo layout
        Path("/app/specs/02_plc_register_map.json"),              # in-container
    ]
    for path in candidates:
        if path.exists():
            data = json.loads(path.read_text())
            tags = data["plcs"].get(plc_id, {}).get("tags", [])
            labels: dict[int, str] = {}
            for tag in tags:
                mb = tag["modbus"]
                if "holding_register" in mb:
                    labels[mb["holding_register"]] = f"{tag['tag_id']} (actuator)"
                if "holding_register_mirror" in mb:
                    labels[mb["holding_register_mirror"]] = f"{tag['tag_id']} (sensor mirror)"
                    labels[mb["holding_register_mirror"] + 1] = f"{tag['tag_id']} (sensor mirror)"
            return labels
    return {}


def load_policy(path: str):
    cfg = json.loads(Path(path).read_text())
    roles_by_ip: dict[str, P.Role] = {}
    for role_cfg in cfg.get("roles", []):
        fcs = set()
        for name in role_cfg.get("allowed_function_codes", []):
            if name not in FC_BY_NAME:
                raise ValueError(f"unknown function code name in policy: {name}")
            fcs.add(FC_BY_NAME[name])
        role = P.Role(
            name=role_cfg["name"],
            allowed_function_codes=fcs,
            allowed_holding_writes=[tuple(r) for r in role_cfg.get("allowed_holding_writes", [])],
        )
        for ip in role_cfg.get("sources", []):
            roles_by_ip[ip] = role
    rl = cfg.get("rate_limit", {})
    engine = P.PolicyEngine(
        roles_by_ip=roles_by_ip,
        default_deny=cfg.get("default_deny", True),
        max_conns_per_ip=rl.get("max_conns_per_ip", 4),
        rate_limit_per_sec=rl.get("per_source_per_sec", 20.0),
        rate_burst=rl.get("burst", 40),
    )
    return cfg["listen"], cfg["backend"], cfg.get("plc_id"), engine


class Firewall:
    def __init__(self, listen, backend, engine, annotations):
        self.listen = listen
        self.backend = backend
        self.engine = engine
        self.annotations = annotations
        self.conns_per_ip: dict[str, int] = defaultdict(int)
        self.stats = defaultdict(int)

    async def read_frame(self, reader: asyncio.StreamReader) -> bytes | None:
        try:
            header = await reader.readexactly(6)
        except asyncio.IncompleteReadError:
            return None
        length = int.from_bytes(header[4:6], "big")
        try:
            return header + await reader.readexactly(length)
        except asyncio.IncompleteReadError:
            return None

    def _annotate(self, req: P.ModbusRequest) -> str:
        if req.address is None:
            return ""
        label = self.annotations.get(req.address)
        return f" [{label}]" if label else ""

    async def handle_client(self, reader, writer):
        peer = writer.get_extra_info("peername")
        src_ip = peer[0] if peer else "unknown"

        admit = self.engine.admit_connection(src_ip, self.conns_per_ip[src_ip])
        if admit.action is not P.Action.ALLOW:
            self.stats["conn_refused"] += 1
            log.warning("REFUSED connection from %s: %s", src_ip, admit.reason)
            writer.close()
            return

        self.conns_per_ip[src_ip] += 1
        log.info("ACCEPTED connection from %s (%d active)", src_ip, self.conns_per_ip[src_ip])

        try:
            backend_reader, backend_writer = await asyncio.open_connection(
                self.backend["host"], self.backend["port"])
        except OSError as exc:
            log.error("cannot reach backend %s:%s: %s",
                      self.backend["host"], self.backend["port"], exc)
            writer.close()
            self.conns_per_ip[src_ip] -= 1
            return

        async def client_to_backend():
            while True:
                frame = await self.read_frame(reader)
                if frame is None:
                    break
                req = P.parse_request(frame)
                decision = self.engine.evaluate(src_ip, req)
                if decision.action is P.Action.ALLOW:
                    self.stats["allowed"] += 1
                    backend_writer.write(frame)
                    await backend_writer.drain()
                elif decision.action is P.Action.DENY:
                    self.stats["denied"] += 1
                    log.warning("DENY  %s fc=%s addr=%s%s -> %s",
                                src_ip, req.fc_name, req.address,
                                self._annotate(req), decision.reason)
                    if decision.exception_code is not None and req.ok:
                        writer.write(P.build_exception_response(req, decision.exception_code))
                        await writer.drain()
                else:
                    self.stats["dropped_conn"] += 1
                    log.warning("DROP  connection from %s: %s", src_ip, decision.reason)
                    break

        async def backend_to_client():
            while True:
                data = await backend_reader.read(4096)
                if not data:
                    break
                writer.write(data)
                await writer.drain()

        try:
            await asyncio.gather(client_to_backend(), backend_to_client())
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            writer.close()
            backend_writer.close()
            self.conns_per_ip[src_ip] -= 1
            log.info("CLOSED %s (allowed=%d denied=%d)",
                     src_ip, self.stats["allowed"], self.stats["denied"])

    async def serve(self):
        server = await asyncio.start_server(self.handle_client,
                                            self.listen["host"], self.listen["port"])
        addrs = ", ".join(str(s.getsockname()) for s in server.sockets)
        log.info("Modbus firewall listening on %s -> backend %s:%s",
                 addrs, self.backend["host"], self.backend["port"])
        async with server:
            await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Modbus-TCP firewall / protective proxy (SWaT twin)")
    parser.add_argument("--policy", default=str(Path(__file__).with_name("policy.json")))
    parser.add_argument("--listen-host")
    parser.add_argument("--listen-port", type=int)
    parser.add_argument("--backend-host")
    parser.add_argument("--backend-port", type=int)
    args = parser.parse_args()

    try:
        listen, backend, plc_id, engine = load_policy(args.policy)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        sys.exit(f"[!] failed to load policy '{args.policy}': {exc}")

    if args.listen_host:
        listen["host"] = args.listen_host
    if args.listen_port:
        listen["port"] = args.listen_port
    if args.backend_host:
        backend["host"] = args.backend_host
    if args.backend_port:
        backend["port"] = args.backend_port

    fw = Firewall(listen, backend, engine, _load_register_annotations(plc_id))
    try:
        asyncio.run(fw.serve())
    except KeyboardInterrupt:
        log.info("shutting down")


if __name__ == "__main__":
    main()
