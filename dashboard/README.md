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
# 1. Start
cd ~/src/<project-folder>/dashboard
source .venv/bin/activate
docker compose up -d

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
| `config/thingsboard.yaml` | Which tenant, customer and accounts `bootstrap` creates (no passwords) |
| `dashboards/`, `device-profiles/` | The exported dashboards and device profiles – created by `export` |
| `widgets/` | Our **own** widgets. `export` does not save self-made widgets, so export them by hand: in ThingsBoard open *Resources → Widgets library*, select the widget bundle → *Export* and save the JSON file here. To load it: *Widgets library → + → Import widget bundle*. |
| `scripts/tbconfig.py` | The export / import / bootstrap script |
| `scripts/backup_db.sh`, `restore_db.sh` | Full database backup and restore |
| `scripts/tag_table.py` | Lists all values of the running simulation as a table |
| `docs/` | Documentation, e.g. `requirements.md` |
| `logs/` | Large local recordings, e.g. CSV files of the simulation. The folder is in Git, its content is not – share big files another way. |
| `backups/` | Created by `backup_db.sh`. Not uploaded to Git. |
| `assets/` | Images for this README and the dashboard |

---

## 8. Connection to the simulation

*(Work in progress – see `docs/requirements.md`, open question 1.)*

Group 1 runs the plant simulation from their own repository. It offers its data through the **Historian API**:

| What | Address |
|------|---------|
| All current values (68 tags of PLC1–PLC6) | `http://127.0.0.1:8000/api/state` |
| Live stream (every second) | `ws://127.0.0.1:8000/ws/live` |
| Send commands (Start, Stop, Auto, …) | `POST http://127.0.0.1:8000/api/control` |
| API documentation | `http://127.0.0.1:8000/docs` |

ThingsBoard can't read this API directly. A small "bridge" program (planned) will forward the values to
ThingsBoard and send the operator's commands back to the simulation.

Check whether the simulation is running:

```bash
scripts/tag_table.py
```

It prints all values as a table. The address of the API is `HISTORIAN_URL` in your `.env`.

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
| `tag_table.py`: "Cannot reach the Historian API" | Group 1's simulation isn't running, or `HISTORIAN_URL` in `.env` is wrong. |
| `bash\r: No such file or directory` or `Permission denied` when running a script | The project was cloned with Git for Windows. Clone it again **in the Ubuntu terminal** (see [Step 1](#step-1--get-the-code)). |

---

## Links

- [ThingsBoard documentation](https://thingsboard.io/docs/)
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
