<div align="center">
  <img src="./assets/banner.png" alt="ThingsBoard Banner">
</div>

# IoT-SimLab – Industrial Interface

## Description

Operator dashboard for the **IoT-SimLab** project (FH Aachen, Group 3 – Industrial Interface).
It visualizes the simulated industrial control system, a digital twin of the six-stage SWaT water treatment
plant (process values, controls, alarms), using [ThingsBoard Community Edition](https://thingsboard.io/),
running in Docker.

The plant simulation is provided by Group 1 (Networking) in its own repository. It publishes all process values,
alarms, data quality and operator commands through the **Historian API**. This project connects that API to
ThingsBoard and shows normal operation as well as attack scenarios (Group 2, Cybersecurity).

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Environment Setup (Windows + WSL2)](#environment-setup-windows--wsl2)
3. [Project Structure](#project-structure)
4. [Installation](#installation)
5. [Configuration as Code](#configuration-as-code)
6. [Daily Usage](#daily-usage)
7. [Keeping Your Data](#keeping-your-data)
8. [Accessing the Dashboard](#accessing-the-dashboard)
9. [Connection to the Simulation](#connection-to-the-simulation)
10. [Troubleshooting](#troubleshooting)

---

## Prerequisites

| Tool                                                                    | Purpose                                                 |
|-------------------------------------------------------------------------|---------------------------------------------------------|
| Windows 10/11 with WSL2 and an Ubuntu distribution (22.04 or 24.04 LTS) | Linux environment for all Docker work                   |
| Docker Engine with the Compose plugin, installed inside Ubuntu          | Runs ThingsBoard and PostgreSQL (and the simulation)    |
| Git                                                                     | Version control (GitLab)                                |
| Python 3 with `venv` (inside Ubuntu)                                    | Runs the helper scripts in `scripts/`                   |
| PHPStorm                                                                | Development environment (opens the project via WSL path) |

> All commands in this README are run in the **Ubuntu (WSL) terminal** unless marked as PowerShell.

---

## Environment Setup (Windows + WSL2)

Do this once per machine.

### 1. WSL2 and Ubuntu (Windows PowerShell)

```powershell
wsl --status
wsl -l -v                  # VERSION must be 2
wsl --install -d Ubuntu    # only if Ubuntu is not installed yet
```

In the Ubuntu terminal, check that systemd is running (Docker's service needs it):

```bash
systemctl is-system-running    # "running" or "degraded" is fine
```

If systemd is not available:

```bash
echo -e "[boot]\nsystemd=true" | sudo tee /etc/wsl.conf
# then run "wsl --shutdown" in PowerShell and reopen Ubuntu
```

### 2. Install Docker Engine in Ubuntu

Follow the official guide, which is authoritative: https://docs.docker.com/engine/install/ubuntu/. In short:

```bash
# Remove unofficial packages that may conflict (apt may report that none are installed)
sudo apt remove $(dpkg --get-selections docker.io docker-compose docker-compose-v2 docker-doc podman-docker containerd runc | cut -f1)

# Add Docker's apt repository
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
```

Verify:

```bash
sudo systemctl status docker     # active (running)
sudo docker run hello-world
```

Allow your user to run Docker without `sudo`, then restart WSL:

```bash
sudo usermod -aG docker $USER
# in PowerShell: wsl --shutdown   – then reopen Ubuntu
docker version
docker compose version
```

### 3. Python tools

```bash
sudo apt install -y git python3 python3-venv
```

### 4. PHPStorm

- Open the project via the WSL path: `\\wsl$\Ubuntu\home\<user>\src\<project-folder>`
- Set the terminal to Ubuntu: *Settings → Tools → Terminal → Shell path:* `wsl.exe`
- If Git causes problems, point PHPStorm to the Git installed in WSL (*Settings → Version Control → Git*)

> Keep the project in the Linux filesystem (e.g. `~/src/`), **not** under `/mnt/c/...`.

---

## Project Structure

> Items marked *(planned)* are created as the project progresses.

```
<project-folder>/
├── docker-compose.yml       # ThingsBoard CE + PostgreSQL: images, ports, persistent volume
├── .env.example             # Template for local settings and passwords (committed, no real secrets)
├── .env                     # Your local settings – NOT committed (see .gitignore)
├── .gitignore               # Keeps secrets, logs, backups and IDE files out of Git
├── README.md                # This file
├── assets/                  # Images used in the README and the dashboard (e.g. banner.png)
├── config/
│   └── thingsboard.yaml     # Shared account and tenant definition for tbconfig.py (no passwords)
├── dashboards/              # Exported dashboards (JSON) – the "source code" of the dashboard
├── device-profiles/         # Exported device profiles (JSON), incl. alarm rules
├── docs/
│   ├── requirements.md      # Requirements: user stories, 68 tags, controls, alarm limits, open questions
│   ├── access-concept.md    #   (planned) Accounts, roles, who can do what
│   ├── architecture.md      #   (planned) Data flow: Historian API → bridge → ThingsBoard → dashboard
│   └── images/              #   (planned) Screenshots for the documentation
├── logs/                    # Local CSV exports/recordings – contents NOT committed (large, generated)
└── scripts/
    ├── requirements.txt     # Python packages for the scripts
    ├── tbconfig.py          # Configuration as code: bootstrap accounts, export/import dashboards
    ├── backup_db.sh         # Full database backup (SQL dump into backups/)
    ├── restore_db.sh        # Restore a backup (replaces all current data)
    └── tag_table.py         # Prints all tags of the running Historian API as a Markdown table
```

| Path | Purpose and usage |
|------|-------------------|
| `docker-compose.yml` | Starts the platform. The database lives in the named volume `tb-postgres-data`, so data survives restarts. Image versions are pinned so everyone runs the same version. Ports are published on `127.0.0.1` only. |
| `.env.example` / `.env` | `.env.example` lists all settings. Copy it to `.env` and set the values marked **[CHANGE]**. Values marked **[KEEP]** are shared defaults. |
| `config/thingsboard.yaml` | Defines the tenant, the customer and the user accounts. Shared by all team members so every instance has the same structure. |
| `dashboards/`, `device-profiles/` | ThingsBoard stores dashboards only in its database. They are exported to JSON with `tbconfig.py export` and committed, so teammates (and the customer) can import them. |
| `docs/` | Documentation for the customer, the supervisor and the other groups. |
| `logs/` | Large local data such as Historian CSV recordings. Kept out of Git; share large files another way. |
| `scripts/` | Helper tools, see [Configuration as Code](#configuration-as-code). |

---

## Installation

### 1. Clone the repository

```bash
mkdir -p ~/src && cd ~/src
git clone <GITLAB-REPOSITORY-URL>
cd <project-folder>
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set the values marked **[CHANGE]**.

### 3. Check the configuration (optional)

```bash
docker compose config
```

### 4. Initialize the database (**only once, on an empty database**)

```bash
docker compose run --rm -e INSTALL_TB=true -e LOAD_DEMO=true thingsboard-ce
```

| Variable          | Meaning |
|-------------------|---------|
| `INSTALL_TB=true` | Initializes the database schema and loads built-in assets. |
| `LOAD_DEMO=true`  | **Optional, for learning:** also loads a demo tenant, demo dashboards and devices. Omit it for a clean installation. |

> ⚠️ Never run this command again on an existing installation. It is only for a new, empty database volume.

### 5. Start the platform

```bash
docker compose up -d
docker compose ps
docker compose logs -f thingsboard-ce   # Ctrl+C to detach, containers keep running
```

The first start takes a few minutes. Then open **http://localhost:8080** in your Windows browser.

### 6. Create accounts and load the dashboards

See [Configuration as Code](#configuration-as-code): run `bootstrap`, then `import`.

---

## Configuration as Code

Accounts, dashboards and device profiles are not created by hand on every machine. They are described in the
repository and loaded with `scripts/tbconfig.py`.

### One-time setup of the Python environment

```bash
cd ~/src/<project-folder>
python3 -m venv .venv
source .venv/bin/activate
pip install -r scripts/requirements.txt
```

In a new terminal, activate the environment again with `source .venv/bin/activate`.

### Commands

| Command | What it does |
|---------|--------------|
| `python scripts/tbconfig.py bootstrap` | Creates the tenant `IoT-SimLab`, its tenant administrator, the customer `Plant Operations` and the operator user (from `config/thingsboard.yaml`, passwords from `.env`). Safe to run again: existing items are skipped, passwords are never changed. |
| `python scripts/tbconfig.py export` | Saves all dashboards and device profiles of the tenant to `dashboards/` and `device-profiles/` |
| `python scripts/tbconfig.py import` | Loads those files into ThingsBoard (creates or updates by name) and assigns the dashboards to the customer |
| `... export --only "Overview"` | Limits export/import to items whose name contains the text |

### Team workflow

```
You:        build in ThingsBoard → tbconfig.py export → git add / commit / push
Teammate:   git pull → tbconfig.py import
```

Rules:
- Everyone runs the **same ThingsBoard version** (pinned in `docker-compose.yml`).
- Do not edit the **same dashboard** at the same time. Split the work by dashboard (e.g. one person builds
  the overview, the other the alarm page). Large JSON files cannot be merged reliably.
- In dashboards, select devices by **name or type** (entity aliases), not by fixed IDs, so imports work on every
  instance.
- Export and commit at the end of every working session.

---

## Daily Usage

| Command                                 | Description                                                     |
|-----------------------------------------|-----------------------------------------------------------------|
| `docker compose up -d`                  | Start all containers in the background                          |
| `docker compose ps`                     | Show container status                                           |
| `docker compose logs -f thingsboard-ce` | Follow the ThingsBoard logs                                     |
| `docker compose stop`                   | Stop containers (data is kept)                                  |
| `docker compose start`                  | Start stopped containers again                                  |
| `docker compose down`                   | Stop and remove containers and networks (data volume is kept)   |
| `scripts/backup_db.sh`                  | Create a full database backup in `backups/`                     |

After a Windows restart: open Ubuntu, `cd` into the project folder, `docker compose up -d`.

---

## Keeping Your Data

All ThingsBoard data (accounts, customers, devices, dashboards, telemetry) is stored in the Docker volume
`tb-postgres-data`. It survives `stop`, `down`, restarts of Windows and updates of the containers.

**Never do this** (it deletes or replaces the data):

| Do not | Why |
|--------|-----|
| `docker compose down -v` | `-v` deletes the volumes |
| `docker volume rm …`, `docker volume prune`, `docker system prune --volumes` | Deletes volumes |
| Run scripts of other projects that prune Docker (e.g. ICS-SimLab's `setup.sh` / `start.sh`) | They delete unrelated Docker data |
| Run the `INSTALL_TB=true` command again | It is only for an empty database |
| Change the volume name, the mount path or the Postgres major version in `docker-compose.yml` | ThingsBoard then starts with a new, empty database |
| Change `POSTGRES_PASSWORD` in `.env` after the first start | ThingsBoard can no longer log in to the existing database |
| Switch between Docker Desktop and Docker Engine in WSL | They have separate volume storage |
| Reset or unregister the Ubuntu distribution (`wsl --unregister Ubuntu`) | Deletes everything inside it, including Docker volumes |

**Always do this:**
- Export dashboards with `tbconfig.py export` and commit them.
- Run `scripts/backup_db.sh` before anything risky (updates, experiments).

---

## Accessing the Dashboard

Open the ThingsBoard web UI: **http://localhost:8080**

### Accounts

| Account | Email | Purpose |
|---------|-------|---------|
| System administrator | `sysadmin@thingsboard.org` | Manages the platform itself (tenants, system and security settings). Cannot own devices or dashboards. |
| Tenant administrator | `tenant-admin@simlab.local` | Project work: devices, dashboards, rule chains, alarms, customers and users. |
| Customer user (operator) | `operator@simlab.local` | Uses the dashboards assigned to the customer *Plant Operations*. Cannot edit dashboards or create devices. |

> **Passwords are never written in this README or committed to Git.** Each team member sets them in their local
> `.env`. Change the default sysadmin password after the first login (profile icon → *Profile → Change password*)
> and update `TB_SYSADMIN_PASSWORD` in `.env`.
>
> If demo data was loaded, the demo accounts (e.g. `tenant@thingsboard.org`) also exist. Change their passwords
> or use them only for learning.
>
> **Community Edition note:** Fine-grained roles and user groups are a Professional Edition feature. Access is
> controlled by the account type and by which dashboards are assigned to a customer. All users of one customer
> see the same dashboards. Details: `docs/access-concept.md` (planned).

---

## Connection to the Simulation

*(In progress – see `docs/requirements.md`, open question 1.)*

The plant simulation (SWaT digital twin) is run by Group 1 from their own repository with
`docker compose up --build -d`. It publishes the **Historian API** on the Docker host:

| Interface | Address | Use |
|-----------|---------|-----|
| REST state | `http://127.0.0.1:8000/api/state` | All 68 tags of PLC1–PLC6 with value, unit, alarm, quality |
| Live stream | `ws://127.0.0.1:8000/ws/live` | Same data, pushed every second |
| Operator commands | `POST http://127.0.0.1:8000/api/control` | Start, Stop, Auto, Manual, Reset, SetActuator |
| API documentation | `http://127.0.0.1:8000/docs` | Interactive reference |

ThingsBoard cannot read this API directly. A bridge (planned in `scripts/`) will forward the live stream to
ThingsBoard as telemetry (MQTT) and pass operator commands from the dashboard back to `POST /api/control`.
Group 1's handover asks dashboards to use the Historian API only, not to poll the PLCs directly.

Quick check that the simulation is running:

```bash
python3 scripts/tag_table.py
```

---

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Accounts and dashboards are gone | Check that the volume still exists (`docker volume ls`, look for `tb-postgres-data`) and that you did not run one of the commands in [Keeping Your Data](#keeping-your-data). Restore from `backups/` or re-run `bootstrap` + `import`. |
| "Cannot connect to the Docker daemon" | `sudo systemctl start docker`; make sure Docker Desktop is not running for this distribution. |
| `permission denied` on the Docker socket | `sudo usermod -aG docker $USER`, then `wsl --shutdown` and reopen Ubuntu. |
| Web UI not reachable on port 8080 | Wait a few minutes; check `docker compose ps` and `docker compose logs -f thingsboard-ce`. |
| Port already in use | Change `TB_HTTP_PORT` / `TB_MQTT_PORT` in `.env` (and `TB_URL`). |
| `tbconfig.py`: "Login failed" | The password in `.env` does not match the account. For sysadmin: did you change it in the UI but not in `.env`? |
| `tbconfig.py`: "Cannot reach ThingsBoard" | ThingsBoard is not running or still starting. |
| `tag_table.py`: connection refused | Group 1's simulation is not running (`docker compose ps` in their repository). |

---

## References

- [ThingsBoard documentation](https://thingsboard.io/docs/)
- [ThingsBoard REST API](https://thingsboard.io/docs/reference/rest-api/)
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
