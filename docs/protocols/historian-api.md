# Historian and dashboard API

Audience: Group 3 and anyone integrating with the simulation backend.
The [canonical schema](../../specs/04_protocol_contract.md#historian-rest-and-live-stream)
comes from the [master context](../../specs/00_PROJECT_MASTER_CONTEXT.md).
The implementation adds explicit observation quality and error fields.

## Connecting

| Caller | HTTP base | WebSocket |
|---|---|---|
| Docker host | `http://127.0.0.1:8000` | `ws://127.0.0.1:8000/ws/live` |
| Container attached to the PCN | `http://192.168.1.200:8000` | `ws://192.168.1.200:8000/ws/live` |

Interactive OpenAPI documentation is available at `/docs`.
No dashboard UI is served at `/`. The API is unauthenticated and is not
configured for cross-origin browser requests; a separately served dashboard
should use a same-origin development proxy for **both HTTP and WebSocket**.
Do not expose the API beyond loopback to work around browser restrictions.

## Read state and subscribe

`GET /api/state` returns the same state shape broadcast by `WS /ws/live`
at **1 Hz**. Abridged example with only one of the 68 tags:

```json
{
  "timestamp": "2026-11-10T16:00:00Z",
  "plant_mode": "Auto",
  "status": "Normal",
  "ids_alert": false,
  "quality": "Good",
  "historian_error": null,
  "plcs": {
    "PLC1": {
      "LIT-101": {
        "value": 520.0,
        "state": "Numeric",
        "unit": "mm",
        "alarm": "Normal",
        "quality": "Good",
        "source": "CIP",
        "observed_at": "2026-11-10T16:00:00Z"
      }
    }
  }
}
```

The complete `plcs` object contains PLC1-PLC6 and all 68 mapped tags.
PLC7 has no supplied tags and is not a seventh process-data object.
Tag IDs, units, kinds, and dataset-column names come from the
[register map](../../specs/02_plc_register_map.json).

Values are **network observations**, not direct physical-state substitutions.
PLC1's documented fields use CIP; the remaining fields use Modbus. Interpret
each tag's quality and `observed_at` independently of the top-level timestamp.

| Per-tag quality | Meaning for the UI |
|---|---|
| `Uninitialized` | No network observation yet; the displayed value is an initial placeholder |
| `Good` | Current poll succeeded without a reported protocol error |
| `Degraded` | Some data was obtained, but a protocol error occurred |
| `Unavailable` | No current reading; a retained value is not a successful live poll |
| `Stale` | Observation age exceeds the configured threshold (three seconds by default), or its timestamp is invalid |

Top-level `quality` is `Good` only when every tag is Good and Historian logging
has no reported error; otherwise it is `Degraded`. `historian_error` describes
a logging failure when present. `source` is `CIP` or `Modbus` after a reading,
and is empty before initialization.

Alarm strings include `Normal`, `LL`, `L`, `H`, `HH`, and `Triggered`, depending
on tag kind. Thresholds and initial latches come from the
[process specification](../../specs/03_physical_process_graph.yaml).
`status` (`Normal`/`Attack`) and `ids_alert` are separate from data quality;
neither is a built-in IDS decision.

## Operator control

Send JSON to `POST /api/control`.

| Command | Effect |
|---|---|
| `Start` | Enable automatic-control execution; optionally set `plant_mode` to `Auto` or `Manual` |
| `Stop` | Disable automatic control and request stopped/closed actuator states over Modbus |
| `Auto` | Select Auto mode; does not itself start a stopped plant |
| `Manual` | Select Manual mode, preventing automatic interlocks from overriding manual states |
| `Reset` | Stop equipment; clear the IDS flag and initial `FIT-502` HH latch without resetting tank volumes |
| `SetActuator` | Write one mapped actuator through Modbus; requires existing Manual mode and value `1` or `2` |

To start automatic control:

```json
{"command": "Start", "plant_mode": "Auto"}
```

For manual control, first select Manual mode, then issue a separate request:

```json
{"command": "Manual"}
```

```json
{"command": "SetActuator", "tag_id": "MV-101", "value": 2}
```

A successful actuator response is:

```json
{
  "ok": true,
  "applied_command": "SetActuator",
  "plant_mode": "Manual",
  "tag_id": "MV-101",
  "new_value": 2
}
```

Mode/start/stop/reset responses use the same keys with `tag_id` and `new_value`
set to `null`. Command acknowledgement is not proof of fresh feedback:
confirm the next observation and its quality.

| HTTP status | Expected cause |
|---|---|
| `400` | A requested tag is not a specified actuator |
| `409` | `SetActuator` was requested outside Manual mode |
| `422` | Invalid command/body, missing actuator fields, or invalid state value |
| `503` | A Modbus write or one or more requested actuator stops failed |

Stop/Reset can have **partial effects**: reachable equipment is stopped while
unreachable PLCs are reported in the failure response. Display the error,
do not report a successful complete plant stop, and do not silently retry
operator writes.

## Scope reminders

There is **no CIP write format** in the supplied specifications. The normal
dashboard control path is this API followed by Modbus, not CIP.
Only PLC1 has a documented CIP layout (54-byte request, 125-byte response).
The sample data is synthetic; an `Attack` label in replay is not a detection.
See the [Group 3 handover](../handovers/group-3-dashboard.md) for the network,
container-count, and untested-Mininet caveats.
