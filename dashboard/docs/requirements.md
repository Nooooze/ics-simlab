# Requirements: Operator Dashboard (Group 3)

## 1. Scope
Operator dashboard for the SWaT digital twin (IoT-SimLab). Data source:
Historian API (`GET /api/state`, `WS /ws/live`, `POST /api/control`).
Covers PLC1-PLC6 (68 tags). PLC7 has no published tags.

## 2. User stories
**Operator**
- I see all six process stages with live values at a glance.
- I see per-tag data quality, so I never mistake stale data for live data.
- I am alerted to LL, L, H, HH and Triggered alarms and can acknowledge them.
- I can Start, Stop, switch Auto/Manual and Reset the plant.
- In Manual mode, I can set an actuator (value 1 or 2).
- I see a clear "disconnected" state if the live feed drops.

**Administrator**
- I can manage users and roles.
- I can see backend errors and logging problems (`historian_error`).

## 3. Process values
| PLC | Tag | Kind | Unit | Initial value | Initial alarm |
|---|---|---|---|---|---|
| PLC1 | P-101 | pump | state | 1 | - |
| PLC1 | P-102 | pump | state | 1 | - |
| PLC1 | MV-101 | motorized_valve | state | 1 | - |
| PLC1 | LIT-101 | sensor | mm | 520.0 | - |
| PLC1 | FIT-101 | sensor | m3/h | 0.0 | LL |
| PLC1 | FIT-201 | sensor | m3/h | 0.0 | LL |
| PLC2 | P-201 | pump | state | 1 | - |
| PLC2 | P-202 | pump | state | 1 | - |
| PLC2 | P-203 | pump | state | 1 | - |
| PLC2 | P-204 | pump | state | 1 | - |
| PLC2 | P-205 | pump | state | 1 | - |
| PLC2 | P-206 | pump | state | 1 | - |
| PLC2 | P-207 | pump | state | 1 | - |
| PLC2 | P-208 | pump | state | 1 | - |
| PLC2 | MV-201 | motorized_valve | state | 1 | - |
| PLC2 | LS-201 | level_switch | state | 1 | - |
| PLC2 | LS-202 | level_switch | state | 1 | - |
| PLC2 | LS-203 | level_switch | state | 1 | - |
| PLC2 | AIT-201 | sensor | uS/cm | 142.18 | L |
| PLC2 | AIT-202 | sensor | pH | 7.2 | H |
| PLC2 | AIT-203 | sensor | mV | 293.59 | L |
| PLC3 | P-301 | pump | state | 1 | - |
| PLC3 | P-302 | pump | state | 1 | - |
| PLC3 | MV-301 | motorized_valve | state | 1 | - |
| PLC3 | MV-302 | motorized_valve | state | 1 | - |
| PLC3 | MV-303 | motorized_valve | state | 1 | - |
| PLC3 | MV-304 | motorized_valve | state | 1 | - |
| PLC3 | PSH-301 | pressure_switch | state | 1 | - |
| PLC3 | DPSH-301 | pressure_switch | state | 1 | - |
| PLC3 | LIT-301 | sensor | mm | 1012.0 | H |
| PLC3 | FIT-301 | sensor | m3/h | 0.0 | - |
| PLC3 | DPIT-301 | sensor | kPa | 0.95 | LL |
| PLC4 | P-401 | pump | state | 1 | - |
| PLC4 | P-402 | pump | state | 1 | - |
| PLC4 | P-403 | pump | state | 1 | - |
| PLC4 | P-404 | pump | state | 1 | - |
| PLC4 | UV-401 | uv_unit | state | 1 | - |
| PLC4 | LS-401 | level_switch | state | 1 | - |
| PLC4 | LIT-401 | sensor | mm | 1008.0 | H |
| PLC4 | FIT-401 | sensor | m3/h | 0.0 | LL |
| PLC4 | AIT-401 | sensor | ppm | 0.17 | - |
| PLC4 | AIT-402 | sensor | mV | 275.7 | - |
| PLC5 | P-501 | pump | state | 1 | - |
| PLC5 | P-502 | pump | state | 1 | - |
| PLC5 | MV-501 | motorized_valve | state | 1 | - |
| PLC5 | MV-502 | motorized_valve | state | 1 | - |
| PLC5 | MV-503 | motorized_valve | state | 1 | - |
| PLC5 | MV-504 | motorized_valve | state | 1 | - |
| PLC5 | PSL-501 | pressure_switch | state | 1 | - |
| PLC5 | PSH-501 | pressure_switch | state | 1 | - |
| PLC5 | AIT-501 | sensor | pH | 6.89 | - |
| PLC5 | AIT-502 | sensor | mV | 204.2 | - |
| PLC5 | AIT-503 | sensor | uS/cm | 264.23 | H |
| PLC5 | AIT-504 | sensor | uS/cm | 14.27 | H |
| PLC5 | FIT-501 | sensor | m3/h | 0.0 | L |
| PLC5 | FIT-502 | sensor | m3/h | 0.0 | HH |
| PLC5 | FIT-503 | sensor | m3/h | 0.0 | HH |
| PLC5 | FIT-504 | sensor | m3/h | 0.0 | LL |
| PLC5 | PIT-501 | sensor | kPa | 2.64 | LL |
| PLC5 | PIT-502 | sensor | kPa | 0.0 | H |
| PLC5 | PIT-503 | sensor | kPa | 0.0 | - |
| PLC6 | P-601 | pump | state | 1 | - |
| PLC6 | P-602 | pump | state | 1 | - |
| PLC6 | P-603 | pump | state | 1 | - |
| PLC6 | LS-601 | level_switch | state | 1 | - |
| PLC6 | LS-602 | level_switch | state | 2 | - |
| PLC6 | LS-603 | level_switch | state | 2 | - |
| PLC6 | FIT-601 | sensor | m3/h | 0.0 | LL |

