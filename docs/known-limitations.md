# Known limitations and non-goals

These are intentional boundaries of the current implementation, not features
that should be inferred from the project's name. The
[master context](../specs/00_PROJECT_MASTER_CONTEXT.md) and
[specifications 01-04](../specs/README.md) remain ground truth.

## Protocol coverage

- The reference EtherNet/IP CIP **request is 54 bytes** and the PLC1
  **response is 125 bytes**, measured from the start of the TCP payload.
  Ethernet/IP/TCP headers are not included in those sizes.
- **Only PLC1 has a documented CIP tag layout.** PLC2-PLC7 return CIP
  service-not-supported (`0x08`), not invented tag layouts.
- **No CIP write format exists anywhere in the supplied specifications.**
  CIP writes are unsupported. The documented Modbus mappings provide access
  to the specified registers; this is not a general vendor CIP stack.
- PLC7 has no published process tags or SIS implementation. Undefined Modbus
  registers return illegal-address errors.

See the [protocol support matrix](protocols/README.md).

## Network representation

- The **65 documented IP addresses are primary addresses and aliases on
  10 containers, not 65 independent devices**. They do not model independent
  failures, firmware, or equipment timing. The additional attacker IP and
  Docker infrastructure addresses are not part of the 65.
- The `attacker` container at `192.168.1.250` is **PCN-only**. It has no RIO
  interface, no RIO route in the Compose deployment, and no shared-state mount.
- `pcn_net` and `rio_net` are isolated internal bridges. They do not reproduce
  a physical RIO ring, wireless links, redundancy protocols, individual
  firewalls, or separately enforced ISA99 zones. DMZ and workstation roles
  include aliases, not separate service implementations.
- HIL/PLC synchronization and HMI/Historian observation exchange use a shared
  SQLite volume. They do not generate corresponding Level 0 fieldbus or
  HMI-to-Historian ingestion traffic. HMI/PLC and cross-PLC reads do generate
  network traffic.
- Only the Historian joins a Docker-managed host-access bridge. The API is
  published on `127.0.0.1:8000`; its management address is not a SWaT endpoint.
  Its default outbound route is removed.
- The **Mininet wrapper is untested in a live Mininet environment**. It needs
  Linux, Mininet, and root; its two bridges are not a physical RIO ring.
  Docker's filtering behavior is not a verified property of the Mininet path.

See the [zone/container diagram](architecture/overview.md).

## Process and dataset fidelity

- Tank mass balance, rates, routes, and RO splits are simplified according to
  the supplied graph. There is no calibrated chemistry or pressure model;
  those sensor values retain their current values in physics mode.
- Initial chemical and switch-only tank volumes are documented simulation
  assumptions. Automatic control covers only the supplied interlocks.
  UF backwash has no specified completion sequence.
- `Reset` is an operator reset, not a rewind of physical volumes or a deletion
  of persistent state.
- The bundled 300-row dataset is **synthetic**, not a real iTrust capture and
  not an exact header export of the June 2020 workbooks. Its labels are
  demonstration inputs, not evidence that an IDS detected anything.
- CSV replay of partial exports reports missing tags and preserves their
  current values; it does not manufacture missing measurements. The reader
  accepts CSV, not raw Excel workbooks.
- Synthetic captures cover only the documented PLC1 CIP layout. Raw frame
  replay does not recreate a live, established TCP session or a whole plant.

See the [process assumptions](architecture/process-model.md) and
[dataset/capture guide](operations/datasets-and-captures.md).

## Integration and safety

- There is no dashboard UI in this repository. Group 3 builds it against the
  [Historian API](protocols/historian-api.md).
- There is no implemented IDS/countermeasure pipeline or completed Group 2
  live experiment suite. The `ids_alert` field is state, not a detector.
  [Phase 6](operations/handover-validation.md) supplies passive evidence and
  isolated, non-transmitting value/write/policy fixtures, not live interception
  or blocking. No `--enable-ids-guard` runtime flag exists. Implementing and
  live-validating the countermeasure belongs to Group 2, not a failed Group 1
  handover requirement. Fixture `Attack` rows use a separate CSV; the live
  Historian CSV is not relabelled.
- The API has no authentication, TLS, or configured browser CORS policy.
  Use a same-origin development proxy for a separate dashboard; do not make
  the backend publicly reachable to bypass browser restrictions.
- `NET_ADMIN` and `NET_RAW` are enabled for a controlled lab. This deployment
  is **not a production security boundary** and must not be attached to a
  real industrial network.
- A failed multi-PLC Stop/Reset can have partial effects: reachable equipment
  is stopped, unreachable equipment is reported with HTTP 503. Polling quality
  can be `Uninitialized`, `Unavailable`, `Degraded`, or `Stale`; retained
  numbers must not be displayed as healthy live measurements.
