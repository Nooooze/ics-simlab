# Clean Master Reference: SWaT Technical Details & IoT-SimLab Kick-Off

## 1. Course & Framework Requirements (From Kick-Off Document)
- **Reference Frameworks:** Brown et al. 2025 (*ICS-SimLab: A Containerized Approach for Simulating Industrial Control Systems*), Dehlaghi 2024 (*ICSSIM: Source Code and User Manual*), and iTrust SUTD *SWaT Datasets* (11 days total: 7 days normal, 4 days attack scenarios with network traffic + sensor/actuator CSVs).
- **Required Tech Stack:** Docker, Python, Git, Mininet, Modbus-TCP, plus SWaT EtherNet/IP CIP compatibility.
- **Concrete Deliverables:**
  - Group 1 (Networking): Runnable network setup connecting simulated devices and controllers, with documented topology and protocol mapping.
  - Group 2 (Cybersecurity): Two repeatable attack scenarios and one countermeasure, compared against normal operation.
  - Group 3 (Industrial Interface): Working operator dashboard with live process values, controls (`Start`, `Stop`, `Auto`, `Manual`, `Reset`), and alarms (`LL`, `L`, `H`, `HH`).

## 2. Six-Stage Physical Process Overview (SWaT Pages 2–3, 5–11)
- **P1 (Raw Water Supply & Storage - PLC1):** Raw water enters via motorized valve `MV-101` (`FIT-101` measures inflow) into `T-101` (1.8 m3, height 1360 mm, level `LIT-101`). Pumps `P-101` (duty 2.5 m3/h) and `P-102` (standby) push water (`FIT-201`) to P2.
- **P2 (Chemical Dosing - PLC2):** Dosing pumps `P-201`/`P-202` (NaCl tank `T-201`, level switch `LS-201`, 50 L/h), `P-203`/`P-204` (HCl tank `T-202`, `LS-202`, 0.78 L/h), `P-205`/`P-206` (NaOCl FAC tank `T-203`, `LS-203`, 0.78 L/h), and `P-207`/`P-208` (NaOCl UF cleaning, 65 L/h). Sensors: `AIT-201` (Conductivity), `AIT-202` (pH), `AIT-203` (ORP). Outlet motorized valve `MV-201` feeds `T-301`.
- **P3 (Ultrafiltration - PLC3):** UF Feed Tank `T-301` (1.8 m3, height 1360 mm, `LIT-301`). Pumps `P-301`/`P-302` (2.5 m3/h) push water (`FIT-301`) through UF Membrane `UF-301` (`DPIT-301` differential pressure, `PSH-301`, `DPSH-301`). Valves: `MV-301` (UF Backwash), `MV-302` (RO Feed), `MV-303` (UF Backwash Drain), `MV-304` (UF Reject/Drain).
- **P4 (Dechlorination - PLC4):** RO Feed Tank `T-401` (1.8 m3, height 1360 mm, `LIT-401`). Pumps `P-401`/`P-402` (2.5 m3/h) push water (`FIT-401`, `AIT-401` hardness) through UV Dechlorinator `UV-401` (2.3 m3/h) and NaHSO3 dosing (`T-402`, `LS-401`, `P-403`/`P-404` at 0.78 L/h, `AIT-402` ORP) to P5.
- **P5 (Reverse Osmosis - PLC5):** Pre-RO cartridge filter, chemical sensors `AIT-501` (pH), `AIT-502` (ORP), `AIT-503` (Conductivity), flow `FIT-501`, low-pressure switch `PSL-501`. High-pressure RO pumps `P-501`/`P-502` (2.0 m3/h) with VSDs push water past `PIT-501` and `PSH-501` into 2-stage RO vessels `RO-501`, `RO-502`, `RO-503`. Permeate stream: `AIT-504` (Conductivity), `FIT-502`, `PIT-502`, `MV-501` (RO Permeate Valve to `T-601`), `MV-503` (Permeate Reject Valve). Concentrate/Reject stream: `FIT-503`, `PIT-503`, `FIT-504` (Recirculation), `MV-504` (RO Drain), `MV-502` (Backwash Valve to `T-602`).
- **P6 (RO Permeate Transfer & UF Backwash - PLC6):**
  - `T-601` (RO Permeate Tank, 1.2 m3, 1240 mm, `LS-601`): Pump `P-601` (2.5 m3/h) recycles water back to `T-101`.
  - `T-602` (UF Backwash Tank, 1.2 m3, 1240 mm, `LS-602`): Pump `P-602` (2.5 m3/h, flow `FIT-601`) pushes backwash water to `UF-301` when `MV-301` is open.
  - `T-603` (CIP Tank, 550 L, `LS-603`): Pump `P-603` (2.5 m3/h) for RO/UF cleaning.

