# Architecture

Read this alongside the [master context](../../specs/00_PROJECT_MASTER_CONTEXT.md),
[network topology](../../specs/01_network_topology.yaml), and
[known limitations](../known-limitations.md). The diagrams distinguish the
reference SWaT architecture from what the Docker implementation actually runs.

## ISA99 zones and deployed containers

The reference architecture places process and plant control in **Zone A**,
the DMZ in **Zone B**, and operation management in **Zone C**. Supervisory
control spans A/C. In this implementation, **zones are documented roles, not
three independently enforced Docker security zones**.

There are exactly ten container nodes below: `plc1`-`plc7`, `scada_hmi`,
`historian`, and `attacker`. Bridge, reference-alias, and external-dashboard
nodes are not extra containers. Solid lines show network membership;
the dotted line shows alias ownership, not a routed DMZ conduit.

```mermaid
flowchart TB
    subgraph zone_a["Zone A - process and plant control"]
        subgraph layer_0["Layer 0 - process network"]
            rio_net["rio_net: 192.168.0.0/24<br/>Internal Docker bridge; RIO aliases"]
        end
        subgraph layer_1["Layer 1 - plant control network"]
            pcn_net["pcn_net: 192.168.1.0/24<br/>Internal Docker bridge"]
            plc1["plc1 / PLC1<br/>P1 raw-water control"]
            plc2["plc2 / PLC2<br/>P2 chemical dosing"]
            plc3["plc3 / PLC3<br/>P3 ultrafiltration"]
            plc4["plc4 / PLC4<br/>P4 dechlorination"]
            plc5["plc5 / PLC5<br/>P5 reverse osmosis"]
            plc6["plc6 / PLC6<br/>P6 transfer and backwash"]
            plc7["plc7 / PLC7<br/>SIS placeholder; no tag map"]
        end
    end
    subgraph zone_ac["Layer 2 - supervisory control, Zone A/C"]
        scada_hmi["scada_hmi<br/>1 Hz network poller<br/>SCADA and infrastructure aliases"]
    end
    subgraph zone_b["Zone B - Layer 3.5 DMZ reference roles"]
        dmz_aliases["Firewall and DMZ AP aliases<br/>Hosted by scada_hmi; no separate gateway"]
    end
    subgraph zone_c["Zone C - Layer 3 operation management"]
        historian["historian<br/>HIL engine + Historian + API<br/>Engineering-workstation alias"]
    end
    subgraph lab["Simulation infrastructure - not a documented SWaT device"]
        attacker["attacker<br/>PCN-only lab workstation<br/>192.168.1.250"]
    end
    host_access["host_access<br/>Docker-managed API publication bridge"]
    dashboard["Group 3 dashboard<br/>External; not included"]

    pcn_net --- plc1
    pcn_net --- plc2
    pcn_net --- plc3
    pcn_net --- plc4
    pcn_net --- plc5
    pcn_net --- plc6
    pcn_net --- plc7
    rio_net --- plc1
    rio_net --- plc2
    rio_net --- plc3
    rio_net --- plc4
    rio_net --- plc5
    rio_net --- plc6
    rio_net --- plc7
    pcn_net --- scada_hmi
    pcn_net --- historian
    pcn_net --- attacker
    scada_hmi -. "hosts reference addresses" .-> dmz_aliases
    historian --- host_access
    host_access --- dashboard
```

Only the Historian joins `host_access`; only host-loopback port `8000` is
published. That bridge uses a Docker-assigned subnet/address, not an invented
SWaT endpoint, and the Historian's default outbound route is removed at startup.
The dashboard connection above is through `127.0.0.1:8000`, not direct access
to the bridge from arbitrary hosts.

### Container responsibilities and primary addresses

