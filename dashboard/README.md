<div align="center">
  <img src="./assets/banner.png" alt="ThingsBoard Banner">
</div>

# IoT-SimLab – Industrial Interface


## Description

Operator dashboard for the **IoT-SimLab** project (FH Aachen, Group 3 – Industrial Interface).
It visualizes the simulated industrial control system (process values, controls, alarms) using
[ThingsBoard Community Edition](https://thingsboard.io/), running in Docker.

The dashboard receives data from the other project groups (Networking, Cybersecurity) via
telemetry (e.g. MQTT/HTTP) and shows normal operation as well as attack scenarios.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Project Structure](#project-structure)
3. [Installation](#installation)
4. [Daily Usage](#daily-usage)
5. [Accessing the Dashboard](#accessing-the-dashboard)
6. [Backup and Export](#backup-and-export)

---

## Prerequisites

| Tool                                      | Purpose                                       |
|-------------------------------------------|-----------------------------------------------|
| Docker Desktop for Windows (WSL2 backend) | Runs ThingsBoard and PostgreSQL in containers |
| Git                                       | Version control (GitLab)                      |
| PHPStorm                                  | Development environment                       |

Verify the installation in PowerShell:

```powershell
docker --version
docker compose version
```

---

## Project Structure

> Items marked *(planned)* are created as the project progresses.

```
iot-simlab-dashboard/
├── docker-compose.yml      # Defines the services (PostgreSQL + ThingsBoard CE), ports and volumes
├── .env.example            # Template for environment variables (no real secrets)
├── .env                    # Local configuration with real values – NOT committed (see .gitignore)
├── .gitignore              # Excludes .env, local data and IDE files from Git
├── README.md               # This file: setup, usage and structure
├── docs/                   # (planned) Additional documentation
│   ├── telemetry-schema.md #   Agreed device names and telemetry keys shared with the other groups
│   ├── architecture.md     #   Data flow: simulation → bridge → ThingsBoard → dashboard
│   └── images/             #   Screenshots used in the documentation
├── dashboards/             # (planned) Exported dashboard definitions (JSON)
├── rule-chains/            # (planned) Exported rule chains (JSON), e.g. alarm logic
├── widgets/                # (planned) Exported custom widgets (JSON)
└── scripts/                # (planned) Helper scripts, e.g. a Python script that sends fake telemetry for testing
└── assets/                 # (planned) Images, icons, logos, etc. used in the dashboard
```

---

## Installation

### 1. Configure environment

```powershell
copy .env.example .env
```

Edit `.env` and set your own values.

### 2. Check the configuration (optional)

Prints the final, resolved configuration and reports syntax errors:

```powershell
docker compose config
```

### 3. Initialize the database (first start only)

This creates the database schema and the default accounts. It must be run **once** before the first start.
The container exits automatically when it is finished.

```powershell
docker compose run --rm -e INSTALL_TB=true -e LOAD_DEMO=true thingsboard-ce
```

| Variable          | Meaning                                                                                                                                                                                                                           |
|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `INSTALL_TB=true` | Initializes the database schema and loads built-in assets.                                                                                                                                                                        |
| `LOAD_DEMO=true`  | **With demo data (for learning purpose):** additionally loads a sample tenant account, pre-built dashboards and demo devices. Useful for exploring the platform before deploying to production. Omit it for a clean installation. |

### 4. Start the platform

```powershell
docker compose up -d
```

### 5. Check the status

```powershell
docker compose ps
```

All services should be listed as `running`. The first start can take a few minutes; follow the logs with:

```powershell
docker compose logs -f thingsboard-ce
```

(Press `Ctrl+C` to detach. The containers keep running.)

---

## Daily Usage

| Command                                 | Description                                                     |
|-----------------------------------------|-----------------------------------------------------------------|
| `docker compose up -d`                  | Start all containers in the background                          |
| `docker compose ps`                     | Show container status                                           |
| `docker compose config`                 | Validate and print the resolved configuration                   |
| `docker compose logs -f thingsboard-ce` | Follow the ThingsBoard logs                                     |
| `docker compose stop`                   | Stop containers (data is kept)                                  |
| `docker compose start`                  | Start stopped containers again                                  |
| `docker compose down`                   | Stop and remove containers and networks (data volumes are kept) |
| `docker compose down -v`                | **Danger:** also deletes the volumes, i.e. all data             |

---

## Accessing the Dashboard

Open the ThingsBoard web UI: **http://localhost:8080**

### Default accounts

| Role                 | Email                      | Password        |
|----------------------|----------------------------|-----------------|
| System administrator | `sysadmin@thingsboard.org` | `iotadmin2026`  |
| Tenant administrator | `tenant@thingsboard.org`   | `iottenant2026` |
| Customer             | `operator@thingsboard.org` | `iotoperator`   |
| Customer             | `viewer@thingsboard.org`   | `iotviewer`     |




### Which account to use

- **System administrator:** manages the platform itself (tenants, system settings). It cannot own devices or dashboards.
- **Tenant administrator:** used for the actual project work – creating devices, dashboards, rule chains and alarms.

All project dashboards are created under the tenant account.

---

## Backup and Export

- **Dashboards, rule chains, widgets:** export as JSON from the ThingsBoard UI and commit them to `dashboards/`, `rule-chains/` and `widgets/`.
- **Full data backup:** back up the Docker volumes used by PostgreSQL and ThingsBoard (see `docker-compose.yml`).

---

## References

- [ThingsBoard documentation](https://thingsboard.io/docs/)
- [ThingsBoard CE on Docker (Windows)](https://thingsboard.io/docs/installation/docker-windows/)

---