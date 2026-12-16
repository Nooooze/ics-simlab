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

## Mitigations tested

Two mitigations were tried against PLC2 and the Historian: a Docker Compose CPU limit, and `iptables` per-source rate limiting. The CPU limit was discarded (see below) in favor of rate limiting, which is the mitigation we kept.

## Summary comparison (no mitigation)

| Target | Protocol | CPU idle → attack | Requests | Errors | Outcome |
|---|---|---|---|---|---|
| PLC2 | Modbus TCP | 0.74% → 169% | 17,048 | 389 (2.3%) | Overloaded, partially degraded |
| Historian | HTTP | 0.75% → 118.53% | 6,962 | 0 | Overloaded, fully reliable |
| HMI | — | — | — | — | Not a valid flood target (no listening service) |

## Mitigation test: Docker Compose CPU limit (`cpus: '0.1'`) — tried, then discarded

Briefly applied a hard CPU limit (10% of one core) to `plc2` and `historian` via `docker-compose.yml`. It capped host resource usage (169%→11% on PLC2, 118%→11% on Historian), but at the cost of making both targets far *less* available — error rates rose sharply (PLC2 ~2.3%→~54%; Historian 0→near-total failure), affecting all clients equally, not just the attacker. This punishes legitimate traffic the same as attack traffic and risks missed timing deadlines on real control hardware, so it was discarded in favor of rate limiting below. (This change has since been reverted — `docker-compose.yml` in the repo has no CPU limit.)

## Mitigation test: per-source rate limiting (`iptables` hashlimit) — adopted

A per-source rate limit is more targeted than the CPU cap: it throttles traffic from a source IP once it exceeds a threshold, so normal low-volume polling stays unaffected while a flood from one attacker gets dropped. Implemented as two `iptables` rules (one per target), applied via `mitigation/apply_rate_limit.sh` on the Docker host — this is a host-level firewall configuration, not a change to `docker-compose.yml`, so the rules must be (re-)applied on the host with `sudo ./mitigation/apply_rate_limit.sh` whenever the environment is rebuilt.

### PLC2, uncapped vs. rate-limited

| Metric | Uncapped | Rate-limited |
|---|---|---|
| CPU usage under attack | 169% | **2.85%** |
| Requests completed (30s) | 17,048 | **443** |
| Errors | 389 (~2.3%) | **591 (~57.2%)** |

### Historian, uncapped vs. rate-limited

| Metric | Uncapped | Rate-limited |
|---|---|---|
| CPU usage under attack | 118.53% | **6.48%** |
| Requests completed (30s) | 6,962 | **607** |
| Errors | 0 | **596 (~98.3%)** |
| Process count (PIDS) | 25 | **6 (baseline)** |

### Interpretation

CPU on both targets drops close to idle under rate limiting (169%→2.85% on PLC2, 118.53%→6.48% on Historian), and the Historian's process count returns to its exact idle baseline (6 PIDS) — the server itself was never put under load at all. The error rates shown (~57% on PLC2, ~98% on Historian) are the attacker's own blocked connection attempts, rejected at the firewall before ever reaching the target — not real clients failing. A legitimate client (HMI, Historian's own polling clients) making requests at a normal rate would not be throttled at all, since the rule is keyed per source IP.

**Conclusion: rate limiting is the mitigation we're adopting.** It protects the target's CPU without making the service unusable for legitimate traffic. Limitations worth noting: this does not help against a distributed attack from many source IPs (not demonstrated here, since this testbed's attacker only has one IP), and it is a network-layer control, not a fix for any underlying lack of resilience in the target's own code.

## Next steps (not yet done)

- Traffic capture/analysis (`tcpdump`/`scapy`) of normal vs. attack traffic
- IDS/anomaly-detection design and implementation