| Service | Role | PCN primary | RIO primary |
|---|---|---|---|
| `plc1` | P1 raw-water supply/storage | `192.168.1.10` | `192.168.0.10` |
| `plc2` | P2 chemical dosing | `192.168.1.20` | `192.168.0.20` |
| `plc3` | P3 ultrafiltration | `192.168.1.30` | `192.168.0.30` |
| `plc4` | P4 dechlorination | `192.168.1.40` | `192.168.0.40` |
| `plc5` | P5 reverse osmosis | `192.168.1.50` | `192.168.0.50` |
| `plc6` | P6 permeate transfer/backwash | `192.168.1.60` | `192.168.0.60` |
| `plc7` | P7/SIS placeholder, no published tags | `192.168.1.70` | `192.168.0.70` |
| `scada_hmi` | HMI polling and SCADA/infrastructure aliases | `192.168.1.100` | None |
| `historian` | HIL, storage, CSV writer, API, workstation alias | `192.168.1.200` | None |
| `attacker` | Simulation-only lab workstation, no state-volume access | `192.168.1.250` | None |

[Interface assignment](../../network/interface_plan.py) derives all addresses
from the topology specification. The 65 documented addresses are **primary
addresses and aliases on ten containers, not 65 independent devices**.
The attacker address is separate from those 65. Docker bridge infrastructure
and host-access addresses must not be counted as documented endpoints.

`pcn_net` and `rio_net` are **internal** bridges. The PLCs are dual-homed, but
the PCN-only attacker has no RIO route; internal-network filtering prevents
cross-bridge routing. The 65-address reachability test therefore runs from
dual-homed PLC1, not the attacker. IP forwarding and lab capabilities do not
turn the bridges into a physical ring or implement individual ISA99 firewalls.

## End-to-end data flow

This diagram shows functions and state stores, not additional containers.
The HIL engine, Historian, and API run together in the `historian` container.
Physics and CSV replay are **alternative** producers, never two simultaneous
plant engines.

```mermaid
flowchart LR
    physics["HIL physics engine<br/>1.0 second tank/flow updates"]
    replay["CSV replay<br/>Alternative plant input, 1 Hz"]
    physical[("SQLite physical state<br/>Tags, volumes, operator metadata")]
    plcs["PLC1-PLC7<br/>Registers and control interlocks"]
    hmi["HMI poller<br/>PLC1-PLC6 at 1 Hz"]
    observations[("SQLite network observations<br/>Value, source, quality, observation time")]
    historian["Historian<br/>Observed state and alarms"]
    csv["logs/swat_live_dataset.csv<br/>1 Hz observations and quality"]
    api["Dashboard API :8000<br/>REST state/control + WebSocket"]
    dashboard["Group 3 operator dashboard<br/>External implementation"]

    physical -- "actuator states" --> physics
    physics -- "new physical readings" --> physical
    replay -- "mapped CSV values and labels" --> physical
    physical <-->|"shared simulation state"| plcs
    plcs <-->|"PCN: Modbus 502; limited CIP 44818"| hmi
    hmi -- "publish network readings" --> observations
    observations --> historian
    historian --> csv
    historian --> api
    api -- "GET /api/state; WS /ws/live" --> dashboard
    dashboard -- "POST /api/control" --> api
    api -- "actuator commands via Modbus" --> plcs
    api -- "mode and running flags" --> physical
```

The shared SQLite volume is simulation plumbing, **not a claim of Level 0
fieldbus traffic**. RIO IPs exist, but HIL-to-PLC synchronization uses the
database, not packets on `rio_net`. Cross-PLC interlocks and HMI reads do use
real TCP traffic on `pcn_net`. The poller publishes observations through the
shared database; it does not send them to a separate network-ingest API.

The HMI reads the 68 mapped tags across PLC1-PLC6. It attempts CIP reads on
those six PLCs; PLC1 supplies its documented fields, and PLC2-PLC6 explicitly
reject the unsupported service while their values remain available by Modbus.
PLC7 exposes protocol listeners but has no published process tags and is not
part of the regular HMI tag poll.

Physical values and network observations stay separate: a changed
network-visible reading can affect the dashboard without silently rewriting
the physical tank. The Historian/API exposes source and quality instead of
substituting physical values for failed polls.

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