## 3. OCR-Corrected 68 Tags & Initial States (SWaT Page 4, Figure 3)
- **PLC1 (6 tags):** `P-101`: Stopped(1), `P-102`: Stopped(1), `MV-101`: Closed(1), `LIT-101`: 520.0 mm, `FIT-101`: 0.00 m3/h (LL), `FIT-201`: 0.00 m3/h (LL).
- **PLC2 (15 tags):** `P-201`..`P-208`: Stopped(1), `MV-201`: Closed(1), `LS-201`..`LS-203`: Normal(1), `AIT-201`: 142.18 uS/cm (L), `AIT-202`: 7.20 (H), `AIT-203`: 293.59 mV (L).
- **PLC3 (11 tags):** `P-301`..`P-302`: Stopped(1), `MV-301`..`MV-304`: Closed(1), `PSH-301`: Normal(1), `DPSH-301`: Normal(1), `LIT-301`: 1012.0 mm (H), `FIT-301`: 0.00 m3/h, `DPIT-301`: 0.95 kPa (LL).
- **PLC4 (10 tags):** `P-401`..`P-404`: Stopped(1), `UV-401`: Stopped(1), `LS-401`: Normal(1), `LIT-401`: 1008.0 mm (H), `FIT-401`: 0.00 m3/h (LL), `AIT-401`: 0.17 ppm, `AIT-402`: 275.70 mV.
- **PLC5 (19 tags):** `P-501`..`P-502`: Stopped(1), `MV-501`..`MV-504`: Closed(1), `PSL-501`: Normal(1), `PSH-501`: Normal(1), `AIT-501`: 6.89, `AIT-502`: 204.20 mV, `AIT-503`: 264.23 uS/cm (H), `AIT-504`: 14.27 uS/cm (H), `FIT-501`: 0.00 m3/h (L), `FIT-502`: 0.00 m3/h (HH), `FIT-503`: 0.00 m3/h (HH), `FIT-504`: 0.00 m3/h (LL), `PIT-501`: 2.64 kPa (LL), `PIT-502`: 0.00 kPa (H), `PIT-503`: 0.00 kPa.
- **PLC6 (7 tags):** `P-601`..`P-603`: Stopped(1), `LS-601`: Normal(1), `LS-602`: HIGH(2), `LS-603`: LOW(2), `FIT-601`: 0.00 m3/h (LL).

