# Dashboard – First Steps Guide

> **Hands-on guide** for everyone who wants to start, use and test the operator dashboard: Group 3 teammates and
> Group 2 (cybersecurity). It shows how the simulation, the bridge, ThingsBoard and the dashboard work together.
> The real project documentation is the main `README.md`; the dashboard rules are in `docs/style-guide.md` and
> `docs/access-concept.md`.

Time needed: about 45–60 minutes for everything. Do the sections **in order** – each one builds on the one before.

---

## Contents

**Part A – Start the system**
0. [The idea in one picture](#0-the-idea-in-one-picture)
1. [Before you start (one-time setup)](#1-before-you-start-one-time-setup)
2. [Start ThingsBoard](#2-start-thingsboard)
3. [Start the simulation (with fresh tanks)](#3-start-the-simulation-with-fresh-tanks)
4. [Start the bridge](#4-start-the-bridge)

**Part B – Use the operator dashboard**
5. [Open the dashboard](#5-open-the-dashboard)
6. [The screen explained](#6-the-screen-explained)
7. [The pages explained](#7-the-pages-explained)
8. [5-minute check: does everything work?](#8-5-minute-check-does-everything-work)
9. [Make the plant pump – with the dashboard](#9-make-the-plant-pump--with-the-dashboard)
10. [What happens when you press a button](#10-what-happens-when-you-press-a-button)
11. [Test failures – what the dashboard shows](#11-test-failures--what-the-dashboard-shows)
12. [Reading the dashboard during an experiment (for Group 2)](#12-reading-the-dashboard-during-an-experiment-for-group-2)
13. [Changing things: plant, dashboard, data](#13-changing-things-plant-dashboard-data)

**Part C – Behind the scenes**
14. [The raw data in ThingsBoard](#14-the-raw-data-in-thingsboard)
15. [Watch the live stream](#15-watch-the-live-stream)
16. [Commands without the dashboard (terminal)](#16-commands-without-the-dashboard-terminal)
17. [Test export and import](#17-test-export-and-import)

**Part D – Finish**
18. [Shut everything down](#18-shut-everything-down)
19. [Checklist](#19-checklist)
20. [Problems we ran into (and why)](#20-problems-we-ran-into-and-why)

---

# Part A – Start the system

## 0. The idea in one picture

```
Simulation (Group 1)  ── live stream, every second ──▶  bridge.py  ──▶  ThingsBoard  ──▶  "SWaT Operator" dashboard
the virtual water plant ◀──────── commands ──────────             ◀──               ◀──  buttons in the dashboard
```

| Program | What it is | Where it runs |
|---------|------------|---------------|
| **Simulation** | The virtual water treatment plant SWaT (Group 1): 6 process stages, 68 sensors/pumps/valves | Docker, folder `~/src/simulation` |
| **Bridge** | Small Python program that carries the data to ThingsBoard and the commands back | Your terminal, `scripts/bridge.py` |
| **ThingsBoard** | Our dashboard platform | Docker, folder `dashboard/` |
| **Dashboard "SWaT Operator"** | The operator screen inside ThingsBoard | Browser, http://localhost:8080 |

**You need two Ubuntu terminals.** Open Windows Terminal → *Ubuntu*, then click the **˅** next to the tab →
*Ubuntu* again.

| | What it's for |
|---|---|
| **Terminal 1** | Your "work" terminal: you type all commands here |
| **Terminal 2** | Only for the bridge. It runs the whole time and prints log lines – don't type anything else there |

In the commands below, `<project-folder>` is the folder you cloned the repository into (e.g. `~/src/Gitlab`).

---

## 1. Before you start (one-time setup)

Skip what you have done before.

**a) ThingsBoard is installed and the accounts exist** – main `README.md`, section 2 ("First start of the project").

**b) Put the simulation (branch `main`) into its own folder and build it:**

```bash
cd ~/src/<project-folder>
git worktree add --detach ../simulation origin/main
cd ../simulation
docker compose build historian      # builds the image once – takes a few minutes
docker compose up -d
```

> ⚠️ Don't use `docker compose up --build -d` here – all 10 services build the same image at once and fail with
> `image ... already exists`.

**c) Install the Python packages for the bridge** (again whenever `scripts/requirements.txt` changes):

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
pip install -r scripts/requirements.txt
```

**d) Load the dashboard into your ThingsBoard** (once, and again after every `git pull` that changed it):

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
python scripts/tbconfig.py import
```

✅ Output contains `SWaT Operator` (`+ created` the first time, `~ updated` later).

---

## 2. Start ThingsBoard

**Terminal 1:**

```bash
cd ~/src/<project-folder>/dashboard
docker compose up -d
docker compose ps
```

✅ **Expected:** `dashboard-postgres-1` and `dashboard-thingsboard-ce-1`, both `Up`. After 1–2 minutes
http://localhost:8080 shows the login page.

---

## 3. Start the simulation (with fresh tanks)

**Terminal 1:**

```bash
cd ~/src/simulation
docker compose up -d
docker compose ps
```

✅ **Expected:** 10 containers (`plc1`–`plc7`, `scada_hmi`, `historian`, `attacker`), all `Up`.

### Important: the tanks remember their water level

The simulation **saves the tank levels**, even when you stop Docker or restart the computer. If you pumped water last
time, the tanks are still as empty or full as you left them – and then nothing can move anymore (section 9).
**Before every trial, start with fresh tanks:**

```bash
cd ~/src/simulation
docker compose down -v      # -v deletes ONLY the simulation's saved state (tank levels, mode)
docker compose up -d
```

✅ After about 10–20 seconds: `LIT-101` = **520 mm**, `LIT-301` = **1012 mm** (the start values). You can check it
later on the dashboard (overview, boxes P1 and P3).

> `down -v` only resets the simulation. ThingsBoard, its accounts and the dashboard are **not** touched.
>
> The **RESET button** on the dashboard does **not** do this – it only stops the equipment. Only `down -v` puts the
> water back to the start values.

---

## 4. Start the bridge

**Terminal 2:**

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
python scripts/bridge.py
```

✅ **Expected:**

```
23:10:01  Register map: 68 tags from /home/<you>/src/simulation/specs/02_plc_register_map.json
23:10:01  Simulation: ws://127.0.0.1:8000/ws/live (commands: http://127.0.0.1:8000/api/control)   ThingsBoard: http://localhost:8080 (MQTT port 1883)
23:10:01  Receiving live data from the simulation at ws://127.0.0.1:8000/ws/live
23:10:01  Connected to ThingsBoard MQTT at localhost:1883
```

| Line | Meaning |
|------|---------|
| `Register map: 68 tags` | The bridge read Group 1's list of all tags (which tag is a pump, valve, sensor …) |
| `Receiving live data` | The connection to the simulation works |
| `Connected to ThingsBoard MQTT` | The connection to ThingsBoard works |

Every minute: `Running: 69 devices, ... device updates sent in the last minute` (about 4,000 = 69 devices × 60 s).
Every command from the dashboard appears here too: `Command {...} -> OK 200`.

⚠️ **Keep this terminal open.** Closing it stops the data and the buttons. `Ctrl+C` stops the bridge.

---

# Part B – Use the operator dashboard

## 5. Open the dashboard

1. Browser → http://localhost:8080
2. Log in as **`tenant-admin@simlab.local`** (password: `TB_TENANT_ADMIN_PASSWORD` in your `.env`).
3. Menu on the left: **Dashboards** → click **SWaT Operator**.

> Use the **tenant admin** for now. The `operator` account exists but **sees no data yet** – the devices are not
> assigned to it. Details and the fix: `docs/access-concept.md`, section 4.
>
> Tip: the **fullscreen** button (top right, ⛶) hides ThingsBoard's own menu – better for demos.

---

## 6. The screen explained

Every page has the same frame:

```
┌──────────────────────────── STATUS HEADER: 7 boxes ────────────────────────────┐
│ Mode │ Connection │ Data quality │ Alarms │ Security │ Last command │ Data age │
├──────────┬──────────────────────────────────────────────────────────────────────┤
│ MENU     │                                                                      │
│ Overview │                       CONTENT OF THE PAGE                            │
│ P1 … P6  │                                                                      │
│ Controls │                                                                      │
│ Trends … │                                                                      │
├──────────┴──────────────────────────────────────────────────────────────────────┤
│ ALARM LINE: the newest alarms │ n active alarms                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### The 7 header boxes – the "5-second check"

| Box | Normal | When something is wrong |
|-----|--------|-------------------------|
| **Mode** | `AUTO` or `MANUAL` | – (only information) |
| **Connection** | `LIVE` | **dark grey** `✕ NO LIVE DATA` or `✕ BRIDGE STOPPED` – the values are frozen |
| **Data quality** | `68/68 good` | **grey** `? 57/68` – some values can't be trusted |
| **Alarms** | `0` | **amber** `▲ 22` – number of tags reporting an alarm |
| **Security** | `normal` | **blue** `⚠ ATTACK label` / `⚠ IDS ALERT` – a label of the simulation, **not** a detection |
| **Last command** | e.g. `Manual OK` + time | thick frame + `✕ FAILED` / `✕ PARTIAL` |
| **Data age** | `1 s` | grey and growing – no fresh data |

> ⚠️ Right now **about 22 alarms are always active**, even when the plant is idle (e.g. flows are 0 because the
> pumps are off). That's how the simulation reports it – handling these "standing alarms" is work item WI-4.

### Colours and symbols (full list: `docs/style-guide.md`)

| You see | Meaning |
|---------|---------|
| grey | normal |
| **red** `▲▲ HH` / `▼▼ LL` | alarm: high-high / low-low |
| **amber** `▲ H` / `▼ L` / `▲ TRIGGERED` | alarm: high / low / switch triggered |
| grey badge `?` | the value **can't be trusted** (quality not Good) |
| `– – – no data` | no current value |
| struck-through grey value | old value (stale) |
| **blue** | security label |
| dark grey rounded box `RUN` | pump running |
| `⧓ OPEN` / `⧓ CLOSED` | valve |

---

## 7. The pages explained

Use the **menu on the left** to switch pages.

| Page | What you see | Use it to … |
|------|--------------|-------------|
| **Overview** | The 6 stages P1 → P6 as boxes, left to right like the water flows. Key values, tank fill bars (`LIT-101`, `LIT-301`, `LIT-401`), "▲ n alarms" and "? bad data" markers | see in 5 seconds **whether** and **where** something is wrong. Click a box → its stage page |
| **P1 Raw** … **P6 Product** | Top: **process picture** of the stage (tanks, pumps, valves, sensors, arrows = flow). Bottom: **table with every tag** of the stage: value, unit, state, alarm, quality, source (CIP/Modbus), observed at | see **what exactly** happens in a stage. Click any device or table row → **tag pop-up** |
| **Tag pop-up** | Name · kind · PLC, value/state, quality, source, observed time, alarm, **limits** LL/L/H/HH (from Group 1's spec), **1-hour trend**, and **ON/OFF** (pumps, UV) or **OPEN/CLOSE** (valves) | see **why** – one device in detail, and switch pumps/valves |
| **Controls** | Buttons START (Auto), STOP, AUTO, MANUAL, RESET + explanations + the last command with its result | change the plant **mode** |
| **Trends** | 3 charts: tank levels (LIT), flows (FIT), RO pressures (PIT). Time range: clock icon at the top of the dashboard | see how values **developed** over time |
| **Health** | Per PLC: how many tags are good / not good, protocol, oldest reading · connection, historian error · security labels | check whether the **data** can be trusted |
| **Alarms** | Placeholder (real alarm system = WI-4): list of every tag that is not Normal | see all current alarms at once |
| **About** | What the simulation does **not** do (synthetic data, no CIP write, …) + version | know the limits before you draw conclusions |

**The 6 stages in one sentence each:**

| Stage | What happens | Tags |
|-------|--------------|------|
| P1 Raw water | Tank T-101 is filled (`MV-101`) and pumped on (`P-101`/`P-102`) | 6 |
| P2 Chemical dosing | Chemicals are dosed into the water on its way to T-301 (`MV-201`) | 15 |
| P3 Ultrafiltration | Tank T-301, pumps `P-301`/`P-302`, membrane filter | 11 |
| P4 Dechlorination | Tank T-401, UV unit `UV-401` | 10 |
| P5 Reverse osmosis | High-pressure pumps, clean water (permeate) and concentrate | 19 |
| P6 Backwash / product | Product tank, backwash, cleaning | 7 |

---

## 8. 5-minute check: does everything work?

Do this every time before you work with the dashboard.

| # | Check | ✅ Expected |
|---|-------|------------|
| 1 | Header **Connection** | `LIVE` |
| 2 | Header **Data quality** | `68/68 good` |
| 3 | Header **Data age** | `1 s` (stays at 1–2 s) |
| 4 | **Overview**: 6 boxes with values (not "no data") | `LIT-101` ≈ 520 mm, `LIT-301` ≈ 1012 mm after a fresh start |
| 5 | Click **P1 … P6** one after the other: number of rows in the table | 6 · 15 · 11 · 10 · 19 · 7 (= 68). Scroll the table on P2 and P5 |
| 6 | P1: click **`P-101`** in the picture | Pop-up: `P-101 · pump · PLC1`, state `STOP`, a trend. ON/OFF grey (plant in Auto) |
| 7 | P1: click the table row **`LIT-101`** | Pop-up with limits **LL 250 · L 500 · H 800 · HH 1200**, a level trend, no buttons (sensor) |
| 8 | **Trends**, **Health**, **Alarms**, **About** open | Charts / tables show values |
| 9 | **Terminal 2** | No error messages, every minute a `Running: 69 devices` line |

---

## 9. Make the plant pump – with the dashboard

We pump water from tank **T-101** (stage P1) into tank **T-301** (stage P3):

```
  T-101  (LIT-101)  ── pump P-101 ──▶ chemical dosing (P2) ── valve MV-201 ──▶  T-301  (LIT-301)
  level goes DOWN                                                               level goes UP
```

### Why nothing moves by itself

In **Auto** the automatic control only acts when a tank level crosses a limit:

| Rule (interlock) | What happens |
|------------------|--------------|
| `LIT-101` ≤ 500 mm | open inlet valve `MV-101` (T-101 fills) |
| `LIT-101` ≥ 800 mm | close `MV-101` |
| `LIT-301` ≤ 800 mm | start `P-101` + open `MV-201` |
| `LIT-301` ≥ 1000 mm | stop `P-101` + close `MV-201` |

After a fresh start `LIT-301` = 1012 mm (above 1000) – so Auto has nothing to do. That's why we switch to **Manual**
and do it ourselves.

### Step by step

| Step | Where | Click | ✅ You see |
|------|-------|-------|-----------|
| 1 | **Controls** | **MANUAL** → dialog → **OK** | green "Accepted: Manual" · header Mode = `MANUAL` |
| 2 | **P1 Raw** | click pump **`P-101`** → pop-up → **ON** → **OK** | "Accepted – waiting for feedback" → after ~5 s **"Confirmed: P-101 is Running"**. Close the pop-up |
| 3 | **P2 Dosing** | click valve **`MV-201`** (top row, right) → **OPEN** → **OK** | **"Confirmed: MV-201 is Open"** |
| 4 | **Overview** | – | P1 bar `LIT-101` goes **down**, P3 bar `LIT-301` goes **up**, ~0.5 mm per second |
| 5 | **Trends** | – | "Tank levels": one line falls (`LIT-101`), one rises (`LIT-301`). Hover over a line to see its name |
| 6 | **P1**, click `LIT-101` | – | the pop-up trend shows the falling level; `FIT-201` on P1 shows the flow ≈ 2.5 m³/h |

Both are needed: **`P-101` alone moves nothing** (valve `MV-201` closed), and `MV-201` alone moves nothing either.

### What happens when (from the fresh start values)

| After about | `LIT-101` (T-101) | `LIT-301` (T-301) |
|-------------|-------------------|-------------------|
| start | 520 mm | 1012 mm (alarm H) |
| 1 minute | ~490 mm → alarm **L** | ~1040 mm |
| 6 minutes | ~340 mm | ~1200 mm → alarm **HH** (red) |
| 9 minutes | ~250 mm → alarm **LL** (red) | ~1290 mm |
| **11 minutes** | ~180 mm | **1360 mm = T-301 FULL** → no more flow, **all lines go flat** |

### Stop in time (after about 10 minutes)

| Step | Where | Click |
|------|-------|-------|
| 7 | **P1** → `P-101` | **OFF** → OK → "Confirmed: P-101 is Stopped" |
| 8 | **P2** → `MV-201` | **CLOSE** → OK |

### Optional: watch the automatic control fix it

| Step | Where | Click | ✅ You see |
|------|-------|-------|-----------|
| 9 | **Controls** | **START (Auto)** → OK | Mode `AUTO`. Because `LIT-101` is now below 500 mm, the control **opens `MV-101` by itself** (P1 picture: `MV-101` OPEN, `FIT-101` ≈ 2.5 m³/h) and T-101 fills up again until 800 mm |

### Do it again

Fresh tanks: section 3 (`docker compose down -v` + `up -d` in Terminal 1), wait until the header shows `LIVE`, then
start again at step 1. The charts keep the old line; it continues from the start values.

---

## 10. What happens when you press a button

Every button follows the same rules (Group 1 handover):

1. **Confirmation dialog** – "Really …?" → *OK* sends, *Cancel* does nothing.
2. Sent **once** – the dashboard never repeats a command by itself.
3. The **answer is shown immediately** (green = accepted, red = refused + reason).
4. For pumps and valves: after 5 s the dashboard **checks the live value** – "Confirmed: … is Running" or
   "No feedback: … is still Stopped after 5 s".
5. The header box **Last command** shows the result to everyone.

"Accepted" only means the simulation **accepted** the command – the next live values show the real effect.

| Message | Meaning | What to do |
|---------|---------|------------|
| ON/OFF buttons are **grey** | Plant is in **Auto** | Controls → MANUAL first |
| "Only possible in Manual mode (current mode: Auto)" | Same – nothing was sent | Controls → MANUAL |
| "FAILED: … (HTTP 409)" | Simulation refused: not in Manual mode | Controls → MANUAL |
| "FAILED: … (HTTP 400)" | The tag is not a pump/valve | – |
| "FAILED: … (HTTP 422)" | Invalid command | – |
| "FAILED: … (HTTP 503)" / Last command `PARTIAL` | A PLC didn't answer. For STOP/RESET: the plant is **not completely** stopped | Check Health; don't assume "stopped" |
| "No feedback: … after 5 s" | Command accepted, but the value didn't change | Check Health / the PLC |
| "Command not delivered" | ThingsBoard couldn't reach the bridge | Is Terminal 2 running? |

**The 5 plant buttons (Controls page):**

| Button | Effect |
|--------|--------|
| **START (Auto)** | Switches the automatic control **on** (mode Auto) |
| **STOP** | Automatic control off, **all** pumps and valves stopped/closed |
| **AUTO** | Selects Auto mode – but does **not** start the plant |
| **MANUAL** | Selects Manual mode – automatic control off, you switch pumps/valves yourself |
| **RESET** | Stops all equipment, clears the IDS flag and the FIT-502 latch – does **not** empty the tanks |

---

## 11. Test failures – what the dashboard shows

Group 1's rule: the dashboard must **never** show an old number as if it was live. Test it:

| Test | Terminal 1 (in `~/src/simulation`) | ✅ Dashboard shows | Undo |
|------|-------------------------------------|-------------------|------|
| **Simulation down** | `docker compose stop historian` | within 5 s: Connection **✕ NO LIVE DATA**, Data quality **? 0/68**, every value **– – – no data**, every stage box **? bad data** · Terminal 2: `Simulation stream not available …` | `docker compose start historian` → `LIVE` again |
| **One PLC not answering** | `docker compose pause plc3` | after ~5 s: **only P3** values "no data" / "? Unavailable", Data quality **? 57/68**, Connection stays `LIVE` | `docker compose unpause plc3` |
| **Bridge stopped** | `Ctrl+C` in Terminal 2 | Connection **✕ BRIDGE STOPPED** | start the bridge again (section 4) |

⚠️ After restarting the historian the plant mode may be reset – check the header and use Controls if needed.

> The alarm text (e.g. `▼▼ LL`) of a tag stays visible during a failure – it's the **last reported** alarm. The value
> itself is shown as "no data", so nobody mistakes it for live data.

---

## 12. Reading the dashboard during an experiment (for Group 2)

The dashboard is the **observation screen** – what a real operator would see during your experiment. It is not the
target of an experiment. The full handover (accounts, rules, recording template) is work item WI-3.

| On the dashboard | What it tells you |
|------------------|-------------------|
| **Value** | What the Historian **reports** – a network observation of the HMI, **not necessarily the physical truth** |
| **Quality `Good`** | The reading worked and is recent – it does **not** mean the value is true |
| **Observed at** (pop-up, tables) | When the value was really read – use it for your timelines (local time; stored as UTC) |
| **Alarm line / alarm markers** | Which limits the plant reports as crossed, and when |
| **"? bad data" / "NO LIVE DATA"** | Readings fail or the data path is broken – e.g. under heavy load |
| **Security box** | The simulation's own labels (`status`, `ids_alert`) – not a detection |
| **Last command** | Every command sent from the dashboard – so you can tell an operator action from an experiment effect |
| **Trends**, pop-up trend | The course of a value before, during and after a run (time range: clock icon) |

**Before a run:** fresh tanks (section 3), 5-minute check (section 8), note the start time.
**During a run:** watch Overview → stage page → pop-up; note **when** you first see something.
**After a run:** screenshots of header + overview + the affected stage, trend; back to a clean state (section 3).

> Look out especially for values that change suspiciously **while quality stays Good and no alarm fires** – that is
> what an operator alone can't see.
>
> Rules for the lab (summary, details in WI-3): only on your own computers in the isolated lab; ThingsBoard, the
> bridge and the host are **not** targets; announce start and end of every run; no changes to the shared
> `docker-compose.yml` or network.

---

## 13. Changing things: plant, dashboard, data

| You want to … | How |
|---------------|-----|
| **change the plant** (start, stop, pumps, valves) | Dashboard: **Controls** page and the **tag pop-ups** (section 9). Or the terminal (section 16) |
| **get other values** (e.g. a fuller tank) | Values come **only** from the simulation – you can't type them into the dashboard. Change the process instead (pump, valve, Auto) or start fresh (section 3) |
| **change the dashboard** (move a widget, change a text) | Below |

**Changing the dashboard itself:**

1. Open **SWaT Operator** → round **•••** button (top right, on the "Data age" box) → **pencil icon** (edit mode) →
   change the widget → **Save** (✓). Without *Save* the change is lost.
2. Follow `docs/style-guide.md` (colours, symbols, layout).
3. Save to Git:
   ```bash
   cd ~/src/<project-folder>/dashboard
   source .venv/bin/activate
   python scripts/tbconfig.py export --only "SWaT Operator"
   git add dashboards/swat-operator.json
   git commit -m "Dashboard: <what you changed>"
   ```
4. Rules: only **one person** edits the dashboard at a time (Git can't merge dashboard files) · **never rename or
   delete devices** (`LIT-101`, …) – the bridge creates them and the widgets need their names · export **before**
   `git pull` / `import`, otherwise your changes are overwritten.

---

# Part C – Behind the scenes

## 14. The raw data in ThingsBoard

The dashboard only *displays* data. You can see the raw data directly:

1. ThingsBoard menu: **Entities → Devices** → 70 devices: 68 tags (`LIT-101`, `P-101`, …), `SWaT Plant` (plant-wide
   values) and `SWaT Bridge` (the bridge itself – don't delete it).
2. Click **`LIT-101`** → tab **Latest telemetry**: `value`, `state`, `alarm`, `quality`, `source`, `observed_at`.
3. Tab **Attributes**: `plc` = PLC1, `stage` = P1, `kind` = sensor, `unit` = mm, `controllable` = false.
4. **`SWaT Plant`** → Latest telemetry: `plant_mode`, `status`, `connection`, `active_alarms`, `tags_not_good`,
   `last_command`, …

| Key | Meaning |
|-----|---------|
| `value` | The number (level in mm, flow in m³/h, or `1`/`2` for pumps and valves: 1 = stop/close, 2 = run/open) |
| `state` | Text version: `Numeric`, `Running`/`Stopped`, `Open`/`Closed`, `Normal`/`Triggered` |
| `alarm` | `Normal`, `LL`, `L`, `H`, `HH` or `Triggered` |
| `quality` | `Good`, `Stale`, `Degraded`, `Unavailable`, `Uninitialized` – can the value be trusted? |
| `source` | `CIP` or `Modbus` – the industrial protocol the value was read with |
| `observed_at` | When the value was really read from the PLC (UTC) |

---

## 15. Watch the live stream

### Live stream vs. `GET /api/state`

| | `GET /api/state` | Live stream `/ws/live` |
|---|---|---|
| How it works | **You ask**, you get **one** answer | You connect **once**, the simulation **sends** a new state **every second** |
| Like … | calling someone each time to ask "what's the level now?" | a phone call that stays open while they keep telling you |
| Who uses it | you, for a quick look | **our bridge** (Group 1's handover asks for this) |

| How often | |
|-----------|---|
| Simulation sends a new state | **every 1 second** |
| Bridge passes it on to ThingsBoard | **immediately** |
| Bridge sends all values again, even unchanged ones | every **60 seconds** |
| A value counts as `Stale` | after **3 seconds** without a new reading |
| Bridge shows **Disconnected** | after **5 seconds** without any message |

**See it yourself – choose one:**

**a) On the dashboard:** header box **Data age** stays at `1 s`; in any pop-up, *Observed* changes every second.

**b) In Terminal 1:**

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
python -c '
import json
from websockets.sync.client import connect
with connect("ws://127.0.0.1:8000/ws/live") as ws:
    for msg in ws:
        s = json.loads(msg); t = s["plcs"]["PLC1"]["LIT-101"]
        print(s["timestamp"], "LIT-101 =", round(t["value"], 1), "mm", t["quality"])
'
```

✅ A new line every second. `Ctrl+C` stops it.

**c) In the browser:** open http://127.0.0.1:8000/docs → **F12** → tab **Console** → paste and press Enter:

```js
ws = new WebSocket("ws://127.0.0.1:8000/ws/live");
ws.onmessage = e => {
  const s = JSON.parse(e.data), t = s.plcs.PLC1["LIT-101"];
  console.log(s.timestamp, "LIT-101 =", t.value.toFixed(1), "mm", t.quality);
};
```

✅ A new line every second. Stop: `ws.close()`. (If Chrome says "allow pasting": type `allow pasting`, Enter, paste
again.) Raw messages: tab **Network** → filter **WS** → `live` → **Messages** (open the tab before pasting).

**Compare with `GET`:** http://127.0.0.1:8000/docs → `GET /api/state` → *Try it out* → *Execute* → **one** snapshot.

---

## 16. Commands without the dashboard (terminal)

The dashboard buttons do exactly this. Useful to understand the chain, or when the dashboard isn't available.

**a) Directly to the simulation** (bypasses ThingsBoard and the bridge) – Terminal 1:

```bash
api() { curl -s -X POST http://127.0.0.1:8000/api/control -H 'Content-Type: application/json' -d "$1"; echo; }

api '{"command":"Manual"}'
api '{"command":"SetActuator","tag_id":"P-101","value":2}'    # 2 = run/open
api '{"command":"SetActuator","tag_id":"MV-201","value":2}'
api '{"command":"SetActuator","tag_id":"P-101","value":1}'    # 1 = stop/close
```

✅ Every answer contains `"ok":true`.

**b) Through ThingsBoard and the bridge** (exactly like a dashboard button):

1. *Entities → Devices* → `SWaT Plant` → **Copy device Id**.
2. Terminal 1 (replace `YOUR_PASSWORD` and `YOUR_DEVICE_ID`):

```bash
PW='YOUR_PASSWORD'
DEVICE='YOUR_DEVICE_ID'
TOKEN=$(curl -s -X POST http://localhost:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"tenant-admin@simlab.local\",\"password\":\"$PW\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
send() {
  curl -s -X POST "http://localhost:8080/api/rpc/twoway/$DEVICE" \
    -H "X-Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -d "{\"method\":\"control\",\"params\":$1}"; echo
}
send '{"command":"Auto"}'
send '{"command":"SetActuator","tag_id":"MV-101","value":2}'
```

✅ Second answer: `"ok":false`, `"http_status":409`, `"message":"Pumps and valves can only be set in Manual mode."` –
the plant protects itself. The token expires after about 2.5 hours – then log in again.

| Command | Params |
|---------|--------|
| Start (automatic) | `{"command":"Start","plant_mode":"Auto"}` |
| Stop | `{"command":"Stop"}` |
| Manual / Auto | `{"command":"Manual"}` / `{"command":"Auto"}` |
| Reset | `{"command":"Reset"}` |
| Pump/valve (Manual only) | `{"command":"SetActuator","tag_id":"P-101","value":2}` |

---

## 17. Test export and import

Dashboards live inside ThingsBoard's database. `export` copies them into the repository, `import` loads them back.
Test it with a **practice copy**, so the real dashboard is never at risk:

1. ThingsBoard → **Dashboards** → **+** → *Create new dashboard* → title `Bridge Test` → *Add*. (An empty dashboard is
   enough. If you already have a `Bridge Test` dashboard from earlier, use that.)
2. Terminal 1:
   ```bash
   cd ~/src/<project-folder>/dashboard && source .venv/bin/activate
   python scripts/tbconfig.py export --only "Bridge Test"      # ThingsBoard → dashboards/bridge-test.json
   ```
3. Browser: delete `Bridge Test` (trash icon).
4. ```bash
   python scripts/tbconfig.py import --only "Bridge Test"      # file → ThingsBoard
   ```
   ✅ `+ created Bridge Test (bridge-test.json)` – the dashboard is back and shows live data.
5. Clean up: delete `Bridge Test` in ThingsBoard and `rm dashboards/bridge-test.json` (practice only – don't commit it).

---

# Part D – Finish

## 18. Shut everything down

| What | How |
|------|-----|
| Plant (optional) | Dashboard → Controls → **STOP** |
| Bridge | `Ctrl+C` in Terminal 2 |
| Simulation | `cd ~/src/simulation && docker compose stop` |
| ThingsBoard | `cd ~/src/<project-folder>/dashboard && docker compose stop` |

`stop` keeps all data – **including the tank levels**. Next time: `docker compose up -d`, and for fresh tanks
`docker compose down -v` first (section 3).

---

## 19. Checklist

| ✓ | Test |
|---|------|
| ☐ | Fresh start: `LIT-101` = 520 mm, `LIT-301` = 1012 mm |
| ☐ | Bridge prints "Register map: 68 tags", "Receiving live data", "Connected to ThingsBoard" |
| ☐ | Dashboard "SWaT Operator" opens; header `LIVE`, `68/68 good`, `1 s` |
| ☐ | All 6 stage pages: 6 · 15 · 11 · 10 · 19 · 7 table rows |
| ☐ | Pop-up opens from the picture **and** from a table row |
| ☐ | ON/OFF grey in Auto; "Only possible in Manual mode" when clicked |
| ☐ | Controls → MANUAL → `P-101` ON + `MV-201` OPEN → "Confirmed …" |
| ☐ | Overview / Trends: `LIT-101` falls, `LIT-301` rises |
| ☐ | Pump stopped **before** T-301 is full |
| ☐ | Historian stopped → "NO LIVE DATA", values "no data"; started → `LIVE` |
| ☐ | PLC3 paused → only P3 marked; unpaused → normal |
| ☐ | Live stream seen (dashboard, terminal or browser) |
| ☐ | Export → delete → import of a practice dashboard works |

---

## 20. Problems we ran into (and why)

| Problem | Reason | Solution |
|---------|--------|----------|
| **Pump is running, but nothing moves** | Valve `MV-201` closed, or tank **T-301 full** (1360 mm) | Open `MV-201` (P2 page); if full: stop the pump, start fresh (section 3) |
| **The next day the tanks are still empty/full** | The simulation saves the tank levels | Start fresh before every trial (section 3) |
| ON/OFF buttons are grey | Plant is in Auto | Controls → MANUAL |
| "Only possible in Manual mode" | Same | Controls → MANUAL |
| "No feedback … after 5 s" | Accepted, but the live value didn't change | Health page – is the PLC answering? Is the bridge running? |
| Dashboard "SWaT Operator" missing | Not imported into your ThingsBoard yet | `python scripts/tbconfig.py import` (section 1d) |
| Logged in as `operator` → empty dashboard | Devices are not assigned to the customer | Use `tenant-admin` for now; fix: `docs/access-concept.md` section 4 |
| Header shows ~22 alarms although nothing happens | Standing alarms of the idle plant (e.g. flows = 0) | Known – solved in WI-4 |
| Whole dashboard "no data" / NO LIVE DATA | Simulation or bridge not running | `docker compose ps` in `~/src/simulation`; Terminal 2 running? |
| `docker compose up` in `dashboard/`: *ports are not available … 1883* | A second Docker (Docker Engine in Ubuntu) runs an old ThingsBoard in the background | `sudo systemctl stop docker.service` and `sudo systemctl disable docker.service docker.socket`. Use only one Docker |
| `pip install` → `externally-managed-environment` | Ubuntu doesn't allow pip in the system Python | `source .venv/bin/activate` first |
| `bridge.py` → `No module named 'websockets'` | New package | `pip install -r scripts/requirements.txt` |
| Script → `bash\r: No such file` or `Permission denied` | Repo checked out with Git for Windows | Use Git inside Ubuntu. Quick fix: `chmod +x scripts/*.sh scripts/*.py` |
| Simulation build → `image ... already exists` | All 10 services build the same image at once | `docker compose build historian`, then `docker compose up -d` |
| Simulation build → `no such host registry-1.docker.io` | Short network hiccup | Try again |
| PhpStorm doesn't show new files after `git pull` | PhpStorm doesn't notice changes on `\\wsl.localhost` | Right-click the folder → **Reload from Disk** |
| `send` → authorization error | ThingsBoard token expired | Log in again (section 16b) |
| Browser console won't let me paste | Chrome protection | Type `allow pasting`, Enter, paste again |
