# Protocol reference

This is the implementation support guide. Exact bytes, tag addresses, and
schemas remain in the [protocol contract](../../specs/04_protocol_contract.md),
[register map](../../specs/02_plc_register_map.json), and
[master context](../../specs/00_PROJECT_MASTER_CONTEXT.md).

## Support matrix

| Interface | Implemented behavior | Boundary |
|---|---|---|
| Modbus-TCP, TCP `502`, unit `1` | Specified registers on PLC1-PLC6; all seven PLCs accept connections | PLC7 has no tag map; undefined addresses return an exception |
| EtherNet/IP CIP, TCP `44818` | PLC1's documented connected Read Tag service (`0x4c`), class `0xb2`, instance `0x22` | PLC2-PLC7 return service-not-supported (`0x08`) |
| CIP writes | Explicit unsupported-service response | No CIP write format exists in the supplied specifications |
| Historian HTTP/WebSocket, TCP `8000` | State, operator control, live stream | Unauthenticated lab API; host publication is loopback-only |

This is limited reference-packet compatibility, not a complete EtherNet/IP
implementation or a vendor-device emulator. Only PLC1 has a documented CIP
tag layout; layouts for other PLCs must not be extrapolated.

## Modbus registers and encoding

- Addresses are **zero-based**, per PLC, exactly as listed in the register map.
- Discrete actuator/switch values are `uint16` holding registers, supporting
  FC `0x03` reads and FC `0x06` / `0x10` writes.
- Continuous values are `float32` input-register pairs from address `100`,
  advancing by two registers, read with FC `0x04`. Holding-register mirrors
  exist at the specified addresses for the lab's fault-injection contract.
- Float values are encoded from IEEE-754 little-endian bytes into **low word,
  then high word**. Do not apply a generic high-word-first float decoder.
- The specified discrete codes are `1` and `2`; their display labels depend
  on equipment kind. A switch's triggered/high/low interpretation must come
  from its tag metadata, not a universal actuator label.

Reuse the [shared codec](../../src/common/codec.py) and
[Modbus helpers](../../src/common/modbus.py) rather than copying register
conversion logic. Use the [Historian control API](historian-api.md) for normal
dashboard operation instead of inventing a CIP write request.

## CIP packets and polling

The reference request is **54 bytes** and the successful PLC1 response is
**125 bytes**, both measured as **TCP payloads**, not Ethernet-frame lengths.
TCP may split or combine application messages; consumers must honor the
encapsulation length rather than assuming one received segment per packet.

Exact reference hex and tag offsets are retained in the
[canonical CIP section](../../specs/04_protocol_contract.md#ethernetip-cip).
The Figure 11 response is a reference packet, not the initial physical state
from Figure 3.

The HMI at `192.168.1.100` polls PLC1-PLC6 at a one-second cadence:

1. Read each PLC's mapped Modbus values.
2. Attempt the reference CIP read. PLC1 uses source port `49667` and contributes
   the documented CIP fields; PLC2-PLC6 explicitly reject the unsupported
   service and continue using Modbus.
3. Store the readings with source, quality, and observation time.

PLC7 is not in this tag-poll cycle because no process tags are published for
it. A supported Modbus connection is not a promise that every address exists.
Similarly, a listening CIP port is not a promise of full tag support.

The [Historian API reference](historian-api.md) describes how observations,
alarms, and operator commands are presented to Group 3.

## Network and data caveats

The lab's **65 documented IP addresses are primary addresses and aliases on
10 containers**, not independent devices. The simulation-only attacker at
`192.168.1.250` is **PCN-only**, with no RIO interface or state-volume mount.
See the [zone/container diagram](../architecture/overview.md).

The bundled dataset and generated captures are **synthetic**; capture
generation covers only the documented PLC1 CIP layout. Raw frame replay does
not reconstruct a live TCP session. The optional Mininet wrapper is
**untested in live Mininet**. Consult
[known limitations](../known-limitations.md) before interpreting protocol
coverage or experimental results.