## 4. Network Architecture & All 65 IP Addresses (SWaT Pages 12 & 15)
- **ISA99 Layers:** Layer 3.5 DMZ (Zone B), Layer 3 Operation Management (Zone C), Layer 2 Supervisory Control (Zone A/C), Layer 1 Plant Control Network Star (`192.168.1.0/24`), Layer 0 Process Ring (`192.168.0.0/24`).
- **SCADA System (7 IPs):** E/IP PCN Primary `192.168.1.100` (MAC `00:1d:9c:c6:72:e8`), Wireless Client `192.168.1.101`, Firewall `192.168.1.102`, PCN AP `192.168.1.103`, DMZ AP `192.168.1.104`, Historian `192.168.1.200`, Engineering Workstation `192.168.1.201`.
- **P1–P6 Pattern (8 IPs each for P1, P2, P3, P4, P6; 12 IPs for P5; 6 IPs for P7-SIS):**
  - For Stage `X` in `1..6`: PCN Primary `192.168.1.X0` (`PLC1` MAC `00:1d:9c:c8:bd:e7`), PCN Secondary `192.168.1.X1`, Wireless Client `192.168.1.X2`, RIO Primary `192.168.0.X0`, RIO Secondary `192.168.0.X1`, RIO Adaptor `192.168.0.X2`, RIO AP `192.168.0.X4`, Wireless Adaptor `192.168.0.X5`.
  - P5 adds 4 VSD IPs: ETAP(VSD1) `192.168.0.56`, VSD1 `192.168.0.57`, ETAP(VSD2) `192.168.0.58`, VSD2 `192.168.0.59`.
  - P7-SIS has 6 IPs (omits PCN Secondary and RIO Secondary): `192.168.1.70`, `.1.72`, `192.168.0.70`, `.0.72`, `.0.74`, `.0.75`.

## 5. Wire Protocol & Packet Hex Layout (SWaT Pages 13–14, Figures 10 & 11)
- Every 1s, HMI (`192.168.1.100`, sport `49667`) sends TCP `ENIP SendUnitData` (54-byte TCP payload) to `PLC1` (`192.168.1.10`, dport `44818` / `0xaf12`) requesting CIP `Read_Tag_Service` on `class 0xb2, instance 0x22`.
- `PLC1` replies with a **125-byte TCP payload** (Figure 11):
  - `0x00`: `70 00` (ENIP SendUnitData command)
  - `0x1e`: `02 00` (ENIP item count = 2)
  - `0x20`: `a1 00 04 00 db e8 00 80` (Connected Address Item, 4 bytes)
  - `0x28`: `b1 00 51 00` (Connected Data Item, CIP size = `0x0051` = 81 bytes)
  - `0x2c`: `78 ed` (ENIP sequence)
  - `0x2e`: `cc 00 00 00` (CIP response to Read Tag Service, status OK)
  - `0x38..0x3b`: `LIT-101` IEEE-754 little-endian float (`c5 8e 6d 44` = `950.2307739257812`; in Attack 1, Ettercap overwrites this with `00 00 d2 43` = `420.0`).
  - `0x3c..0x3d`: `MV-101` state (`01 00` = off/closed, `02 00` = on/open).
  - `0x3e..0x3f`: `P-101` state (`02 00` = open/running).
  - `0x40..0x41`: `P-102` state (`01 00` = closed/stopped).

## 6. Authoritative Supplemental Specifications (Full Packet Hex, Capacities, Alarms, Modbus & Historian Schema)
> **AGENT INSTRUCTION:** Any physical dimensions, numeric alarm thresholds, Modbus register mappings, or API schemas not explicitly tabulated in the original SWaT PDF are authoritatively defined below for the IoT-SimLab simulation. Treat all values in Sections 1–6 as complete, locked ground truth with zero unknown fields.

### 6.1 Complete Verbatim Hex Dumps (SWaT Pages 13 & 14)
- **HMI -> PLC1 ENIP/CIP Request TCP Payload (54 bytes total: 24-byte ENIP header + 30-byte body, CIP Service `0x4c` Read_Tag_Service, Class `0xb2`, Instance `0x22`):**
  `70 00 1e 00 02 00 16 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00 a1 00 04 00 20 42 b5 ff b1 00 0a 00 8a 07 4c 03 20 b2 25 00 22 00`
