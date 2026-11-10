# Group 2 handover: cybersecurity integration

## What Group 1 delivers

A runnable SWaT simulation backend with real PCN polling traffic, documented
protocol mappings, a distinct lab workstation, a synthetic sample, and
observable state/quality. Group 2 owns its approved experiment plans,
countermeasures, and evaluation; those completed scenarios and an IDS are
**not** included here.

Start with the [main README](../../README.md),
[architecture diagrams](../architecture/overview.md),
[protocol support matrix](../protocols/README.md), and
[master context](../../specs/00_PROJECT_MASTER_CONTEXT.md).

## Bring-up and acceptance

From the repository root:

```powershell
docker compose up --build -d
docker compose ps
```

With [development dependencies](../../requirements-dev.txt) installed:

```powershell
python -m pytest tests\integration
```

The acceptance checks verify ten running containers, all 65 documented
addresses from **dual-homed PLC1**, PLC protocol listeners, PCN-only attacker
isolation, and host HTTP/WebSocket observations. Use the
[runbook](../operations/running.md) for mode selection, logs, and persistence.

## Network and measurement surfaces

- The workstation is `attacker`, at the separately specified simulation IP
  `192.168.1.250`. It is **PCN-only**, has no RIO interface/route in Compose,
  and does not mount the shared SQLite state volume.
- The dedicated IP avoids pretending that an experiment workstation is a
  documented PLC, HMI, or infrastructure device. It is not included in the
  65-address SWaT endpoint inventory.
- PLC1-PLC7 expose TCP `502` and `44818`; only published mappings are supported.
  The normal HMI at `192.168.1.100` polls PLC1-PLC6 at 1 Hz.
- The Historian is available inside the PCN at `192.168.1.200:8000`, and on
  the Docker host at `127.0.0.1:8000`. Its API displays network observations
  separately from physical state, including source, quality, and observation
  time. A changed observed value alone does not prove changed physical volume.
- Capture output uses the ignored host `verification/` directory, mounted as
  `/app/verification` in the attacker. Dataset inputs are read-only.
  See [offline fixture generation](../operations/datasets-and-captures.md).

The PCN/RIO bridges are deliberately internal. Do not add a RIO interface,
default route, state-volume mount, or external-network attachment to the
attacker merely to make an experiment appear to work. A topology change is
an explicit project-contract change, not a troubleshooting shortcut.
Promiscuous mode does not imply visibility of every switched unicast flow.

## Non-negotiable scope limits

| Topic | What to assume |
|---|---|
| CIP length | **54-byte request, 125-byte PLC1 response**, as TCP payloads, not frame sizes |
| CIP mapping/writes | **Only PLC1** has a documented layout; **no CIP write format exists** in the supplied specs. Unsupported services return `0x08`. |
| Attacker reach | **PCN-only**, no RIO access or physical-state mount |
| Device model | **65 documented addresses are aliases on 10 containers**, not 65 independent devices; ISA99/firewall roles are not independently enforced gateways |
| Data provenance | The bundled dataset and generated capture fixtures are **synthetic**, not iTrust recordings |
| Mininet | The wrapper is **untested in live Mininet**; Compose isolation must not be assumed for it |

Modbus supports the specified registers; PLC7 has no process-tag map.
Raw frame replay is not a recreated live TCP session. These distinctions
matter when assessing repeatability and countermeasure results.

`status` labels and `ids_alert` are not an implemented detector. Integrations
must preserve failed/stale-poll quality instead of turning retained values
into apparent successful readings. Record which producer (physics or replay),
mode, dataset provenance, and observation quality were used for each baseline.

Keep all work inside an authorized isolated lab. The API is unauthenticated,
and container lab capabilities are not a production security boundary.
See [known limitations](../known-limitations.md) for process-model omissions
and partial-control-failure semantics.
