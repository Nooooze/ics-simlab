# DDoS Flood Experiments — Results

Team: Group 2 (Cybersecurity). Experiments run against the `iot-simlab` testbed, from the `attacker` container on the PCN network (`192.168.1.0/24`).

Baseline health check before all experiments: `python3 -m pytest tests/integration` — 11/11 passed.

## Target 1: PLC2 (Modbus TCP, port 502)

- Script: `scripts/ddos_attack_plc2.py`
- Method: 20 threads, continuous Modbus `read holding registers` requests (function 0x03), 30 seconds, using the project's own `src/common/modbus.py` client
- Target address: `192.168.1.20` (PCN-side of dual-homed PLC2)

| Metric | Before | During attack |
|---|---|---|
| CPU usage | 0.74% | **169%** |
| Requests completed | — | 17,048 |
| Errors | — | 389 (~2.3%) |

**Finding:** severe CPU exhaustion; PLC2 remained largely responsive (only ~2.3% of requests failed) rather than crashing outright.

## Target 2: Historian (HTTP, port 8000)

- Script: `scripts/ddos_attack_historian.py`
- Method: 20 threads, continuous `GET /api/state` requests, 30 seconds, using Python's built-in `http.client`
- Target address: `192.168.1.200:8000` (PCN address)

| Metric | Before | During attack |
|---|---|---|
| CPU usage | 0.75% | **118.53%** |
| Requests completed | — | 6,962 |
| Errors | — | **0** |
| Process count (PIDS) | 6 | 25 |

**Finding:** heavy CPU load and a clear rise in concurrent worker processes/threads, but the Historian completed every single request with zero errors — more reliable under load than PLC2, despite lower raw throughput (heavier per-request cost over HTTP vs. Modbus).

## Target 3: HMI

- Port scan from the attacker container against `192.168.1.100`: ports 22, 80, 443, 502, 1883, 4840, 8000, 8080, 44818, 47808 all closed
- Confirmed in `docker-compose.yml`: the `scada_hmi` service has no `ports:` entry at all

**Finding:** the HMI exposes no listening service — it is purely a polling client (polls PLC1–PLC6), not a server. A connection-based flood attack does not apply to this component; this is a structural characteristic of the architecture, not a vulnerability or a gap in our testing.

## Summary comparison

| Target | Protocol | CPU idle → attack | Requests | Errors | Outcome |
|---|---|---|---|---|---|
| PLC2 | Modbus TCP | 0.74% → 169% | 17,048 | 389 (2.3%) | Overloaded, partially degraded |
| Historian | HTTP | 0.75% → 118.53% | 6,962 | 0 | Overloaded, fully reliable |
| HMI | — | — | — | — | Not a valid flood target (no listening service) |

## Next steps (not yet done)

- Mitigation test: Docker Compose CPU limit (`cpus: '0.1'`) on PLC2 and the Historian, re-run each attack, compare before/after
- Traffic capture/analysis (`tcpdump`/`scapy`) of normal vs. attack traffic
- IDS/anomaly-detection design and implementation