## 4. Controls
| Command | Effect | Rule |
|---|---|---|
| Start | Enable automatic control | Auto only selects the mode; Start runs it |
| Stop | Disable control, stop actuators | HTTP 503 = partial stop, show the failure |
| Auto / Manual | Select mode | |
| Reset | Stop equipment, clear IDS flag and FIT-502 latch | Does not reset tank volumes |
| SetActuator | Write one actuator (value 1 or 2) | Manual mode only; 400/409/422/503 shown |

## 5. Alarms
Backend values: Normal, LL, L, H, HH, Triggered. Limits come from
`specs/02_plc_register_map.json` (we do not invent limits).
Alarm state, data quality, `status` (Normal/Attack), `ids_alert` and
connection state are displayed separately.

### 5.1 Alarm limits (from master context section 6.3)
| Tag | Unit | LL | L | H | HH | Notes |
|---|---|---|---|---|---|---|
| LIT-101 | mm | 250 | 500 | 800 | 1200 | L opens MV-101, H closes MV-101 |
| LIT-301 | mm | 250 | 800 | 1000 | 1200 | L starts P-101 and opens MV-201, H stops P-101 and closes MV-201 |
| LIT-401 | mm | 250 | 800 | 1000 | 1200 | L starts P-301 and opens MV-302, H stops P-301 and closes MV-302 |
| FIT-101, 201, 301, 401, 601 | m3/h | 0.05 | 0.50 | 2.80 | 3.20 | Nominal 2.5 |
| FIT-501 | m3/h | 0.05 | 1.00 | 2.30 | 2.60 | Nominal 2.0 |
| FIT-502 | m3/h | 0.05 | 0.50 | 1.30 | 1.50 | Nominal 1.1, HH latch at start |
| FIT-503 | m3/h | 0.05 | 0.40 | 1.10 | 1.30 | Nominal 0.9 |
| FIT-504 | m3/h | 0.01 | 0.05 | 0.50 | 0.80 | Nominal 0.3 |
| AIT-201 | uS/cm | 100 | 150 | 500 | 800 | Conductivity |
| AIT-202 | pH | 6.00 | 6.50 | 7.10 | 8.50 | |
| AIT-203 | mV | 200 | 300 | 500 | 700 | ORP |
| DPIT-301 | kPa | 1.0 | 10 | 40 | 60 | H triggers UF backwash |
| AIT-401 | ppm | 0.01 | 0.05 | 1.00 | 2.00 | Hardness |
| AIT-402 | mV | 150 | 200 | 400 | 500 | ORP |
| AIT-501 | pH | 6.00 | 6.50 | 7.50 | 8.50 | |
| AIT-502 | mV | 100 | 150 | 300 | 400 | ORP |
| AIT-503 | uS/cm | 100 | 150 | 250 | 500 | RO feed conductivity |
| AIT-504 | uS/cm | 1.0 | 5.0 | 12 | 20 | RO permeate conductivity |
| PIT-501 | kPa | 10 | 50 | 900 | 1000 | |
| PIT-502 | kPa | 5 | 20 | 300 | 400 | |
| PIT-503 | kPa | 10 | 50 | 850 | 950 | |

Switch tags (LS-xxx, PSH, PSL, DPSH) have no numeric limits. They show
Normal or Triggered. Chemical tanks T-201, T-202, T-203 and T-402 have a
low alarm at 50 L (specs/03_physical_process_graph.yaml).

The dashboard displays the alarm string sent by the API. It does not
recompute alarms from these limits. The table is for documentation, gauge
scales and wireframes.

## 6. Quality display rules
Uninitialized, Good, Degraded, Unavailable, Stale each get a distinct style.
Never show a retained value as healthy after Stale or Unavailable.

