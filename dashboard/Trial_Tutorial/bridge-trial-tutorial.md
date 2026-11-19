# Trial Tutorial – Simulation + Bridge + ThingsBoard

> **For training only.** This is a hands-on exercise to understand how the simulation, the bridge and
> ThingsBoard work together. It is **not** part of the real project documentation (that is the main
> `README.md`). Anything you build here (e.g. the "Bridge Test" dashboard) is just for practice.

Time needed: about 20–30 minutes.

---

## Contents

0. [The idea in one picture](#0-the-idea-in-one-picture)
1. [Before you start (one-time setup)](#1-before-you-start-one-time-setup)
2. [Check that ThingsBoard is running](#2-check-that-thingsboard-is-running)
3. [Check that the simulation is running](#3-check-that-the-simulation-is-running)
4. [Start the bridge](#4-start-the-bridge)
5. [Look at the data in ThingsBoard](#5-look-at-the-data-in-thingsboard)
6. [Make the plant move](#6-make-the-plant-move)
7. [Build a test chart](#7-build-a-test-chart)
8. [Send commands like a dashboard button](#8-send-commands-like-a-dashboard-button)
9. [Test a failure: the simulation goes down](#9-test-a-failure-the-simulation-goes-down)
10. [Shut everything down](#10-shut-everything-down)
11. [Checklist](#11-checklist)
12. [Problems we ran into (and why)](#12-problems-we-ran-into-and-why)

---

## 0. The idea in one picture

```
Simulation (Group 1)  ──live stream, every second──▶  bridge.py  ──▶  ThingsBoard (our dashboard)
                      ◀──── commands ─────────             ◀──  buttons in the dashboard
```

Three programs have to run at the same time:

| Program | What it is | Where it runs |
|---------|------------|---------------|
| **ThingsBoard** | Our dashboard platform | Docker, folder `dashboard/` |
| **Simulation** | The virtual water treatment plant (Group 1) | Docker, folder `~/src/simulation` |
| **Bridge** | Small Python program that connects the two | Your terminal, `scripts/bridge.py` |

You will use **two Ubuntu terminals**. Open them now (Windows Terminal → *Ubuntu*, and a second tab with *Ubuntu*).

In the commands below, `<project-folder>` is the folder you cloned the repository into (e.g. `~/src/Gitlab`).

---

## 1. Before you start (one-time setup)

Skip this if you have done it before.

**a) ThingsBoard is installed and the accounts exist** – see the main `README.md`, section 2
("First start of the project").

**b) Put the simulation (branch `main`) into its own folder and start it:**

```bash
cd ~/src/<project-folder>
git worktree add --detach ../simulation origin/main
cd ../simulation
docker compose build historian      # builds the image once – takes a few minutes
docker compose up -d
```

> ⚠️ Don't use `docker compose up --build -d` here. All 10 services build the same image at the same time
> and fail with `image ... already exists`. Building only `historian` avoids that.

**c) Install the Python packages for the bridge:**

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
pip install -r scripts/requirements.txt
```

---

## 2. Check that ThingsBoard is running

**Terminal 1:**

```bash
cd ~/src/<project-folder>/dashboard
docker compose ps
```

✅ **Expected:** two containers, `dashboard-postgres-1` and `dashboard-thingsboard-ce-1`, both `Up`.

If not: `docker compose up -d` and wait 1–2 minutes.

✅ **Browser:** http://localhost:8080 shows the ThingsBoard login page.

---

## 3. Check that the simulation is running

**Terminal 1:**

```bash
cd ~/src/simulation
docker compose ps
```

✅ **Expected:** 10 containers (`plc1`–`plc7`, `scada_hmi`, `historian`, `attacker`), all `Up`.

If not: `docker compose up -d`.

**Does it deliver data?**

```bash
cd ~/src/<project-folder>/dashboard
scripts/tag_table.py
```

✅ **Expected:** a table with all values and, at the end, `Total tags: 68`.

**Look at the raw data in the browser:** http://127.0.0.1:8000/docs → `GET /api/state` → *Try it out* →
*Execute*. This is the simulation's API – the same data the bridge reads.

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
23:10:01  Simulation: ws://127.0.0.1:8000/ws/live (commands: http://127.0.0.1:8000/api/control)   ThingsBoard: http://localhost:8080 (MQTT port 1883)
23:10:01  Created gateway device 'SWaT Bridge' in ThingsBoard      ← only the very first time
23:10:01  Receiving live data from the simulation at ws://127.0.0.1:8000/ws/live
23:10:01  Connected to ThingsBoard MQTT at localhost:1883
```

Every minute it prints a status line: `Running: 69 devices, ... device updates sent in the last minute`.

⚠️ **Keep this terminal open.** Closing it stops the data. `Ctrl+C` stops the bridge.

---

## 5. Look at the data in ThingsBoard

1. Open http://localhost:8080 and log in as **`tenant-admin@simlab.local`**
   (password: `TB_TENANT_ADMIN_PASSWORD` in your `.env`).
2. Menu on the left: **Entities → Devices**.

✅ **Expected:** 70 devices:

| Device | What it is |
|--------|------------|
| `LIT-101`, `P-101`, `MV-101`, … (68) | One device per tag: sensors, pumps, valves, switches |
| `SWaT Plant` | The whole plant (mode, status, connection, number of alarms) |
| `SWaT Bridge` | The bridge itself – don't delete it |

**Look at live values:**

3. Click **`LIT-101`** (water level of tank T-101, in mm) → tab **Latest telemetry**.
   You see `value`, `state`, `alarm`, `quality`, `source`.
4. Tab **Attributes**: `plc` = PLC1, `stage` = P1, `unit` = mm.
5. Click **`SWaT Plant`** → **Latest telemetry**: `plant_mode`, `status` (Normal/Attack),
   `connection` = Connected, `active_alarms`, `tags_not_good`.

**Device types:**

6. **Profiles → Device profiles**: `SWaT Sensor`, `SWaT Pump`, `SWaT Valve`, `SWaT Switch`, `SWaT UV`,
   `SWaT Plant`. The bridge created them automatically.

**What the telemetry means:**

| Key | Meaning |
|-----|---------|
| `value` | The number (level in mm, flow in m³/h, or `1`/`2` for pumps and valves) |
| `state` | Text version: `Numeric`, `Running`/`Stopped`, `Open`/`Closed`, `Normal`/`Triggered` |
| `alarm` | `Normal`, `LL`, `L`, `H`, `HH` (low-low … high-high) or `Triggered` |
| `quality` | `Good`, `Stale`, `Degraded`, `Unavailable`, `Uninitialized` – is the value really live? |
| `source` | `CIP` or `Modbus` – which industrial protocol the value was read with |
| `observed_at` | When the value was really read from the PLC (UTC) |

---

## 6. Make the plant move

**Important to understand:** if you just start the plant in Auto mode, often **nothing moves**.
The automatic control only acts when a tank level crosses its limits:

| Rule (interlock) | What happens |
|------------------|--------------|
| `LIT-101` ≤ 500 mm | Open inlet valve MV-101 (tank T-101 fills) |
| `LIT-101` ≥ 800 mm | Close MV-101 |
| `LIT-301` ≤ 800 mm | Start pump P-101 + open MV-201 (water flows T-101 → T-301) |
| `LIT-301` ≥ 1000 mm | Stop P-101 + close MV-201 |

When all tanks are full, the plant just sits there – and every chart is a flat line.
That's not a bug, the plant is simply "done".

**To get movement, switch to Manual and turn on pump P-101** (Terminal 1):

```bash
api() { curl -s -X POST http://127.0.0.1:8000/api/control -H 'Content-Type: application/json' -d "$1"; echo; }

api '{"command":"Manual"}'
api '{"command":"SetActuator","tag_id":"P-101","value":2}'
api '{"command":"SetActuator","tag_id":"MV-201","value":2}'
```

✅ **Expected:** every answer contains `"ok":true`. Now:

- `LIT-101` (tank T-101) **falls** by about 0.5 mm per second
- `LIT-301` (tank T-301) **rises** by about 0.5 mm per second
- After ~6 minutes `LIT-301` reaches its **HH** alarm (1200 mm), after ~10 minutes `LIT-101` reaches **L** (500 mm)

`value` `2` = run/open, `1` = stop/close.

> 💡 For a demo, start this about 10 minutes early, so the chart already shows a nice line.

---

## 7. Build a test chart

### The easy way (recommended)

1. **Entities → Devices** → click **`LIT-101`** → tab **Latest telemetry**.
2. **Tick the checkbox** in front of `value`.
3. Click **Show on widget** (above the table).
4. Choose the bundle **Charts**, flip with the arrows to **Time series chart** (or *Timeseries Line Chart*).
5. **Add to dashboard** → *Create new dashboard* → name it `Bridge Test` (or pick it if it exists) → *Add*.
6. Open the dashboard.

✅ **Expected:** the line goes **down** step by step.

Do the same with **`LIT-301`** – one line falls, the other rises.

### The manual way

1. **Dashboards** → open `Bridge Test` → **Edit mode** (pencil) → **Add widget** → **Charts** → **Time series chart**.
2. **Datasource:** type *Device* → `LIT-101`.
3. Right below: **Series** (in some versions *Data keys*) → click the empty field or **+ Add series** → type `value`.
4. **Add** → then **Save** at the top right (✓ icon).

⚠️ **Don't forget to Save the dashboard.** Without it, the widget is gone.

**Tip:** clock icon at the top right of the widget → *Realtime – last 5 minutes* shows more of the line.

---

## 8. Send commands like a dashboard button

A dashboard button sends a command ("RPC") to the device `SWaT Plant`, method `control`. The bridge passes
it on to the simulation and sends the answer back. Here we do it by hand to see that the whole chain works.

**a) Get the ID of `SWaT Plant`:** *Entities → Devices* → click `SWaT Plant` → **Copy device Id**.

**b) Log in from the terminal** (replace `YOUR_PASSWORD` and `YOUR_DEVICE_ID`):

```bash
PW='YOUR_PASSWORD'
DEVICE='YOUR_DEVICE_ID'
TOKEN=$(curl -s -X POST http://localhost:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"tenant-admin@simlab.local\",\"password\":\"$PW\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
echo "$TOKEN" | cut -c1-20
```

✅ A long text appears = login worked.

**c) A shortcut for sending commands through ThingsBoard:**

```bash
send() {
  curl -s -X POST "http://localhost:8080/api/rpc/twoway/$DEVICE" \
    -H "X-Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -d "{\"method\":\"control\",\"params\":$1}"; echo
}
```

**d) Test 1 – a forbidden command.** Valves may only be set in Manual mode:

```bash
send '{"command":"Auto"}'
send '{"command":"SetActuator","tag_id":"MV-101","value":2}'
```

✅ **Expected:** first `"ok":true`. Second: `"ok":false`, `"detail":"SetActuator requires Manual mode"`,
`"http_status":409`. The plant protects itself, and the dashboard gets the error to show to the operator.

**e) Test 2 – Manual mode, open the inlet valve:**

```bash
send '{"command":"Manual"}'
send '{"command":"SetActuator","tag_id":"MV-101","value":2}'
```

✅ **Expected in ThingsBoard:**
- `SWaT Plant` → `plant_mode` = **Manual**
- `MV-101` → `state` = **Open**
- `FIT-101` (inlet flow) → `value` = **2.5**

The bridge (Terminal 2) logs each command: `Command {...} -> OK 200`.

**f) Back to normal:**

```bash
send '{"command":"SetActuator","tag_id":"MV-101","value":1}'
send '{"command":"SetActuator","tag_id":"P-101","value":1}'
send '{"command":"Start","plant_mode":"Auto"}'
```

**All commands at a glance:**

| Button | Params |
|--------|--------|
| Start (automatic) | `{"command":"Start","plant_mode":"Auto"}` |
| Stop | `{"command":"Stop"}` |
| Manual mode | `{"command":"Manual"}` |
| Auto mode (without starting) | `{"command":"Auto"}` |
| Reset (stops equipment, does **not** empty the tanks) | `{"command":"Reset"}` |
| Set a pump/valve (Manual only) | `{"command":"SetActuator","tag_id":"P-101","value":2}` |

> The token from step b) expires after a while (about 2.5 hours). If `send` suddenly returns an
> authorization error, just repeat step b).

---

## 9. Test a failure: the simulation goes down

Rule from Group 1: the dashboard must **never** show an old number as if it was live.

**Terminal 1:**

```bash
cd ~/src/simulation
docker compose stop historian
```

✅ **Expected:**
- **Terminal 2 (bridge):** `Simulation stream not available at ws://127.0.0.1:8000/ws/live ... Reconnecting every second ...`
- **ThingsBoard:** `SWaT Plant` → `connection` = **Disconnected**, `quality` = **Unavailable**;
  `LIT-101` → `quality` = **Unavailable**

**Start it again:**

```bash
docker compose start historian
```

✅ **Expected:** bridge prints `Receiving live data from the simulation`, `connection` = **Connected** again.

⚠️ After a restart the plant is **stopped** again – send Start (or the Manual recipe from section 6) again.

---

## 10. Shut everything down

| What | How |
|------|-----|
| Bridge | `Ctrl+C` in Terminal 2 |
| Simulation | `cd ~/src/simulation && docker compose stop` |
| ThingsBoard | `cd ~/src/<project-folder>/dashboard && docker compose stop` |

`stop` keeps all data. Next time `docker compose up -d` is enough.

**Clean up the training stuff (optional):** delete the `Bridge Test` dashboard in ThingsBoard
(*Dashboards* → trash icon). If you exported it by accident, also delete `dashboards/bridge-test.json`
so it doesn't end up in Git.

---

## 11. Checklist

| ✓ | Test |
|---|------|
| ☐ | `tag_table.py` shows 68 tags |
| ☐ | Bridge prints "Receiving live data" and "Connected to ThingsBoard" |
| ☐ | 70 devices in ThingsBoard |
| ☐ | Manual + pump P-101 → `LIT-101` falls, `LIT-301` rises |
| ☐ | Test chart moves |
| ☐ | Forbidden command → error 409 comes back |
| ☐ | Manual + open MV-101 → `FIT-101` = 2.5 |
| ☐ | Historian stopped → "Disconnected" / "Unavailable" |
| ☐ | Historian started → "Connected" again |

---

## 12. Problems we ran into (and why)

| Problem | Reason | Solution |
|---------|--------|----------|
| `docker compose up` in `dashboard/`: *ports are not available … 1883* | A second Docker (Docker Engine inside Ubuntu) was still running an old ThingsBoard in the background – invisible to `docker ps`, because Docker Desktop had taken over the `docker` command | Stop it: `sudo systemctl stop docker.service` and `sudo systemctl disable docker.service docker.socket`. Use only one Docker. |
| `pip install` → `externally-managed-environment` | Ubuntu doesn't allow pip packages in the system Python | Use the project's venv: `source .venv/bin/activate` |
| Script → `bash\r: No such file` or `Permission denied` | The repo was checked out with Git for Windows (Windows line endings, no "executable" flag) | Use Git inside Ubuntu. Quick fix: `chmod +x scripts/*.sh scripts/*.py` |
| Simulation build → `image ... already exists` | All 10 services build the same image at once | `docker compose build historian`, then `docker compose up -d` |
| Simulation build → `no such host registry-1.docker.io` | Short network/DNS hiccup of Docker Desktop | Just try again |
| Test chart is a flat line | The plant was "done" – all tanks full, automatic control had nothing to do | Make it move (section 6) |
| Test chart doesn't appear at all | Widget added but dashboard not saved | Click **Save** (✓) after adding a widget, or use "Show on widget" (section 7) |
| After `Start` nothing happens | Auto only reacts when a level crosses a limit | Normal – see the interlock table in section 6 |
| `send` → authorization error | ThingsBoard login token expired | Repeat step 8b |
