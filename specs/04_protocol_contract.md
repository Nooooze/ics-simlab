# IoT-SimLab Protocol Contract

Source: [00_PROJECT_MASTER_CONTEXT.md](./00_PROJECT_MASTER_CONTEXT.md).

## Endpoints and polling

| Service | Endpoint | Contract |
|---|---|---|
| Modbus-TCP | PLC1–PLC7, TCP/502 | Unit ID 1; discrete holding registers and continuous input registers |
| EtherNet/IP CIP | PLC1–PLC7, TCP/44818 | HMI polls PLCs at 1 Hz; PLC1 reference request/response below |
| Historian REST/WebSocket | `192.168.1.200:8000` | 1 Hz dataset logging, REST state/control routes and live WebSocket |

The HMI address is `192.168.1.100`, TCP source port `49667`. Its PLC1 EtherNet/IP destination is `192.168.1.10:44818` (`0xaf12`).

## Modbus-TCP

- TCP port: `502`; Unit ID: `1` for each PLC.
- Discrete actuator/switch registers: 0-based sequential addresses per PLC in the register-map tag order; `uint16`; FC `0x03` read, FC `0x06` and `0x10` write.
- Continuous sensors: FC `0x04`, starting at input-register address `100` and increasing by two per `float32` sensor; IEEE-754 little-endian (`<f`). Pack each value with `struct.pack('<f', val)` and split the bytes as `low_word, high_word = struct.unpack('<HH', raw_bytes)`. The same sensor values are mirrored to holding registers starting at `100` for fault injection.
- State values: `1` = Stopped/Closed/Normal/LOW; `2` = Running/Open/Triggered/HIGH.
- Per-tag addresses and initial values are in [02_plc_register_map.json](./02_plc_register_map.json).
- PLC7 has no tags in the supplied register map; its server accepts Modbus
  connections but returns an illegal-address exception for undefined registers.

## EtherNet/IP CIP

The HMI issues an ENIP `SendUnitData` request every second, using CIP `Read_Tag_Service` (`0x4c`), class `0xb2`, instance `0x22`. The request is a 54-byte TCP payload:

```text
70 00 1e 00 02 00 16 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00 a1 00 04 00 20 42 b5 ff b1 00 0a 00 8a 07 4c 03 20 b2 25 00 22 00
```

The PLC1 Figure 11 response is a 125-byte TCP payload. Spaces/newlines below are formatting only:

```text
70 00 65 00 02 00 25 00 00 00 00 00 00 00 00 00
00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00
a1 00 04 00 db e8 00 80 b1 00 51 00 78 ed cc 00
00 00 01 00 00 00 00 00 c5 8e 6d 44 01 00 02 00
01 00 02 00 0c 00 00 00 40 40 00 00 80 40 00 00
80 3f 00 00 00 3f 22 00 00 48 44 00 80 89 44 00
00 fa 43 00 00 7a 43 13 01 00 0b 02 00 01 0b 01
00 01 01 01 00 00 00 00 03 00 02 00 01
```

Reference fields and byte offsets (offsets are from the start of the TCP payload):

| Offset | Length | Field | Encoding/value |
|---|---:|---|---|
| `0x00` | 2 | ENIP command | `70 00`, SendUnitData |
| `0x1e` | 2 | CPF item count | `02 00` |
| `0x20` | 8 | Connected Address Item | `a1 00 04 00 db e8 00 80` |
| `0x28` | 4 | Connected Data Item header | `b1 00 51 00` |
| `0x2c` | 2 | ENIP sequence | `78 ed` |
| `0x2e` | 4 | CIP response/status | `cc 00 00 00` |
| `0x38` | 4 | `LIT-101` | float32 `<f`, `c5 8e 6d 44` (950.23077); attack example `00 00 d2 43` (420.0) |
| `0x3c` | 2 | `MV-101` | uint16 little-endian: `01 00` closed, `02 00` open |
| `0x3e` | 2 | `P-101` | uint16 little-endian; reference response `02 00` running |
| `0x40` | 2 | `P-102` | uint16 little-endian; reference response `01 00` stopped |
| `0x58` | 4 | `FIT-101` | float32 `<f` |
| `0x5c` | 4 | `FIT-201` | float32 `<f` |

The Figure 11 response is a reference packet, not the Figure 3 initial state; the register map records the latter.

### Implementation limitation

