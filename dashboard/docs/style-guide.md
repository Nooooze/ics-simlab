# Style guide – SWaT Operator dashboard

How the operator dashboard looks and behaves, and why. Everyone who changes the dashboard follows this guide.

| | |
|---|---|
| **Dashboard** | "SWaT Operator" (`dashboard/dashboards/swat-operator.json`) |
| **Version** | v0.1 – first implementation of wireframes v1 |
| **Based on** | `docs/wireframes/wireframes-v1.pdf` (team design) + work item WI-2 (based on Group 1's handover) |
| **Rule** | Where the wireframes and WI-2 differ, **WI-2 wins** (it follows Group 1's requirements). Everything else follows the wireframes. |
| **Standard** | ISA-101 "High-Performance HMI": calm grey screen, colour only when something is abnormal |

---

## 1. Layout

Every page has the same frame (wireframes p. 1–2):

```
┌──────────────────────── STATUS HEADER: 7 boxes ─────────────────────────┐
│ Mode │ Connection │ Data quality │ Alarms │ Security │ Last command │ Data age │
├──────────┬───────────────────────────────────────────────────────────────┤
│ MENU     │                                                               │
│ Overview │                  CONTENT OF THE PAGE                          │
│ P1 … P6  │                                                               │
│ ──────── │                                                               │
│ Controls │                                                               │
│ Trends   │                                                               │
│ Health   │                                                               │
│ Alarms   │                                                               │
│ About    │                                                               │
├──────────┴───────────────────────────────────────────────────────────────┤
│ ALARM: newest alarm entries … │ n active alarms                          │
└──────────────────────────────────────────────────────────────────────────┘
```

| Part | Grid position (24 columns) | Notes |
|------|----------------------------|-------|
| Status header | rows 0–1, full width | Same on every page |
| Menu | rows 2–17, columns 0–2 | Active page = darker grey |
| Content | rows 2–17, columns 3–23 | Different per page |
| Alarm line | rows 18–19, full width | Max. 4 entries + "+ n more" |

The dashboard fills the screen height automatically ("auto fill height"). Designed for 1600 × 900 and larger.

**Pages** (ThingsBoard "states"): `default` (Overview), `p1` … `p6`, `controls`, `trends`, `health`, `alarms`,
`about`, and the pop-up `tag_detail`.

**Flow direction:** the process always flows **left to right**: P1 → P6 on the overview, inlet → outlet in the
process pictures.

---

## 2. Colours

Grey is normal. Colour means "look here". Each colour has **one** meaning only.

| Use | Colour | Hex |
|-----|--------|-----|
| Page background | light grey | `#E5E5E5` |
| Boxes, panels | lighter grey | `#F2F2F2` |
| Process picture background | very light grey | `#F7F7F7` |
| Text, normal values | dark grey | `#333333` |
| Lines, borders, labels | blue-grey | `#4D5B6E` |
| Active menu item | darker grey, white text | `#8C96A3` |
| Pump / UV **running** | dark grey fill, white text | `#5F6B7A` |
| Pump **stopped**, valve, sensor | light grey box with border | `#F2F2F2` |
| **Alarm LL / HH** | red (text and frame) | `#C62828` |
| **Alarm L / H / switch Triggered** | amber (text and frame) | `#B26A00` (text), `#FFB300` (frame, header box) |
| **Data problem** (connection lost) | dark grey box, white text | `#5F6B7A` |
| **Data problem** (some tags not good) | grey box | `#D9D9D9` |
| **"?" quality badge** | grey badge, white text | `#8C96A3` |
| **Security** (Attack label / IDS alert) | blue box, white text | `#1565C0` |
| Command buttons | dark grey, white text | `#5F6B7A` |
| Disabled buttons | light grey, grey text | `#CFCFCF` |

Rules:
- **Alarm ≠ data quality ≠ security** (Group 1 rule): alarms use red/amber, data problems use grey + "?",
  security uses blue. They never share a colour.
- **No red/green for running/stopped.** In a control room red means danger. Running = dark fill + "RUN".
- **Never colour alone.** Every coloured state also has a symbol or a word (see 3).
- Amber/red **only** for alarms. Example: the connection box turns **dark grey** when the data stops, **not** red
  (WI-2 rule; the wireframes had suggested amber/red here).

---

## 3. Symbols and words

| Symbol / word | Meaning |
|---------------|---------|
| `▲▲ HH` (red) | High-high alarm |
| `▲ H` (amber) | High alarm |
| `▼ L` (amber) | Low alarm |
| `▼▼ LL` (red) | Low-low alarm |
| `▲ TRIGGERED` (amber) | Level/pressure switch triggered |
| `?` badge | Value **can't be trusted** (quality not Good) |
| `!` badge | Quality *Degraded* (partly read, protocol error) |
| `– – – no data` | No current value (quality *Unavailable*) |
| `init` | No value read yet (quality *Uninitialized*) |
| `RUN` / `STOP` | Pump or UV state |
| `OPEN` / `CLOSED` + `⧓` | Valve state (bow-tie = valve symbol) |
| rounded box | Pump / UV unit |
| box with fill bar | Tank; bar = level, dashed lines = L and H limit |
| *italic grey text* | Where the pipe comes from / goes to ("from P1", "to P3 (T-301)") |
| `→` | Flow direction |

---

## 4. Data quality display

Group 1 rule: *never show a retained value as healthy live data.*

| `quality` of a tag | How the value is shown |
|--------------------|------------------------|
| `Good` | Normal value |
| `Degraded` | Value + `!` |
| `Stale` | Value **struck through and grey** + `?` |
| `Unavailable` | `– – – no data` |
| `Uninitialized` | `init` |

Plant-wide (header): connection lost → **Connection** box dark grey "✕ NO LIVE DATA" / "✕ BRIDGE STOPPED";
some tags not good → **Data quality** box grey "? 65/68"; data older than 5 s → **Data age** box grey.

---

## 5. Numbers and units

| Unit | Decimals | Example |
|------|----------|---------|
| mm (levels) | 0 | `1012 mm` |
| m³/h (flows) | 2 | `2.50 m³/h` |
| kPa (pressures) | 1 | `2.6 kPa` |
| pH | 2 | `7.20 pH` |
| µS/cm | 0 | `264 µS/cm` |
| mV | 0 | `294 mV` |
| ppm | 2 | `0.85 ppm` |
| Pumps, valves, switches | text | `RUN`, `CLOSED`, `Normal` |

- Always show the unit. Tag names exactly as in Group 1's register map (`LIT-101`, never "Level 1").
- Times in local time (`11:39:01`). `observed_at` is stored in UTC and converted for display.

---

## 6. Fonts

ThingsBoard default font **Roboto**. Header values 20 px, header labels 11 px (capitals), menu 15 px, process
picture values 13 px, tables 14 px, pop-up 16–18 px.

---

## 7. Behaviour (interaction)

| Action | What happens |
|--------|--------------|
| Click a **menu item** | Opens that page |
| Click a **stage box** on the overview | Opens the stage page (P1 … P6) |
| Click a **device in the process picture** or a **row in the tag table** | Opens the **tag pop-up** |
| Overview | **No buttons** – nobody can send a command by accident |
| Any command button | 1. confirmation dialog → 2. sent **once** (never retried) → 3. answer shown immediately → 4. for pumps/valves: after 5 s the dashboard checks the live state: "Confirmed: P-101 is Running" or "No feedback" |
| Pump/valve ON/OFF in the pop-up | **Only active in Manual mode**. In Auto the buttons are grey and a click is refused with "Only possible in Manual mode" – nothing is sent |
| Sensors and switches | Pop-up without buttons ("can only be read") |
| Errors | Red message with the reason and HTTP status (e.g. 409 = not in Manual mode) |

"Accepted" only means the simulation **accepted** the command. The real effect is the next live value (WI-2 /
Group 1 rule).

---

## 8. Page contents (short)

| Page | Content |
|------|---------|
| **Overview** | 6 stage boxes P1 → P6 with key values, tank bars (`LIT-101`, `LIT-301`, `LIT-401`), alarm marker ("▲ 3 alarms", red if any LL/HH) and "? bad data" marker |
| **P1 … P6** | Process picture + table with **every** tag of the stage (6 / 15 / 11 / 10 / 19 / 7 = 68). Columns: Tag · Value · Unit · State · Alarm · Quality · Source · Observed at |
| **Tag pop-up** | Tag · kind · PLC, value/state, quality, source, observed time, alarm, limits LL/L/H/HH (from Group 1's `specs/03_physical_process_graph.yaml`), 1-hour trend (step line), actions |
| **Controls** | START (Auto), STOP, AUTO, MANUAL, RESET + explanations + last command |
| **Trends** | Tank levels (LIT), flows (FIT), RO pressures (PIT), time range from the dashboard time window |
| **Health** | Per PLC: tags good / not good, protocol, oldest observation · connection, overall quality, historian error · security labels |
| **Alarms** | Placeholder for WI-4: list of all tags not Normal |
| **About** | Limitations of the simulation (Group 1 handover) + version |

---

## 9. Differences to the wireframes (and why)

| Wireframes | Dashboard v0.1 | Reason |
|------------|----------------|--------|
| P1: `FIT-101` after the pumps | `FIT-101` at the inlet, `FIT-201` after the pumps | Group 1 spec: `FIT-101` measures the raw-water inflow, `FIT-201` the flow T-101 → P2 |
| Connection box amber/red when not live | Dark grey "✕ NO LIVE DATA" | WI-2: alarm colours only for alarms |
| Header "Alarms: 7" vs. bottom "2 active alarms" | Both count the same: tags whose alarm is not Normal | One meaning per number |
| ON/OFF always active | Greyed out outside Manual mode, confirmation dialog, feedback check | WI-2 / Group 1: SetActuator only in Manual, report errors, OK is not proof |
| Only P1 drawn | P2–P6 drawn in the same style from Group 1's process spec | "P2–P6 has the same layout" (wireframes p. 8) |

---

## 10. Open points

- **Alarm priorities, acknowledgement, alarm colours per priority** → WI-4. Today the header shows 22 "alarms"
  while the plant is idle (standing alarms) – WI-4 must solve this.
- `MV-303` / `MV-304`: role not described in Group 1's spec → shown as "role not in Group 1 spec". Ask Group 1.
- Trends → Flows: 10 flow meters make the legend crowded.
- The ThingsBoard toolbar button ("…") sits on top of the "Data age" box.

---

## 11. Changing the design

1. Change it in ThingsBoard (Edit mode – pencil icon), keep this guide's colours and rules, **Save**.
2. `python scripts/tbconfig.py export --only "SWaT Operator"` → commit `dashboards/swat-operator.json`.
3. If you change a rule (colour, symbol, layout), update this file in the same commit.
4. Only **one** person edits the dashboard at a time – Git can't merge dashboard files.
