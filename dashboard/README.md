<div align="center">
  <img src="./assets/banner.png" alt="ThingsBoard Banner">
</div>

# IoT-SimLab – Industrial Interface

This is the **operator dashboard** of the IoT-SimLab project (FH Aachen, Group 3 – Industrial Interface).

In short: Group 1 simulates a water treatment plant (a digital twin of the SWaT plant). We show what happens in
that plant on a dashboard: values, pumps and valves, alarms, and what it looks like when Group 2 attacks the plant.
For the dashboard we use [ThingsBoard](https://thingsboard.io/) (Community Edition), which runs on your own
computer in Docker.

> **New here?** Read the sections in order. Steps 1 and 2 you do only once. After that, section 3 is all you
> need day to day.

---

## Contents

1. [Prepare your computer (once)](#1-prepare-your-computer-once)
2. [First start of the project (once)](#2-first-start-of-the-project-once)
3. [Working on the dashboard (every day)](#3-working-on-the-dashboard-every-day)
4. [Cheat sheet: which command when?](#4-cheat-sheet-which-command-when)
5. [Accounts](#5-accounts)
6. [Don't lose your data](#6-dont-lose-your-data)
7. [What is in this folder?](#7-what-is-in-this-folder)
8. [Connection to the simulation](#8-connection-to-the-simulation)
9. [Something doesn't work?](#9-something-doesnt-work)

---

## 1. Prepare your computer (once)

You need:

| What | Why |
|------|-----|
| Windows 10/11 with **WSL2** and **Ubuntu** | All project work happens in Linux |
| **Docker** with Compose | Runs ThingsBoard and its database |
| **Git** and **Python 3** with `venv` | For the code and the helper scripts |
| An editor, e.g. **PHPStorm** | Open the project via `\\wsl$\Ubuntu\home\<user>\src\...` |

> All commands in this README are typed into the **Ubuntu terminal**, unless it says *PowerShell*.
> That includes **Git**: always use the Git inside Ubuntu, not Git for Windows. Git for Windows can break the
> scripts (wrong line endings, missing "executable" flag).

**PHPStorm settings** (so that it also uses Ubuntu):

- *Settings → Tools → Terminal → Shell path:* `wsl.exe`
- *Settings → Version Control → Git → Path to Git executable:* `\\wsl$\Ubuntu\usr\bin\git`

**Ubuntu** – in PowerShell:

```powershell
wsl -l -v                  # Ubuntu should be listed with VERSION 2
wsl --install -d Ubuntu    # only if Ubuntu is missing
```

**Git and Python** – in Ubuntu:

```bash
sudo apt install -y git python3 python3-venv
```

**Docker** – install Docker Engine inside Ubuntu (official guide: https://docs.docker.com/engine/install/ubuntu/).

<details>
<summary>Show the installation commands</summary>

```bash
# Add Docker's package source
sudo apt-get update
sudo apt-get install ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update

# Install Docker
sudo apt-get install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Use Docker without sudo
sudo usermod -aG docker $USER
```

Then run `wsl --shutdown` in PowerShell, reopen Ubuntu and check with `docker compose version`.

</details>

> ⚠️ Use **only one** Docker: either Docker Engine in Ubuntu **or** Docker Desktop. If both run at the same time,
> they get in each other's way (see [Something doesn't work?](#9-something-doesnt-work)).

---

## 2. First start of the project (once)

Follow these steps from top to bottom. You only do this once per computer.

### Step 1 – Get the code

```bash
mkdir -p ~/src && cd ~/src
git clone <GITLAB-REPOSITORY-URL>
cd <project-folder>/dashboard
```

> Keep the project in the Linux file system (`~/src/...`), **not** under `/mnt/c/...` – that is much slower.

### Step 2 – Create your personal settings

```bash
cp .env.example .env
```

Open `.env` and choose your own passwords for `TB_TENANT_ADMIN_PASSWORD` and `TB_OPERATOR_PASSWORD`.
Leave the rest as it is. This file stays on your computer and is never uploaded to Git.

### Step 3 – Prepare Python

Ubuntu does not allow `pip install` directly into the system. That's why we create a small, separate Python
environment for this project (a "venv"):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r scripts/requirements.txt
```

You'll now see `(.venv)` at the start of your terminal line. In every **new** terminal you have to activate it
again with `source .venv/bin/activate`.

### Step 4 – Set up the database

```bash
docker compose run --rm -e INSTALL_TB=true thingsboard-ce
```

This creates the empty ThingsBoard database. Wait until the command finishes.

> ⚠️ Only do this **once**, on an empty database. Running it again on existing data can break it.

### Step 5 – Start ThingsBoard

```bash
docker compose up -d
```

The first start takes 1–2 minutes. Then open **http://localhost:8080** in your browser.
You should see the ThingsBoard login page.

### Step 6 – Create the accounts

```bash
python scripts/tbconfig.py bootstrap
```

The script creates our project space (tenant `IoT-SimLab`), the customer `Plant Operations` and the user accounts
(see [Accounts](#5-accounts)). You don't have to create anything by hand.

### Step 7 – Load the dashboards of the team

```bash
python scripts/tbconfig.py import
```

Done! Log in at http://localhost:8080 as **`tenant-admin@simlab.local`** with the password from your `.env`.

---

## 3. Working on the dashboard (every day)

ThingsBoard saves dashboards in its database, not as files. So that the team can share them, we copy them into
the repository with a small script (`scripts/tbconfig.py`):

- **export** = ThingsBoard → files in the repository (to save and share your work)
- **import** = files in the repository → ThingsBoard (to get the work of others)

**A normal working day:**

```bash
# 1. Start ThingsBoard
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
docker compose up -d

# 1b. Optional: live data from the simulation (see section 8) – in a second terminal
#     (cd ~/src/simulation && docker compose up -d)  and then  python scripts/bridge.py

# 2. Get the latest work of your teammates
git pull
python scripts/tbconfig.py import

# 3. Build your dashboard in the browser (http://localhost:8080, as tenant-admin)

# 4. Save your work and share it
python scripts/tbconfig.py export
git add dashboards device-profiles
git commit -m "Describe what you changed"
git push
```

**Rule of thumb: after working → `export`. After pulling → `import`.**

A few tips for working in a team:

- **Export before you pull.** Otherwise `import` can overwrite your unsaved changes on a dashboard with the same name.
- **Don't work on the same dashboard at the same time.** Split the work (e.g. one person builds the overview,
  the other the alarm page). Git can't merge two changed dashboard files.
- **Pick devices by name or type**, not by a fixed device, so the dashboard works on every computer.

---

## 4. Cheat sheet: which command when?

| Command | When? |
|---------|-------|
| `pip install -r scripts/requirements.txt` | **Once** per computer (inside the activated venv) |
| `docker compose run --rm -e INSTALL_TB=true thingsboard-ce` | **Once**, only on an empty database |
| `python scripts/tbconfig.py bootstrap` | **Once** after a fresh installation |
| `source .venv/bin/activate` | **Every** new terminal |
| `docker compose up -d` | **Every** time you want to work (e.g. after restarting Windows) |
| `python scripts/tbconfig.py import` | **Every** time after `git pull` |
| `python scripts/tbconfig.py export` | **Every** time you changed something and want to save or share it |
| `python scripts/bridge.py` | **Every** time you want live data from the simulation (keep the terminal open) |
| `docker compose stop` | When you are done – your data stays |
| `docker compose logs -f thingsboard-ce` | To see what ThingsBoard is doing (`Ctrl+C` to leave) |
| `scripts/backup_db.sh` | Before anything risky – makes a full backup in `backups/` |

---

## 5. Accounts

| Account | Login | What it is for |
|---------|-------|----------------|
| System administrator | `sysadmin@thingsboard.org` | Manages ThingsBoard itself. **Cannot** build dashboards. |
| Tenant administrator | `tenant-admin@simlab.local` | **Use this one for your work:** devices, dashboards, alarms. |
| Operator | `operator@simlab.local` | Can only look at and use the finished dashboards, like a real plant operator. |

- The sysadmin password after installation is `sysadmin`. Change it after the first login (profile icon →
  *Profile* → *Change password*) and write the new password into `.env` (`TB_SYSADMIN_PASSWORD`).
- The other passwords come from your `.env`. **Never** write passwords into this README or into Git.

---

## 6. Don't lose your data

Everything you build in ThingsBoard is stored in the Docker volume `tb-postgres-data`. It survives restarts,
`docker compose stop` and `docker compose down`.

**These delete your data – only use them if you really want to start from zero:**

- `docker compose down -v` (the `-v` deletes the database)
- `docker volume prune` or `docker system prune --volumes`
- Changing `POSTGRES_PASSWORD` in `.env` after the first start (ThingsBoard can no longer open the database)
- Switching between Docker Desktop and Docker Engine in Ubuntu (each has its own storage)

**To be safe:** export and push your dashboards regularly. Then you can get everything back on a fresh
installation with `bootstrap` + `import`.

---

## 7. What is in this folder?

| Path | What it is |
|------|------------|
| `docker-compose.yml` | Starts ThingsBoard and its database |
| `.env.example` → `.env` | Your personal settings and passwords (`.env` is not uploaded to Git) |
| `config/thingsboard.yaml` | Which tenant, customer and accounts `bootstrap` creates (no passwords) || `dashboards/`, `device-profiles/` | The exported dashboards and device profiles – created by `export` |
| `widgets/` | Our **own** widgets. `export` does not save self-made widgets, so export them by hand: in ThingsBoard open *Resources → Widgets library*, select the widget bundle → *Export* and save the JSON file here. To load it: *Widgets library → + → Import widget bundle*. |
| `scripts/tbconfig.py` | The export / import / bootstrap script |
| `scripts/bridge.py` | Sends the live data of the simulation to ThingsBoard and passes dashboard commands back |
| `scripts/backup_db.sh`, `restore_db.sh` | Full database backup and restore |
| `scripts/tag_table.py` | Lists all values of the running simulation as a table |
| `docs/` | Documentation, e.g. `requirements.md` |
| `logs/` | Large local recordings, e.g. CSV files of the simulation. The folder is in Git, its content is not – share big files another way. |
| `backups/` | Created by `backup_db.sh`. Not uploaded to Git. |
| `assets/` | Images for this README and the dashboard |

---

## 8. Connection to the simulation

The plant simulation (Group 1) is on the `main` branch. It offers all its values through the **Historian API**
on `http://127.0.0.1:8000` (documentation: http://127.0.0.1:8000/docs). ThingsBoard can't read this API
directly, so our **bridge** (`scripts/bridge.py`) sits in between:

```
Simulation (Historian API)  ── live stream (WebSocket /ws/live, 1 Hz) ──▶  bridge.py  ──MQTT──▶  ThingsBoard
                            ◀── commands (POST /api/control) ──────────             ◀─ RPC ───  (dashboard buttons)
```

The bridge **subscribes** to the Historian's live stream, as Group 1's handover asks
(`docs/handovers/group-3-dashboard.md` on `main`). The simulation pushes every new state, and the bridge doesn't
have to ask for it. Commands go the other way through `POST /api/control`.

### Start the simulation

The first time, put the `main` branch into its own folder next to the project and start it:

```bash
cd ~/src/<project-folder>
git worktree add --detach ../simulation origin/main
cd ../simulation
docker compose build historian      # builds the image once (takes a few minutes)
docker compose up -d
```

After that, `cd ~/src/simulation && docker compose up -d` is enough. To get a newer version of the simulation:
`git fetch && git checkout --detach origin/main && docker compose build historian && docker compose up -d`.

Check that it runs: `scripts/tag_table.py` (in the `dashboard` folder) prints all 68 values as a table.

### Start the bridge

```bash
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
pip install -r scripts/requirements.txt   # once, and again whenever the file changes (e.g. websockets was added)
python scripts/bridge.py
```

✅ Expected: `Receiving live data from the simulation at ws://127.0.0.1:8000/ws/live` and
`Connected to ThingsBoard MQTT at localhost:1883`.

Keep this terminal open; `Ctrl+C` stops the bridge. It reconnects by itself if the simulation or ThingsBoard
restarts. The first start creates everything in ThingsBoard automatically – you don't create devices by hand.

If the stream breaks, or no message arrives for **5 seconds**, the bridge marks everything as disconnected
(see below) and tries again every second.

**Tag kinds and units** come from Group 1's register map. The bridge reads it straight from the simulation folder
(`~/src/simulation/specs/02_plc_register_map.json`), so it's always the current version and there's no copy in our
folder. At start it prints `Register map: 68 tags from …`. If your simulation is somewhere else, set `REGISTER_MAP`
in `.env`. If the file can't be read, the bridge still runs: it prints a warning and guesses the kinds from the tag
names (`P-` = pump, `MV-` = valve …).

### What you find in ThingsBoard

| Device | Type (device profile) | Telemetry (live values) | Attributes |
|--------|-----------------------|-------------------------|------------|
| One per tag, e.g. `LIT-101`, `P-101` (68 devices) | `SWaT Sensor`, `SWaT Pump`, `SWaT Valve`, `SWaT Switch`, `SWaT UV` (from the tag's `kind` in the register map) | `value`, `state` (e.g. Running/Closed), `alarm` (Normal/LL/L/H/HH/Triggered), `quality` (Uninitialized/Good/Degraded/Stale/Unavailable), `source` (CIP/Modbus), `observed_at` (when the value was really read from the PLC) | `plc` (PLC1…), `stage` (P1…P6), `kind` (pump, motorized_valve, sensor, …), `unit`, `dataset_column`, `data_type`, `controllable` (`true` for pumps, valves, UV – the only tags `SetActuator` accepts) |
| `SWaT Plant` | `SWaT Plant` | `plant_mode` (Auto/Manual), `status` (Normal/Attack), `ids_alert`, `quality`, `historian_error`, `timestamp`, `connection` (Connected/Disconnected/Bridge stopped), `active_alarms`, `tags_not_good`, `tag_count`; after each command: `last_command`, `last_command_result` (OK/FAILED/PARTIAL), `last_command_http_status`, `last_command_detail`, `last_command_at` | |
| `SWaT Bridge` | – | The gateway itself. Don't delete it. | |

Tips for building widgets:

- **"All pumps"** etc.: entity alias of type *Entity type → Device*, filtered by device type `SWaT Pump`.
- **One stage** (e.g. P1): filter by the `stage` attribute.
- If the simulation is not reachable, the bridge sets `connection = Disconnected` and every tag's
  `quality = Unavailable`. Show this clearly – an old number must not look like a live value.
- `observed_at` and `quality` belong to **each tag**. A tag can be `Stale` while the plant is `Connected`.
- The API does **not** say whether the plant is started or stopped, only `plant_mode`. A fresh simulation begins
  **stopped**.

### Operator buttons (Start, Stop, …)

Buttons send an **RPC command** to the device `SWaT Plant`, method `control`. The parameters are passed to the
simulation unchanged, for example:

| Button | RPC params |
|--------|------------|
| Start (automatic) | `{"command": "Start", "plant_mode": "Auto"}` |
| Stop | `{"command": "Stop"}` |
| Manual mode | `{"command": "Manual"}` |
| Reset | `{"command": "Reset"}` |
| Open valve MV-101 (only in Manual) | `{"command": "SetActuator", "tag_id": "MV-101", "value": 2}` (`1` = stop/close, `2` = run/open) |

The answer of the simulation comes back to the widget: `ok`, plus `http_status`, `detail` and a readable `message`
on errors. The same result is also stored on `SWaT Plant` as `last_command_…`, so a widget can show it.

| HTTP | Meaning (`message`) |
|------|---------------------|
| `400` | The tag is not an actuator that can be set |
| `409` | `SetActuator` outside Manual mode |
| `422` | Invalid command, or a value other than `1`/`2` |
| `503` | A PLC write failed. For **Stop/Reset** the answer also has `partial: true`: the plant is **not** completely stopped. Show it as a failure, never as "stopped" |

Rules from Group 1's handover:
- `OK` only means the simulation **accepted** the command. Check the effect in the next live values.
- Commands are sent **once**. Neither the bridge nor a widget may retry an operator command automatically.
- Enable `SetActuator` buttons only when `plant_mode` = `Manual`, and only for devices with `controllable` = `true`.
- **Reset** stops the equipment and clears `ids_alert` and the `FIT-502` latch, but **does not empty the tanks**.

> Good to know: after `Start` the plant often does **nothing visible** – the automatic control only acts
> when a tank level crosses its limits (e.g. MV-101 opens when `LIT-101` ≤ 500 mm and closes at ≥ 800 mm).
> To see things move, switch to Manual and open a valve.

---

## 9. Something doesn't work?

| Problem | Solution |
|---------|----------|
| `pip install` says `externally-managed-environment` | You forgot the venv. Run `source .venv/bin/activate` (or create it, see [Step 3](#step-3--prepare-python)). |
| `python: command not found` / `No module named 'requests'` | Same: activate the venv first. |
| `docker compose up` says *port is already allocated* / *Only one usage of each socket address* | Something else is already using port 8080 or 1883. Often an old ThingsBoard in a second Docker installation – check that only one Docker is running. Or use other ports: change `TB_HTTP_PORT` **and** `TB_URL` (e.g. to `8081`) in `.env`, then `docker compose up -d` again. |
| The web page doesn't load | Wait 1–2 minutes after starting. Check `docker compose ps` and `docker compose logs -f thingsboard-ce`. |
| `tbconfig.py`: "Login failed" | The password in `.env` doesn't match the account. Did you change it in ThingsBoard but not in `.env`? |
| `tbconfig.py`: "Cannot reach ThingsBoard" | ThingsBoard isn't running yet, or `TB_URL` in `.env` has the wrong port. |
| Accounts and dashboards are gone | Check with `docker volume ls` that `tb-postgres-data` still exists. Get them back with a backup from `backups/` or with `bootstrap` + `import`. |
| "Cannot connect to the Docker daemon" | Docker isn't running. Docker Engine: `sudo systemctl start docker`. Docker Desktop: start the app. |
| `permission denied` on the Docker socket | `sudo usermod -aG docker $USER`, then `wsl --shutdown` in PowerShell and reopen Ubuntu. |
| `bridge.py`: `No module named 'paho'` | Run `pip install -r scripts/requirements.txt` in the activated venv. |
| `bridge.py`: "Simulation stream not available" | Start the simulation (`cd ~/src/simulation && docker compose up -d`). The bridge keeps retrying. |
| `bridge.py`: `No module named 'websockets'` | Run `pip install -r scripts/requirements.txt` in the activated venv. |
| `bridge.py`: "Login failed" | Run `bootstrap` first, and check `TB_TENANT_ADMIN_PASSWORD` in `.env`. |
| Simulation build fails with `image ... already exists` | Build only once: `docker compose build historian`, then `docker compose up -d`. |
| `tag_table.py`: "Cannot reach the Historian API" | Group 1's simulation isn't running, or `HISTORIAN_URL` in `.env` is wrong. |
| `bash\r: No such file or directory` or `Permission denied` when running a script | The project was cloned with Git for Windows. Clone it again **in the Ubuntu terminal** (see [Step 1](#step-1--get-the-code)). |

---

## Links

- [ThingsBoard documentation](https://thingsboard.io/docs/)
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