The published material defines a CIP tag layout only for PLC1. PLC1 implements
the documented `0x4c` read of class `0xb2`, instance `0x22`, with the Figure 11
offsets above. PLC2–PLC7 return CIP **Service not supported** (general status
`0x08`) rather than fabricated tag layouts or instance IDs. CIP write services
are also unsupported. Full CIP tag addressing for PLC2–PLC7 is not published in
the supplied SWaT technical documentation and was not fabricated. Modbus-TCP is
the fully supported register protocol across PLC1–PLC7, within the addresses
actually present in the register map.

## Operating modes

### Physics simulation

```powershell
python3 -m src.hil_physics.swat_plant --mode physics --dt 1.0
```

### iTrust SWaT CSV replay

```powershell
python3 -m src.hil_physics.swat_plant --mode csv-replay --csv-file datasets/swat_sample_normal_and_attack.csv --interval 1.0
```

### Live PCAP capture

Run inside the `attacker` container. Its `/app/verification` directory is
mounted to the host's `verification` directory:

```bash
tcpdump -i eth0 -nn -s 0 -w /app/verification/swat_baseline_capture.pcap 'tcp port 44818 or tcp port 502'
```

### PCAP replay

Replay an existing capture on `eth0`:

```bash
python3 -m src.tools.pcap_replayer --mode replay --iface eth0 --pcap /app/verification/swat_baseline_capture.pcap --interval 1.0
```

### CSV-to-PCAP generation

Synthesize an ENIP/CIP PCAP from the CSV dataset:

```bash
python3 -m src.tools.pcap_replayer --mode csv-to-pcap --csv-file /app/datasets/swat_sample_normal_and_attack.csv --out-pcap /app/verification/synthesized_swat.pcap
```

## Historian REST and live stream

Base address: `http://192.168.1.200:8000`.
The container deployment also publishes the API on the Docker host at
`http://127.0.0.1:8000`; the `/ws/live` WebSocket is available there as well.

### `GET /api/state` response and `WS /ws/live` broadcast

The WebSocket broadcasts this state shape at 1 Hz; `GET /api/state` returns the same JSON structure:

```json
{
  "timestamp": "2026-11-10T16:00:00Z",
  "plant_mode": "Auto",
  "status": "Normal",
  "ids_alert": false,
  "plcs": {
    "PLC1": {
      "P-101": {"value": 1, "state": "Stopped", "unit": "enum", "alarm": "Normal"},
      "P-102": {"value": 1, "state": "Stopped", "unit": "enum", "alarm": "Normal"},
      "MV-101": {"value": 1, "state": "Closed", "unit": "enum", "alarm": "Normal"},
      "LIT-101": {"value": 520.0, "state": "Numeric", "unit": "mm", "alarm": "Normal"},
      "FIT-101": {"value": 0.0, "state": "Numeric", "unit": "m3/h", "alarm": "LL"},
      "FIT-201": {"value": 0.0, "state": "Numeric", "unit": "m3/h", "alarm": "LL"}
    }
  }
}
```

The example shows the PLC1 tag object shape. The complete PLC/tag catalog and units are in [02_plc_register_map.json](./02_plc_register_map.json). Alarm labels include `LL`, `L`, `H`, and `HH`.

The implementation adds `quality`, `source`, and `observed_at` per tag, plus
top-level `quality` and `historian_error`. Before the first poll values are
marked `Uninitialized`; failed polls are marked `Unavailable`, and observations
older than three seconds are marked `Stale` by default. PLC1's documented CIP
read is used for its published response fields; the remaining values come from
Modbus. This distinction preserves network-visible CIP spoofing effects.

### `POST /api/control`

Request body:

```json
{
  "command": "Start",
  "plant_mode": "Auto",
  "tag_id": "MV-101",
  "value": 2
}
```

Allowed `command` values are `Start`, `Stop`, `Auto`, `Manual`, `Reset`, and `SetActuator`.

Response body:

```json
{
  "ok": true,
  "applied_command": "SetActuator",
  "plant_mode": "Manual",
  "tag_id": "MV-101",
  "new_value": 2
}
```

Historian output is logged at 1 Hz to `logs/swat_live_dataset.csv`.
`SetActuator` requires Manual mode and writes the actuator through its PLC's
Modbus server. `Start` enables control, `Stop` disables it and requests
stopped/closed states over Modbus, and `Reset` also clears the IDS flag and the
specified `FIT-502` initial HH latch without changing tank volumes. A failed
stop or write is returned as HTTP 503 rather than reported as successful.

## Source consistency note

Sections 6.4–6.6 of the master context are the authoritative reference for the register convention, JSON payloads, and CLI syntax documented above.
