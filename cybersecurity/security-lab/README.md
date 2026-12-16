# IoT-SimLab (SWaT) Security Lab — Group 2: Two Attacks + Countermeasure

Group 2 (Cybersecurity) deliverable for the SWaT digital twin: two repeatable
Modbus-TCP attacks and one countermeasure (a Modbus firewall), compared against
normal operation. Everything runs on the isolated `pcn_net`.

> **Ethics / scope:** run these only against the SWaT twin you start yourself,
> from the PCN-only `attacker` container. Never against real OT. The attacker is
> deliberately network-only (`192.168.1.250`), with no state-volume mount, so it
> can act **only over Modbus** — exactly the threat model the project intends.

```
security-lab/
├── attacks/
│   ├── swat_modbus.py               minimal Modbus-TCP client (stdlib only)
│   ├── attack1_command_injection.py Attack 1 — actuator command injection (T-101 overflow)
│   └── attack2_sensor_fdi.py        Attack 2 — LIT-101 sensor false data injection
├── mitigation/
│   ├── policy.py                    Modbus frame parser + policy engine (testable)
│   ├── modbus_firewall.py           async TCP firewall proxy
│   ├── policy.json                  allowlist + function-code policy
│   └── tests/
│       ├── test_policy.py           15 unit tests (no network)
│       └── integration_check.py     end-to-end: stub PLC behind the real proxy
└── docker-compose.security.yml      adds the firewall + mounts scripts into attacker
```

## 0. Bring up the lab and the security overlay

From the repository root:

```bash
docker compose -f docker-compose.yml -f security-lab/docker-compose.security.yml up --build -d
docker compose ps
```

Enable automatic control so the plant actually runs:

```bash
curl -s -X POST http://127.0.0.1:8000/api/control \
  -H 'Content-Type: application/json' \
  -d '{"command":"Start","plant_mode":"Auto"}'
```

Watch the plant state (the operator's view):

```bash
watch -n1 "curl -s http://127.0.0.1:8000/api/state | python3 -m json.tool | grep -A4 LIT-101"
```

Open a shell on the attacker workstation:

```bash
docker compose exec attacker bash
cd /app/security-lab/attacks
```

---

## Attack 1 — Unauthorized Command Injection  (MITRE ATT&CK for ICS **T0855 / T0831**)

Actuators are holding registers (write FC06/FC16). On PLC1: `reg 0 = P-101`,
`reg 1 = P-102` (outlet pumps), `reg 2 = MV-101` (inlet valve). The attack forces
the inlet **open** and both outlet pumps **stopped**, so raw-water tank T-101
fills and never drains. We rewrite every ~0.3 s to out-race the 1 Hz control
loop; `LIT-101` climbs past H (800) and HH (1200) mm → **overflow**.

```bash
python3 attack1_command_injection.py --duration 120
python3 attack1_command_injection.py --duration 120 --restore   # reset at the end
```

**Observe:** `LIT-101` in `/api/state` rises out of its normal band. Impact:
Manipulation of Control / Loss of Availability.

---

## Attack 2 — Sensor False Data Injection  (MITRE ATT&CK for ICS **T0856 / T0832**)

Continuous sensors are read as input registers, but the register map also mirrors
each float32 sensor at holding registers **100+ “for fault injection”**. We write
a fake `LIT-101` value (FC16, low word first) to mirror register 100. Two effects
— the classic SWaT sensor-spoofing attack:

- **Manipulation of View** — the HMI/Historian report a low, “safe” level.
- **Manipulation of Control** — PLC1 opens MV-101 whenever `LIT-101 ≤ L (500)`,
  so the spoof keeps the inlet open and the real tank fills.

```bash
python3 attack2_sensor_fdi.py --duration 120                 # spoof LIT-101 = 300 mm
python3 attack2_sensor_fdi.py --value 250 --duration 120
```

**Coordinated “overflow while blind” (two attacker shells):**

```bash
# shell A — sabotage
python3 attack1_command_injection.py --duration 150
# shell B — hide it
python3 attack2_sensor_fdi.py --value 300 --duration 150
```

> **Scope note:** the spoof competes with the 1 Hz physics engine, which recomputes
> `LIT-101` from tank volume each second, so we write at high rate to win most of
> the HMI/control reads.

---

## Countermeasure — Modbus Firewall Proxy

The firewall sits in front of a PLC and enforces what Modbus cannot. Key insight
for this testbed: **no legitimate client ever writes a PLC over Modbus** — the
control logic writes the shared state DB directly, and the HMI only polls. So
every `FC06`/`FC16` write is, by definition, an attack.

| Control | Stops |
| --- | --- |
| Source-IP allowlist (unknown source → connection dropped) | both attacks from `192.168.1.250` |
| Function-code allowlist (plant hosts may only read FC03/FC04) | command injection & sensor FDI, even if the attacker spoofs an HMI IP |
| Write policy (FC06/FC16 denied for everyone by default) | all register writes |
| Rate limit + connection cap (token bucket per source) | request/connection flooding (DoS) |
| Logging of every denied frame, annotated with the target tag | lightweight IDS / audit trail |

Policy: `policy.json` (allowlist of PCN readers; writes denied; attacker absent).
The firewall loads `specs/02_plc_register_map.json` to annotate each denied write,
e.g. `addr=2 [MV-101 (actuator)]` or `addr=100 [LIT-101 (sensor mirror)]`.

### Deploy (demo mode)

The overlay already starts the firewall at `192.168.1.90`, forwarding to PLC1.
Aim the attacks at the firewall from the attacker container:

```bash
python3 attack1_command_injection.py --host 192.168.1.90 --duration 30
python3 attack2_sensor_fdi.py        --host 192.168.1.90 --duration 30
```

Watch the firewall log the denials:

```bash
docker compose -f docker-compose.yml -f security-lab/docker-compose.security.yml logs -f modbus_fw
```

You will see `DENY ... fc=write_single addr=2 [MV-101 (actuator)]` and
`DENY ... fc=write_multiple addr=100 [LIT-101 (sensor mirror)]`, while reads pass.
To show that the attacker is blocked at the network layer too, temporarily add
its IP (`192.168.1.250`) under the `plant_read_only` role in `policy.json` and
re-run: reads succeed, every write is rejected with a Modbus exception.

> **Inline note:** truly protecting the real `192.168.1.10` requires placing the
> firewall as PLC1’s network front-end — a topology change that is Group 1’s
> contract, not a troubleshooting shortcut (see the Group 2 handover). The demo
> mode shows the policy end-to-end without changing the documented topology.

### Verify the mitigation locally (no Docker)

```bash
cd security-lab/mitigation
python -m pytest tests/ -v            # 15 unit tests on parser + policy
python tests/integration_check.py     # stub PLC behind the real proxy
```

---

## Expected before/after

| | Attacker → PLC directly | Attacker → firewall |
| --- | --- | --- |
| Attack 1 (command injection) | actuators forced, T-101 overflows | dropped / writes rejected; plant unaffected |
| Attack 2 (sensor FDI) | HMI shows a fake level | spoof writes rejected; HMI keeps reading real values |
| Legitimate HMI/SCADA polling (FC03/FC04) | works | still works |
