# IoT-SimLab handover

## Current protocol support

- PLC1–PLC7 serve Modbus-TCP on port `502`, unit ID `1`. The specified holding
  registers support functions `0x03`, `0x06`, and `0x10`; continuous sensors
  support input-register reads with `0x04` and holding-register mirrors for
  fault injection. PLC7 has no tags in the supplied register map and returns
  an illegal-address exception for undefined registers.
- Each PLC serves EtherNet/IP CIP on port `44818`. Only PLC1 implements the
  documented `Read_Tag_Service` for class `0xb2`, instance `0x22`, with
  `LIT-101` at TCP-payload offset `0x38`. PLC2–PLC7 return CIP **Service not
  supported** (general status `0x08`), as do unsupported PLC1 CIP services.
  Full CIP tag addressing for PLC2–PLC7 and a CIP write contract are not
  published in the supplied SWaT technical documentation and were not
  fabricated. Use Modbus for complete access to the specified registers.
- The reference request and response are 54 and 125 bytes respectively, as
  specified by the checked-in hex dumps and ENIP length fields.

Protocol details and the authoritative register mapping are in
[the protocol contract](specs/04_protocol_contract.md) and
[the register map](specs/02_plc_register_map.json).

## Plant and replay limitations

The physics model implements the supplied tank mass balance, equipment rates,
and valve routes. Chemistry and pressure readings remain at their current
values because the supplied process graph does not define their dynamics.
The bundled CSV is synthetic. June 2020 spreadsheet exports can contain fewer
than 68 directly mapped tags; replay reports every missing tag and preserves
its current value.

## Dashboard and historian

The HMI polls every specified PLC over Modbus and attempts CIP at 1 Hz. PLC1
uses the CIP response for its published fields, while PLC2–PLC6 use Modbus.
The historian stores these **network observations separately from physical
state**, so a spoofed PLC1 CIP value is visible in the dashboard without
changing the physical tank. Before polling or after failures, per-tag `quality`
reports `Uninitialized`, `Unavailable`, `Degraded`, or `Stale`; top-level
`quality` reports overall health.

The API is `GET /api/state`, `POST /api/control`, and `WS /ws/live` on port
`8000`. Control commands are `Start`, `Stop`, `Auto`, `Manual`, `Reset`, and
`SetActuator`; the latter requires Manual mode and uses Modbus. Stop/Reset
report a failure if any actuator command cannot reach its PLC. Reset clears
the IDS flag and documented initial `FIT-502` HH latch without teleporting
water or resetting tank volumes. A shared SQLite file backs the plant,
controllers, poller, and historian; the historian writes one CSV row per
second, including a quality column.

## PCAP workflows

`src.tools.pcap_replayer` can emit a synthetic PLC1 request/response capture
from a CSV or transmit an existing PCAP on a specified interface using Scapy.
Only the documented PLC1 CIP layout is synthesized. Raw PCAP transmission
replays Ethernet frames; it does not recreate an already-established TCP
session with a remote endpoint. Live transmission requires a suitable
interface and `NET_RAW` permissions (or Npcap on Windows).

## Container deployment and isolation

From the repository root, build and run the ten Linux containers:

```powershell
docker compose -f network\docker-compose.yml build plc1
docker compose -f network\docker-compose.yml up -d --no-build
docker compose -f network\docker-compose.yml ps
python -m pytest tests\test_phase5_network.py
```

The 65 documented SWaT endpoints are assigned on the internal `pcn_net` and
`rio_net` Docker bridges. PLC1–PLC7 are dual-homed. Other documented addresses
are aliases on those containers or on the HMI/historian, not independent
device processes. The bridges do not emulate the physical RIO ring, wireless
links, or individual ISA99 firewalls.

The additional attacker at `192.168.1.250` is simulation infrastructure, not
a documented SWaT device. It is connected only to the PCN and has no access to
the shared SQLite volume. Docker's internal-network filtering prevents PCN-to-
RIO routing; ping the 65 documented addresses from PLC1, which has interfaces
on both networks. The Phase 5 test checks that endpoint list explicitly and
does not count Docker's automatically assigned infrastructure addresses.

Only the historian joins a separate non-internal Docker-managed network, used
to publish port 8000 to host loopback. Its default outbound route is removed;
the management address is not a SWaT endpoint. Inside the PCN use
`http://192.168.1.200:8000`; on the Docker host use
`http://127.0.0.1:8000` and `ws://127.0.0.1:8000/ws/live`. These APIs are
unauthenticated: do not expose them to untrusted networks. `NET_ADMIN` and
`NET_RAW` are enabled for the requested experiments, so this is not a
production security boundary.

The HIL runs in the historian container in physics mode by default. Set
`SWAT_PLANT_MODE=csv-replay` and `SWAT_CSV_FILE` to a file under
`/app/datasets`, then recreate the historian, to replay at 1 Hz in a loop.
Host `datasets` is mounted read-only; `logs` stores the historian CSV, and
`verification` is mounted in the attacker for captures. For capture/replay,
enter the attacker with
`docker compose -f network\docker-compose.yml exec attacker bash` and follow
the PCAP commands in the protocol contract.

Stop with `docker compose -f network\docker-compose.yml down`; the named state
volume is retained. The optional Mininet wrapper requires Linux, root, and
Mininet and was not live-tested in this Windows/Docker environment.