## 7. Open questions
1. ~~ThingsBoard cannot read the API directly. Who builds the bridge (WebSocket
   to ThingsBoard telemetry) and the control proxy (POST /api/control)?~~
   **Answered:** Group 3 builds both in `scripts/bridge.py` (see decisions log).
2. The API has no CORS. Is a same-origin proxy acceptable?
3. Which tags are mandatory on the overview page?
4. FIT-501, FIT-503 and PIT-502 show a different alarm in the live API (LL) than the initial alarm in the master context (L, HH, H). Which is correct for the dashboard?
5. Many alarms are active while the plant is idle (for example FIT-502 HH, several LL flow alarms). Should the alarm page group or suppress them when the plant is stopped?

## 8. Decisions log
| Date | Decision | Agreed with |
|---|---|---|
| 2026-11-19 | Group 3 builds the bridge (`scripts/bridge.py`): it subscribes to `WS /ws/live` (1 Hz push), forwards all 68 tags incl. `quality`, `source`, `observed_at` to ThingsBoard over MQTT, and passes dashboard commands to `POST /api/control` (sent once, never retried). | Based on Group 1 handover (`docs/handovers/group-3-dashboard.md`) |

## 9. Handover checklist (Group 1 → Group 3)
Every point of Group 1's handover (`docs/handovers/group-3-dashboard.md` on `main`).
**Data** = delivered to ThingsBoard by the bridge. **UI** = must be built in the dashboard.

| # | Handover requirement | Data (bridge) | UI (dashboard) |
|---|---|---|---|
| 1 | Use only the Historian API (no direct database / PLC reads) | ✅ only `WS /ws/live` and `POST /api/control` | – |
| 2 | Render all 68 tags of PLC1-PLC6, with tag IDs, units and kinds from the register map | ✅ 68 devices; `kind`, `unit`, `plc`, `stage`, `dataset_column` attributes from Group 1's `specs/02_plc_register_map.json` (read directly from the simulation folder) | ☐ tag displays for all 68 tags |
| 3 | Subscribe to the 1 Hz WebSocket, reconnect, show a disconnected state | ✅ subscribes to `/ws/live`, reconnects every second, `connection` = Disconnected after a break or 5 s of silence | ☐ visible connection indicator |
| 4 | Show per-tag `quality`, `source`, `observed_at`, plus overall `quality` and `historian_error` | ✅ all sent as telemetry | ☐ shown per tag and plant-wide |
| 5 | Never show a retained value as healthy after a stale or failed poll | ✅ backend `Stale`/`Unavailable` passed through; on disconnect every tag → `Unavailable` | ☐ distinct style per quality (section 6) |
| 6 | Display alarms `LL`/`L`/`H`/`HH`/`Triggered` alongside communication health; alarm ≠ quality | ✅ `alarm` and `quality` are separate keys | ☐ alarm view |
| 7 | Offer Start, Stop, Auto, Manual, Reset (Auto selects, Start runs; fresh backend is stopped) | ✅ all forwarded | ☐ buttons + hint that Auto alone doesn't start the plant |
| 8 | `SetActuator` only in Manual mode, only for mapped actuators, values 1/2 | ✅ forwarded; `controllable` attribute marks actuators; backend enforces 400/409/422 | ☐ enable only if `plant_mode` = Manual and `controllable` = true |
| 9 | Report backend errors; acknowledgement is not fresh feedback | ✅ RPC reply with `http_status`, `detail`, `message`; `last_command_*` on `SWaT Plant` | ☐ show error; confirm effect from next live values |
| 10 | Reset stops equipment, clears IDS flag and `FIT-502` latch, does **not** reset tank volumes | – | ☐ explanation next to the Reset button |
| 11 | HTTP 503 on Stop/Reset = **partial** stop; never retry silently | ✅ `partial: true` + message, `last_command_result` = PARTIAL; commands sent once | ☐ show as failure, not as "stopped" |
| 12 | Keep `Normal`/`Attack` status, `ids_alert`, process alarms and communication quality visually distinct; no built-in IDS | ✅ separate keys on `SWaT Plant` | ☐ four separate indicators |
| 13 | Boundaries must remain visible: synthetic dataset (not a real iTrust capture), only PLC1 uses CIP, no CIP write, 65 addresses = aliases on 10 containers, Mininet untested, no chemistry/pressure dynamics | – | ☐ "About / limitations" panel |
| 14 | Validate disconnected, stale-data and failed-control UI states | ✅ disconnected tested (tutorial section 9) | ☐ check all three in the finished dashboard |

Known gap in the API: it does not report whether the plant is **started or stopped** (only `plant_mode`).
The dashboard can only show the last Start/Stop command (`last_command`) – not the real run state.