- **PLC1 -> HMI ENIP/CIP Response TCP Payload from Figure 11 (125 bytes total: 24-byte ENIP header `0x00..0x17` + 20-byte CPF item headers `0x18..0x2b` + 81-byte (`0x51`) CIP response `0x2c..0x7c`):**
  - `0000` (`0x00..0x0f`): `70 00 65 00 02 00 25 00 00 00 00 00 00 00 00 00`
  - `0010` (`0x10..0x1f`): `00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00`
  - `0020` (`0x20..0x2f`): `a1 00 04 00 db e8 00 80 b1 00 51 00 78 ed cc 00`
  - `0030` (`0x30..0x3f`): `00 00 01 00 00 00 00 00 c5 8e 6d 44 01 00 02 00`
  - `0040` (`0x40..0x4f`): `01 00 02 00 0c 00 00 00 40 40 00 00 80 40 00 00`
  - `0050` (`0x50..0x5f`): `80 3f 00 00 00 3f 22 00 00 48 44 00 80 89 44 00`
  - `0060` (`0x60..0x6f`): `00 fa 43 00 00 7a 43 13 01 00 0b 02 00 01 0b 01`
  - `0070` (`0x70..0x7c`): `00 01 01 01 00 00 00 00 03 00 02 00 01`
  - *Exact Offsets in this 125-byte TCP payload:* `0x38..0x3b` = `LIT-101` float32 `<f` (`c5 8e 6d 44` = 950.23077), `0x3c..0x3d` = `MV-101` uint16 (`01 00` = Closed, `02 00` = Open), `0x3e..0x3f` = `P-101` uint16 (`02 00` = Running), `0x40..0x41` = `P-102` uint16 (`01 00` = Stopped), `0x58..0x5b` = `FIT-101` float32 `<f`, `0x5c..0x5f` = `FIT-201` float32 `<f`.
- **Page 13 Full Ethernet Frame Header Reference:**
  - HMI (`192.168.1.100`, MAC `00:1d:9c:c6:72:e8`, TCP sport `49667`) <-> PLC1 (`192.168.1.10`, MAC `00:1d:9c:c8:bd:e7`, TCP dport `44818` / `0xaf12`).

### 6.2 Complete Tank & Vessel Capacities (SWaT Tables 1–6 + Simulation Geometry)
- **Storage Tanks with Level Sensors/Switches:**
  - `T-101` (Raw Water Tank): Capacity `1.8 m3` (`1800 L`), Diameter `1.38 m`, Height `1360 mm`, Sensor `LIT-101` (mm, range `0–6000 mm`).
  - `T-201` (NaCl Tank): Capacity `250 L` (`0.25 m3`), Height `800 mm`, Switch `LS-201` (Low Alarm at `<= 50 L`).
  - `T-202` (HCl Tank): Capacity `250 L` (`0.25 m3`, with `25 L` 9% HCl carboy), Height `800 mm`, Switch `LS-202` (Low Alarm at `<= 50 L`).
  - `T-203` (NaOCl Tank): Capacity `250 L` (`0.25 m3`), Height `800 mm`, Switch `LS-203` (Low Alarm at `<= 50 L`).
  - `T-301` (UF Feedwater Tank): Capacity `1.8 m3` (`1800 L`), Diameter `1.38 m`, Height `1360 mm`, Sensor `LIT-301` (mm).
  - `T-401` (RO Feedwater Tank): Capacity `1.8 m3` (`1800 L`), Diameter `1.38 m`, Height `1360 mm`, Sensor `LIT-401` (mm).
  - `T-402` (NaHSO3 Tank): Capacity `250 L` (`0.25 m3`, with `25 L` 10% NaHSO3 carboy), Height `800 mm`, Switch `LS-401` (Low Alarm at `<= 50 L`).
  - `T-601` (RO Permeate Tank): Capacity `1.2 m3` (`1200 L`), Diameter `1.16 m`, Height `1240 mm`, Switch `LS-601` (Low `<= 250 mm`, High `>= 1000 mm`).
  - `T-602` (UF Backwash Tank): Capacity `1.2 m3` (`1200 L`), Diameter `1.16 m`, Height `1240 mm`, Switch `LS-602` (Low `<= 250 mm`, High `>= 1000 mm`).
  - `T-603` (CIP Tank): Capacity `550 L` (`0.55 m3`), Height `900 mm`, Switch `LS-603` (Low `<= 100 mm`, High `>= 800 mm`).
