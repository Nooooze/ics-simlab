# Authoritative project specifications

These five documents are the sole source of truth for the IoT-SimLab SWaT
implementation. Keep their stable paths: runtime loaders, tests, and handovers
refer to them directly.

| Specification | Purpose |
|---|---|
| [00_PROJECT_MASTER_CONTEXT.md](00_PROJECT_MASTER_CONTEXT.md) | Locked project facts, process description, addresses, tags, thresholds, and supplemental contracts |
| [01_network_topology.yaml](01_network_topology.yaml) | All 65 documented addresses, ISA99 roles, container primaries, and the additional simulation-only attacker address |
| [02_plc_register_map.json](02_plc_register_map.json) | All 68 tags, initial values, per-PLC Modbus addresses, and documented PLC1 CIP fields |
| [03_physical_process_graph.yaml](03_physical_process_graph.yaml) | Tanks, equipment rates, routes, mass balance, alarm thresholds, and interlocks |
| [04_protocol_contract.md](04_protocol_contract.md) | Reference packets, register encoding, API schema, and CLI contract |

Contributor-facing explanations live in the
[architecture](../docs/architecture/overview.md),
[protocol reference](../docs/protocols/README.md), and
[known limitations](../docs/known-limitations.md).
Do not treat working notes, raw source PDFs, or unverified packet-layout
guesses as specifications.

The CIP reference is a **54-byte request and a 125-byte response**. Only PLC1
has a published CIP tag layout; no CIP write format is supplied. Missing
contracts must not be invented to make a demonstration appear complete.
