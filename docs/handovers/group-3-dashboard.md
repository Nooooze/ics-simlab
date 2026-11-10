# Group 3 handover: industrial dashboard

## What is ready, and what you build

Group 1 provides the plant/backend, network HMI poller, Historian CSV logging,
and REST/WebSocket/operator-control API. Group 3 builds the dashboard UI:
process views, all 68 tag displays, alarms, communication-health indicators,
and operator controls. **No finished dashboard is included in this repository.**

Read the [main README](../../README.md), [data-flow diagram](../architecture/overview.md),
and [Historian API reference](../protocols/historian-api.md).
The [master context](../../specs/00_PROJECT_MASTER_CONTEXT.md) and
[register map](../../specs/02_plc_register_map.json) define the data contract.

## Connect to a running backend

Start the backend from the repository root:

```powershell
docker compose up --build -d
```

| Dashboard location | REST | Live WebSocket |
|---|---|---|
| Docker host | `http://127.0.0.1:8000/api/state` | `ws://127.0.0.1:8000/ws/live` |
| Explicitly PCN-attached container | `http://192.168.1.200:8000/api/state` | `ws://192.168.1.200:8000/ws/live` |

Use `/docs` for interactive API documentation. The root `/` is not a
dashboard. For a separate browser development server, proxy HTTP and WebSocket
through the same origin; the backend does not configure CORS. Do not publish
the unauthenticated API to untrusted networks.

Do not bypass the HMI by reading the shared database or polling PLCs directly
for UI values. The supported dashboard surface is the Historian's **network
observations**, not private physical-state internals.

## UI integration checklist

- Render all **68 tags across PLC1-PLC6** using tag IDs/units/kinds from the
  register map. PLC7 has no supplied tags.
- Subscribe at the existing **1 Hz** WebSocket cadence; reconnect explicitly
  and display a disconnected state. `GET /api/state` provides the same shape.
- Show per-tag `quality`, `source`, and `observed_at`, plus overall `quality`
  and `historian_error`. Do not show a retained number as healthy live data
  after a stale or failed poll.
- Display alarms such as `LL`, `L`, `H`, `HH`, and switch `Triggered` alongside
  communication health. Alarm state and data quality are separate concepts.
- Offer `Start`, `Stop`, `Auto`, `Manual`, and `Reset`. Auto selects a mode;
  Start enables automatic control. A fresh backend begins stopped.
- Enable `SetActuator` only in Manual mode, for mapped actuators and states
  `1`/`2`. Report backend errors; command acknowledgement is not fresh feedback.
- Explain that Reset stops equipment and clears the IDS flag/initial
  `FIT-502` latch, but **does not reset tank volumes**.
- Treat HTTP 503 on Stop/Reset as a potentially **partial** stop, not a
  successful complete plant shutdown.
- Keep `Normal`/`Attack` replay status, `ids_alert`, process alarms, and
  communication quality visually distinct. There is no built-in IDS.

## Boundaries that must remain visible

| Topic | Actual backend behavior |
|---|---|
| CIP packets | **54-byte request, 125-byte PLC1 response** of TCP payload |
| CIP support | **Only PLC1** has a documented tag layout; **no CIP write format exists** in the supplied specs. Dashboard actuator commands use the API and Modbus. |
| Lab workstation | The `attacker` container is **PCN-only**, with no RIO interface or state-volume mount |
| Device count | **65 documented addresses are aliases on 10 containers**, not 65 independent hardware devices |
| Demo provenance | The bundled dataset is **synthetic**; do not label it as a real iTrust capture |
| Mininet | The optional wrapper is **untested in live Mininet** |

Chemistry and pressure readings do not have modeled dynamics in physics mode;
the model is not a full hydraulic/safety system. See
[known limitations](../known-limitations.md) before presenting realism claims.

## Verify the handover

With [development requirements](../../requirements-dev.txt) installed:

```powershell
python -m pytest tests\unit\test_supervisory.py tests\integration
```

The tests cover the API/quality/control contract, real host HTTP/WebSocket
access, 68 observed tags, and one-second streaming. They do not test a Group 3
frontend. Validate your own disconnected, stale-data, and failed-control UI
states as well as the normal live view.