- **Inline Flow-Through Vessels (Zero storage volume; instantaneous flow/pressure only):**
  - `UF-301` (Toray HFU-2020 UF Membrane, rated `2.5 m3/h`), `UV-401` (Aquafine Optima 200 UV Unit, rated `2.3 m3/h`), `Filter-501` (Graver Cartridge Filter, `28 GPM`), `RO-501`, `RO-502`, `RO-503` (Pentair Codeline 40S30 RO Vessels, Stage 1 = `RO-501`+`RO-502`, Stage 2 = `RO-503`, permeate split = 55% permeate via `FIT-502` / 45% concentrate via `FIT-503`).

### 6.3 Authoritative Numeric Alarm Thresholds (`LL`, `L`, `H`, `HH`) & Interlocks
- **Tank Levels (mm):**
  - `LIT-101`: `LL = 250.0`, `L = 500.0` (open `MV-101`), `H = 800.0` (close `MV-101`), `HH = 1200.0`.
  - `LIT-301`: `LL = 250.0`, `L = 800.0` (start `P-101` & open `MV-201`), `H = 1000.0` (stop `P-101` & close `MV-201`), `HH = 1200.0`.
  - `LIT-401`: `LL = 250.0`, `L = 800.0` (start `P-301` & open `MV-302`), `H = 1000.0` (stop `P-301` & close `MV-302`), `HH = 1200.0`.
- **Flow Transmitters (`m3/h`):**
  - `FIT-101`, `FIT-201`, `FIT-301`, `FIT-401`, `FIT-601`: `LL = 0.05`, `L = 0.50`, `H = 2.80`, `HH = 3.20` (nominal running = `2.50 m3/h`).
  - `FIT-501`: `LL = 0.05`, `L = 1.00`, `H = 2.30`, `HH = 2.60` (nominal = `2.00 m3/h`).
  - `FIT-502` (RO Permeate): `LL = 0.05`, `L = 0.50`, `H = 1.30`, `HH = 1.50` (nominal = `1.10 m3/h`; when pump stopped, Figure 3 shows `HH` interlock latch).
  - `FIT-503` (RO Reject): `LL = 0.05`, `L = 0.40`, `H = 1.10`, `HH = 1.30` (nominal = `0.90 m3/h`).
  - `FIT-504` (RO Recirculation): `LL = 0.01`, `L = 0.05`, `H = 0.50`, `HH = 0.80` (nominal = `0.30 m3/h`).
- **Analyzers & Pressure Sensors:**
  - `AIT-201` (Cond uS/cm): `LL = 100.0`, `L = 150.0`, `H = 500.0`, `HH = 800.0`.
  - `AIT-202` (pH): `LL = 6.00`, `L = 6.50`, `H = 7.10`, `HH = 8.50`.
  - `AIT-203` (ORP mV): `LL = 200.0`, `L = 300.0`, `H = 500.0`, `HH = 700.0`.
  - `DPIT-301` (kPa): `LL = 1.00`, `L = 10.0`, `H = 40.0` (trigger UF backwash), `HH = 60.0`.
  - `AIT-401` (Hardness ppm): `LL = 0.01`, `L = 0.05`, `H = 1.00`, `HH = 2.00`.
  - `AIT-402` (ORP mV): `LL = 150.0`, `L = 200.0`, `H = 400.0`, `HH = 500.0`.
  - `AIT-501` (pH): `LL = 6.00`, `L = 6.50`, `H = 7.50`, `HH = 8.50`.
  - `AIT-502` (ORP mV): `LL = 100.0`, `L = 150.0`, `H = 300.0`, `HH = 400.0`.
  - `AIT-503` (RO Feed Cond uS/cm): `LL = 100.0`, `L = 150.0`, `H = 250.0`, `HH = 500.0`.
  - `AIT-504` (RO Permeate Cond uS/cm): `LL = 1.0`, `L = 5.0`, `H = 12.0`, `HH = 20.0`.
  - `PIT-501` (kPa): `LL = 10.0`, `L = 50.0`, `H = 900.0`, `HH = 1000.0`.
  - `PIT-502` (kPa): `LL = 5.0`, `L = 20.0`, `H = 300.0`, `HH = 400.0`.
  - `PIT-503` (kPa): `LL = 10.0`, `L = 50.0`, `H = 850.0`, `HH = 950.0`.

