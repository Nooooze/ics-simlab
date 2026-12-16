# Running and operating the lab

All commands below start in the repository root. PowerShell examples target
Windows Docker Desktop using Linux containers; Docker Engine on Linux uses
the same Compose file.

## Prerequisites and startup

- Docker with Compose v2 or newer and a running Linux-container engine.
- Port `8000` available on host loopback.
- No host, VPN, or Docker subnet overlap with `192.168.1.0/24` (PCN) or
  `192.168.0.0/24` (RIO).
- An isolated coursework environment, never a connection to a real plant.

Build the shared image and start all ten services:

```powershell
docker compose up --build -d
```

The root [Compose file](../../docker-compose.yml) uses
[network/Dockerfile](../../network/Dockerfile) with the repository as build
context. No local Python environment, private notes, original PDFs, or private
dataset is needed to start it. The tracked synthetic sample is sufficient.

The ten services are `plc1`-`plc7`, `scada_hmi`, `historian`, and `attacker`.
HIL physics runs **inside the Historian container**, not an eleventh service.

## Verify readiness

```powershell
docker compose ps
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/state
docker compose logs --tail 100 historian scada_hmi
```

Expect ten running containers and, after polling settles, 68 tags with
top-level `quality` equal to `Good`. A container being Running alone is not
proof that all PLC observations are healthy. Initial `Uninitialized` values
must not be treated as fresh measurements.

The host API is `http://127.0.0.1:8000`, with interactive API documentation at
`/docs` and a live stream at `ws://127.0.0.1:8000/ws/live`.
PCN containers use `http://192.168.1.200:8000`.
There is **no dashboard page** at `/`.

With [development dependencies](../../requirements-dev.txt) installed, check
the live deployment:

```powershell
python -m pytest tests\integration
```

These tests verify ten services, all 65 documented addresses from dual-homed
PLC1, the PCN-only attacker's lack of a RIO route, protocol listeners,
loopback HTTP/WebSocket access, and observation quality. They do not execute
Group 2 attack scenarios.

For the complete Phases 1-6 handover report, passive ten-second capture, and
isolated attack-surface fixtures, use the
[handover proof workflow](handover-validation.md). Live interception and
countermeasure implementation remain Group 2's work.

## Start automatic control

A fresh state is in Auto mode with automatic control stopped. Enable it via:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/control -Method Post -ContentType 'application/json' -Body '{"command":"Start","plant_mode":"Auto"}'
```

Stop equipment without destroying data:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/control -Method Post -ContentType 'application/json' -Body '{"command":"Stop"}'
```

Use the [API reference](../protocols/historian-api.md) for Manual mode,
actuator commands, Reset, and partial-failure semantics. In Auto mode, `PLC4`
(`P-401`/`UV-401`) and `PLC5` (`P-501`, `MV-501`, `MV-502`) cascade-start from
`LIT-401 >= 800.0 mm`, allowing `T-401` and `T-301` to drain and engage the
`PLC1`-`PLC3` interlocks automatically.

## Choose physics or CSV replay

Physics is the default, with a `1.0` second step. To use the bundled
**synthetic** sample, set these variables in the same PowerShell session and
recreate only the Historian:

```powershell
$env:SWAT_PLANT_MODE = "csv-replay"
$env:SWAT_CSV_FILE = "/app/datasets/swat_sample_normal_and_attack.csv"
docker compose up -d --no-build --force-recreate historian
```

The CSV path is a **Linux-container path**, not a host Windows path.
The [datasets directory](../../datasets) is mounted read-only at `/app/datasets`;
replay loops at 1 Hz. Physics and CSV replay are mutually exclusive.
To use an authorized private CSV, place it in the gitignored `datasets/local/`
directory and set `SWAT_CSV_FILE` to `/app/datasets/local/<your-file>.csv`.
Raw Excel files must first be exported to CSV; no private data is distributed.

Return to physics:

```powershell
Remove-Item Env:SWAT_PLANT_MODE, Env:SWAT_CSV_FILE -ErrorAction SilentlyContinue
docker compose up -d --no-build --force-recreate historian
```

This changes the producer but **does not reset** persistent plant state.
See [dataset handling](datasets-and-captures.md) for accepted headers and
partial-file behavior.

## State and output

| Data | Location and persistence |
|---|---|
| Physical state and network observations | Named `swat_state` volume, `/app/data/swat_state.sqlite3` |
| Historian CSV | Host `logs/swat_live_dataset.csv`, written at 1 Hz with a quality column |
| Dataset inputs | Host dataset mount, read-only inside the Historian and attacker |
| Capture output | Host `verification/`, mounted at `/app/verification` only in the attacker |

The state volume is shared by the PLCs, HMI, and Historian. The attacker has
**no state-volume mount**. Observations and physical values are separate
tables, despite sharing the same file.

`docker compose down` stops and removes the containers while retaining the
state volume and host outputs. Do not use volume-deletion flags as routine
shutdown. A clean physical-state rewind requires an explicit, backed-up
decision to remove the lab's state volume; the API's Reset is not a rewind.
Do not delete another project's networks or volumes to make this lab start.

## Isolation and troubleshooting

- `pcn_net` and `rio_net` are internal bridges with the specified subnets.
  Their isolation is intentional, including the PCN-only attacker's lack of
  RIO access. Do not add a default route as a workaround for expected isolation.
- Only the Historian joins `host_access` to publish `127.0.0.1:8000`.
  Its default outbound route is removed; the extra Docker address is not a
  documented SWaT endpoint.
- If an address pool conflicts, inspect `docker network ls` and the relevant
  `docker network inspect` output, then resolve the conflict deliberately.
  Do not silently change the specified IPs or delete unrelated networks.
- If HTTP fails, check the engine, container logs, port availability, and the
  loopback URL. A Windows host should not assume direct access to Docker's
  `192.168.1.200` address.
- If data quality is not Good, inspect `scada_hmi`/PLC logs and per-tag quality.
  CIP service-not-supported for PLC2-PLC6 is expected; unavailable Modbus
  readings or failed PLC1 CIP reads are not healthy-data fallbacks.
- If the Historian reports a CSV-header error, preserve the existing output
  for inspection and choose a compatible/new log file. It will not silently
  append rows under an incompatible header.

The API is unauthenticated, and containers have `NET_ADMIN`/`NET_RAW`.
Keep the deployment isolated and host publication on loopback.

## Optional Mininet path

[network.mininet_topology](../../network/mininet_topology.py) is provided for
Linux with Mininet and root privileges. It is **untested in live Mininet**.
Its two virtual bridges do not emulate the physical RIO ring, and Compose's
internal-network filtering is not a verified Mininet guarantee.
Use Docker Compose for the verified workflow.

Remember: the **65 documented addresses are aliases on 10 containers**, the
attacker is **PCN-only**, CIP has a **54-byte request / 125-byte PLC1 response**,
only PLC1's CIP layout is documented, **no CIP write format exists**, and the
bundled dataset is **synthetic**. See [all limitations](../known-limitations.md).
