# IoT-SimLab implementation phases

Complete each phase in order: implement it, write its pytest tests, run the tests,
and resolve failures before checking it off and moving to the next phase.

- [x] Phase 1: Codec and EtherNet/IP CIP packet engine
  - Test: `python -m pytest tests/test_phase1_codec.py`
- [x] Phase 2: HIL physics engine and iTrust CSV dataset replayer
  - Test: `python -m pytest tests/test_phase2_plant.py`
- [x] Phase 3: Dual-stack PLC server and inter-PLC network control
  - Test: `python -m pytest tests/test_phase3_plcs.py`
- [x] Phase 4: SCADA HMI poller, historian, dashboard API, and PCAP replayer
  - Test: `python -m pytest tests/test_phase4_supervisory.py`
- [x] Phase 5: 65-IP containerized network and optional Mininet wrapper
  - Test: `python -m pytest tests/test_phase5_network.py`

The checked-in reference and ENIP length fields specify a 54-byte request and
a 125-byte response. Use these verified payloads for Phase 1.

Phase 2 uses the specified mass balance and equipment rates. Unspecified
chemical and pressure dynamics remain at their supplied initial values, and
assumed initial volumes must be documented. The supplied June 2020 workbooks
use a different, incomplete set of columns; the generated 68-tag CSV is
synthetic and must not be described as their exact header.

Phase 3 uses Modbus for all specified registers, PLC1's documented CIP read,
and explicit CIP service-not-supported replies for PLC2-PLC7 and CIP writes.
PLC7 has no tags in the supplied register map.

Phase 5 keeps the 65 documented SWaT IPs separate from the additional
simulation-only attacker at `192.168.1.250`. The HIL process runs inside the
historian container. The two SWaT bridges are internal; the 65 documented
addresses are pinged from dual-homed PLC1. A separate Docker-managed network
connects only the historian to publish its API on host loopback.

The user removed the conflicting leftover Docker networks; create dedicated
`pcn_net` and `rio_net` networks.