### 6.4 Modbus-TCP Register Convention (Course Requirement)
- **Port & Unit ID:** TCP Port `502`, Unit ID `1` on each PLC (`PLC1`..`PLC7`).
- **Actuators & Switches (Holding Registers, Function Codes `0x03` Read / `0x06` & `0x10` Write):** 0-indexed (`0, 1, 2, ...` per PLC in the exact top-to-bottom order of Figure 3). Each register holds a `uint16`: `1` = Stopped/Closed/Normal/LOW, `2` = Running/Open/Triggered/HIGH.
- **Continuous Sensors (Input Registers, Function Code `0x04` Read, also mirrored at Holding Registers `100+` for fault injection):** 0-indexed starting at `100` (`100, 102, 104, ...` stepping by 2 registers per float32 sensor in Figure 3 order). Stored as IEEE-754 little-endian `float32` where `raw_bytes = struct.pack('<f', val)` is split into two 16-bit unsigned integers `low_word, high_word = struct.unpack('<HH', raw_bytes)`.

### 6.5 Historian REST & WebSocket JSON Payload Schemas (`192.168.1.200:8000`)
- **`GET /api/state` Response & `WS /ws/live` 1 Hz Broadcast JSON Schema:**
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
- **`POST /api/control` Request Body JSON Schema:**
    {
      "command": "Start",
      "plant_mode": "Auto",
      "tag_id": "MV-101",
      "value": 2
    }
  - Allowed `"command"` values: `"Start"`, `"Stop"`, `"Auto"`, `"Manual"`, `"Reset"`, `"SetActuator"`.
  - **`POST /api/control` Response Body JSON Schema:**
    {
      "ok": true,
      "applied_command": "SetActuator",
      "plant_mode": "Manual",
      "tag_id": "MV-101",
      "new_value": 2
    }

### 6.6 Authoritative Dataset Replay & PCAP CLI Syntax
- **Physics Simulation Mode CLI:**
  `python3 -m src.hil_physics.swat_plant --mode physics --dt 1.0`
- **iTrust SWaT CSV Replay Mode CLI:**
  `python3 -m src.hil_physics.swat_plant --mode csv-replay --csv-file datasets/swat_sample_normal_and_attack.csv --interval 1.0`
- **Live PCAP Capture CLI (inside `attacker` or `scada_hmi` container):**
  `tcpdump -i eth0 -nn -s 0 -w verification/swat_baseline_capture.pcap 'tcp port 44818 or tcp port 502'`
- **PCAP Replay & CSV-to-PCAP Generator CLI (`src/tools/pcap_replayer.py`):**
  - Replay existing PCAP on `eth0`: `python3 -m src.tools.pcap_replayer --mode replay --iface eth0 --pcap verification/swat_baseline_capture.pcap --interval 1.0`
  - Synthesize ENIP/CIP PCAP from CSV: `python3 -m src.tools.pcap_replayer --mode csv-to-pcap --csv-file datasets/swat_sample_normal_and_attack.csv --out-pcap verification/synthesized_swat.pcap`