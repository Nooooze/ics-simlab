# Architecture

Read this alongside the [master context](../../specs/00_PROJECT_MASTER_CONTEXT.md),
[network topology](../../specs/01_network_topology.yaml), and
[known limitations](../known-limitations.md). New to the project? The
[Networking team presentation](../presentation/networking-team.html) introduces
the same architecture step by step, from the plant itself to the network
evidence; open it in any browser (no internet needed).

This page answers four separate questions, each with its own diagram:

1. [Which containers sit on which network?](#1-network-membership)
2. [Which reference ISA99 role does each container play?](#2-isa99-reference-roles)
3. [How does a plant reading reach the dashboard?](#3-read-path-from-physics-to-dashboard)
4. [How does an operator command reach the plant?](#4-command-path-from-dashboard-to-plant)

Every diagram uses the same visual language:

| Visual | Meaning |
|---|---|
| Rectangle (section 1) | One Docker container (exactly ten exist) |
| Rectangle (sections 3-4) | A function inside a container, not an extra container |
| Stadium (pill) | A Docker bridge network, not a device |
| Cylinder | A shared SQLite state store, not a network |
| Thick arrow `==>` | Real network packets |
| Dotted arrow `-.->` | Shared-SQLite synchronization, **no network traffic** |
| Plain arrow `-->` | In-process call or file write inside one container |
| Dashed outline | External or reference-only element, not a running container |

## 1. Network membership

**Purpose:** show which of the ten containers attaches to which Docker bridge.
Addresses are deliberately left out of the diagram; they are in the tables below.

```mermaid
flowchart LR
    pcn_net(["pcn_net<br/>192.168.1.0/24"])
    rio_net(["rio_net<br/>192.168.0.0/24"])
    host_access(["host_access<br/>API publication"])
    dashboard["Group 3 dashboard<br/>external"]

    subgraph containers["Ten containers"]
        direction TB
        plc1["plc1"]
        plc2["plc2"]
        plc3["plc3"]
        plc4["plc4"]
        plc5["plc5"]
        plc6["plc6"]
        plc7["plc7"]
        scada_hmi["scada_hmi"]
        historian["historian"]
        attacker["attacker"]
    end

    pcn_net --- plc1
    pcn_net --- plc2
    pcn_net --- plc3
    pcn_net --- plc4
    pcn_net --- plc5
    pcn_net --- plc6
    pcn_net --- plc7
    pcn_net --- scada_hmi
    pcn_net --- historian
    pcn_net --- attacker
    plc1 --- rio_net
    plc2 --- rio_net
    plc3 --- rio_net
    plc4 --- rio_net
    plc5 --- rio_net
    plc6 --- rio_net
    plc7 --- rio_net
    historian --- host_access
    host_access -. "127.0.0.1:8000" .- dashboard

    classDef bridge fill:#eef6ff,stroke:#2f6fb3,color:#123;
    classDef plc fill:#fff,stroke:#333;
    classDef service fill:#f4f9f1,stroke:#4a8a3a;
    classDef lab fill:#fff4f0,stroke:#c0502a;
    classDef external fill:#fafafa,stroke:#999,stroke-dasharray:5 4,color:#555;
    class pcn_net,rio_net,host_access bridge;
    class plc1,plc2,plc3,plc4,plc5,plc6,plc7 plc;
    class scada_hmi,historian service;
    class attacker lab;
    class dashboard external;
```

**In short:**

- All ten containers join `pcn_net`, the Plant Control Network.
- Only the seven PLCs also join `rio_net`, the Remote I/O network. They are
  *dual-homed*.
- The attacker is **PCN-only at `192.168.1.250`**. It has no RIO route.
- Only the Historian joins `host_access`. Of all the containers, only it
  publishes a port, and only on host loopback.

### Containers and primary addresses

| Service | Role | PCN primary | RIO primary |
|---|---|---|---|
| `plc1` | P1 raw-water supply/storage | `192.168.1.10` | `192.168.0.10` |
| `plc2` | P2 chemical dosing | `192.168.1.20` | `192.168.0.20` |
| `plc3` | P3 ultrafiltration | `192.168.1.30` | `192.168.0.30` |
| `plc4` | P4 dechlorination | `192.168.1.40` | `192.168.0.40` |
| `plc5` | P5 reverse osmosis | `192.168.1.50` | `192.168.0.50` |
| `plc6` | P6 permeate transfer/backwash | `192.168.1.60` | `192.168.0.60` |
| `plc7` | P7/SIS placeholder, no published tags | `192.168.1.70` | `192.168.0.70` |
| `scada_hmi` | 1 Hz HMI polling; hosts SCADA and infrastructure aliases | `192.168.1.100` | None |
| `historian` | HIL engine, storage, CSV writer, API, workstation alias | `192.168.1.200` | None |
| `attacker` | Simulation-only lab workstation, no state-volume access | `192.168.1.250` | None |

### Where the 65 documented addresses live

The 65 documented addresses are **primary addresses and aliases on ten
containers, not 65 independent devices**.
[Interface assignment](../../network/interface_plan.py) derives all of them
from the topology specification.

| Container | PCN | RIO | Total | Includes |
|---|---:|---:|---:|---|
| `plc1`-`plc4`, `plc6` (each) | 3 | 5 | 8 | PCN primary/secondary, wireless client; RIO primary/secondary, adaptor, AP, wireless adaptor |
| `plc5` | 3 | 9 | 12 | As above, plus two ETAP and two VSD aliases |
| `plc7` | 2 | 4 | 6 | No PCN or RIO secondary address |
| `scada_hmi` | 5 | 0 | 5 | SCADA primary, SCADA wireless client `.101`, firewall, PCN AP, DMZ AP |
| `historian` | 2 | 0 | 2 | Historian primary and engineering-workstation alias |
| **Documented total** | | | **65** | 5 × 8 + 12 + 6 + 5 + 2 |

The attacker address is separate from those 65. `192.168.1.101` is the SCADA
wireless-client alias, **not** the attacker. Docker bridge infrastructure and
host-access addresses must not be counted as documented endpoints.

### Isolation details

- `pcn_net` and `rio_net` are **internal** bridges. Internal-network filtering
  prevents cross-bridge routing. The PLCs are dual-homed, but that does not
  give the PCN-only attacker a route to RIO.
- The 65-address reachability test therefore runs from dual-homed PLC1, not the
  attacker.
- `host_access` uses a Docker-assigned subnet and address, not an invented SWaT
  endpoint. Only host-loopback port `8000` is published.
- The Historian's default outbound route is removed at startup.
- The dashboard connects through `127.0.0.1:8000`. Arbitrary hosts cannot
  reach the bridge directly.
- IP forwarding and lab capabilities do not turn the bridges into a physical
  ring, and they do not implement individual ISA99 firewalls.

## 2. ISA99 reference roles

**Purpose:** show where the reference SWaT architecture places each role. This
diagram describes **documented roles, not enforced boundaries**. Section 1
shows what Docker actually enforces.

ISA99 (IEC 62443) groups industrial systems into numbered *layers*, from the
physical process upward. It also groups them into *zones*, which are areas that
should be protected as a unit.

```mermaid
flowchart TB
    subgraph zone_c["Zone C - operation management"]
        l3["Layer 3<br/>Historian, engineering workstation"]
    end
    subgraph zone_b["Zone B - DMZ"]
        l35["Layer 3.5<br/>Firewall, DMZ AP"]
    end
    subgraph zone_ac["Zone A/C - supervisory"]
        l2["Layer 2<br/>SCADA / HMI"]
    end
    subgraph zone_a["Zone A - process and plant control"]
        direction TB
        l1["Layer 1 - plant control network<br/>PLC1-PLC7, PCN AP"]
        l0["Layer 0 - process network<br/>Remote I/O addresses"]
    end

    zone_c -.- zone_b -.- zone_ac -.- zone_a
    l1 ~~~ l0

    classDef ref fill:#fafafa,stroke:#777,stroke-dasharray:5 4,color:#222;
    class l3,l35,l2,l1,l0 ref;
```

Dotted links show the **reference** hierarchy only. In this implementation,
zones are documented roles, not three independently enforced Docker security
zones. The firewall and DMZ AP are addresses that `scada_hmi` hosts. There is
no separate gateway container and no routed DMZ conduit.

| Layer | Zone | Reference role | Hosted by | Network | Enforced in Docker? |
|---|---|---|---|---|---|
| 3 | C | Historian, engineering workstation | `historian` | `pcn_net` | No zone boundary; same PCN |
| 3.5 | B | Firewall, DMZ AP | `scada_hmi` (aliases) | `pcn_net` | No; no gateway or firewall runs |
| 2 | A/C | SCADA / HMI, SCADA wireless client | `scada_hmi` | `pcn_net` | No zone boundary; same PCN |
| 1 | A | PLC1-PLC7 PCN addresses, PCN AP | `plc1`-`plc7`, `scada_hmi` | `pcn_net` | Yes, as membership of the internal PCN bridge |
| 0 | A | Remote I/O addresses | `plc1`-`plc7` | `rio_net` | Yes, as a separate internal bridge that only the PLCs join |
| None | None | Lab attacker; not a documented SWaT device | `attacker` | `pcn_net` only | Yes; no RIO interface |

The only boundaries Docker enforces are **bridge membership** (PCN versus RIO)
and the **loopback-only API publication**. Implementing and live-validating
zone-level countermeasures remains Group 2's deliverable; see the
[Cybersecurity handover](../handovers/group-2-cybersecurity.md).

## 3. Read path: from physics to dashboard

**Purpose:** follow one plant reading from the simulated tank to the operator's
screen. The diagram shows functions and state stores, not additional
containers. The HIL engine, Historian, and API all run inside the `historian`
container.

```mermaid
flowchart LR
    physics["HIL physics<br/>1.0 s updates"]
    replay["CSV replay<br/>alternative input"]
    physical[("Physical state<br/>SQLite")]
    plcs["PLC1-PLC7"]
    hmi["HMI poller<br/>1 Hz"]
    observations[("Observations<br/>SQLite")]
    historian["Historian<br/>alarms"]
    csv["Dataset CSV"]
    api["API :8000"]
    dashboard["Group 3<br/>dashboard"]

    physics <-.-> physical
    replay -.-> physical
    physical <-.-> plcs
    plcs <==>|"PCN: Modbus / CIP"| hmi
    hmi -.-> observations
    observations -.-> historian
    historian --> csv
    historian --> api
    api ==>|"REST + WebSocket"| dashboard

    classDef store fill:#fff8e6,stroke:#b38600;
    classDef external fill:#fafafa,stroke:#999,stroke-dasharray:5 4,color:#555;
    class physical,observations store;
    class dashboard external;
```

Only **two** hops are network traffic: the HMI-to-PLC poll on `pcn_net`, and
the API-to-dashboard connection on host loopback. Every dotted hop goes through
the shared SQLite volume.

| Step | Mechanism | Detail |
|---|---|---|
| Physics ⇄ physical state | Shared SQLite | Physics reads actuator states and writes new tank and flow readings every 1.0 s. |
| CSV replay → physical state | Shared SQLite | Writes mapped CSV values and labels at 1 Hz. Physics and replay are **alternative** producers, never two simultaneous plant engines. |
| Physical state ⇄ PLCs | Shared SQLite | Simulation plumbing, **not Level 0 fieldbus traffic**. RIO IPs exist, but no packets cross `rio_net` for this. |
| PLCs ⇄ HMI poller | **Network**, `pcn_net` | Modbus TCP 502 for all 68 mapped tags on PLC1-PLC6 at about 1 Hz, plus limited CIP on 44818. |
| HMI poller → observations | Shared SQLite | The poller publishes value, source, quality, and observation time. It does not call a separate network-ingest API. |
| Observations → Historian | In-container read | The Historian derives observed state and alarms. |
| Historian → CSV | File write | `logs/swat_live_dataset.csv`: 1 Hz observations with quality. |
| Historian → API | In-process | Serves `GET /api/state` and `WS /ws/live`. |
| API → dashboard | **Network**, host loopback | `127.0.0.1:8000`. The Group 3 dashboard is external and not implemented here. |

**More detail:**

- Cross-PLC interlock reads also use real TCP traffic on `pcn_net`. They are
  not drawn above, to keep one reading's path clear.
- The HMI attempts CIP reads on PLC1-PLC6. PLC1 supplies its documented fields.
  PLC2-PLC6 explicitly reject the unsupported service, and their values remain
  available through Modbus.
- PLC7 exposes protocol listeners but has no published process tags. It is not
  part of the regular HMI tag poll.
- Physical values and network observations stay separate. A changed
  network-visible reading can affect the dashboard without silently rewriting
  the physical tank.
- The Historian/API exposes source and quality. It does not substitute physical
  values for failed polls.

## 4. Command path: from dashboard to plant

**Purpose:** show the opposite direction, which is how an operator command
changes the plant.

```mermaid
flowchart LR
    dashboard["Group 3<br/>dashboard"]
    api["API :8000"]
    plcs["PLC1-PLC7"]
    physical[("Physical state<br/>SQLite")]
    physics["HIL physics"]

    dashboard ==>|"POST /api/control"| api
    api ==>|"SetActuator: Modbus write"| plcs
    api -.->|"Start / Stop / mode"| physical
    plcs -.->|"actuator states"| physical
    physical -.-> physics

    classDef store fill:#fff8e6,stroke:#b38600;
    classDef external fill:#fafafa,stroke:#999,stroke-dasharray:5 4,color:#555;
    class physical store;
    class dashboard external;
```

| Command | Path | Detail |
|---|---|---|
| `SetActuator` | **Network**, `pcn_net` | Allowed only in Manual mode. The API writes one Modbus holding register on the owning PLC. |
| `Start`, `Stop`, mode changes | Shared SQLite | The API records running and plant-mode flags in the shared physical state. |

The PLC logic and the shared state then decide what the physics engine does
next.
**No CIP write format exists in the supplied specifications**, so commands
never use CIP.

## Protocol and fidelity boundaries

- The reference CIP request is **54 bytes**, and PLC1's reference response is
  **125 bytes** of TCP payload. Only PLC1 has a documented CIP tag layout.
- **No CIP write format exists in the supplied specifications**. Unsupported
  services, including CIP writes, receive service-not-supported responses.
- The attacker is **PCN-only**, and the 65 documented addresses are aliases
  on **10 containers**, not separately simulated hardware.
- The bundled dataset is **synthetic**. It is not evidence of fidelity to an
  original iTrust recording.
- The optional [Mininet wrapper](../../network/mininet_topology.py) is
  **untested in live Mininet**; do not infer Docker's isolation guarantees for it.

Continue with the [process model](process-model.md),
[protocol reference](../protocols/README.md), and
[operations runbook](../operations/running.md).
