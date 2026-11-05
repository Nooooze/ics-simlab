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
2. [Environment Setup (Windows + WSL2)](#environment-setup-windows--wsl2)
3. [Project Structure](#project-structure)
4. [Installation](#installation)
5. [Daily Usage](#daily-usage)
6. [Accessing the Dashboard](#accessing-the-dashboard)
7. [Backup and Export](#backup-and-export)

---

## Prerequisites

| Tool                                                                    | Purpose                                              |
|-------------------------------------------------------------------------|------------------------------------------------------|
| Windows 10/11 with WSL2 and an Ubuntu distribution (22.04 or 24.04 LTS) | Linux environtment for all Docker work               |
| Docker Engine with the Compose plugin, installed inside Ubuntu          | Runs ThingsBoard and PostgreSQL in containers        |
| Git                                                                     | Version control (GitLab)                             |
| PHPStorm                                                                | Development environment (opens project via WSL path) |

Verify the installation in PowerShell:

```powershell
docker --version
docker compose version
```

---

## Environment Setup (Windows + WSL2)

### 1. WSL2 and Ubuntu (Windows PowerShell)

```powershell
wsl --status
wsl -l -v
wsl --install -d Ubuntu
```

In the Ubuntu terminal, check that systemd is running (Docker's service needs it):

```powershell
systemctl is-system-running 
```

If systemd is not available:

```powershell
echo -e "[boot]\nsystemd=true" | sudo tee /etc/wsl.conf
# then run "wsl --shutdown" in PowerShell and reopen Ubuntu
```

### 2. Install Docker Engine in Ubuntu

Follow the official guide, which is authoritative: https://docs.docker.com/engine/install/ubuntu/. In short:

```powershell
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

```powershell
sudo systemctl status docker     # active (running)
sudo docker run hello-world
```

Allow your user to run Docker without `sudo`, then restrart the WSL:

```powershell
sudo usermod -aG docker $USER
# in PowerShell: wsl --shutdown   – then reopen Ubuntu
docker version
docker compose version
```

### 3. PHPStorm

> Open the project via the WSL path: \\wsl$\Ubuntu\home\<user>\src\<iot-simlab-dashboard>
> Set the terminal to Ubuntu: Settings → Tools → Terminal → Shell path: wsl.exe
> If Git causes problems, point PHPStorm to the Git installed in WSL (Settings → Version Control → Git)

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

### 1. Clone the repository

```powershell
mkdir -p ~/src && cd ~/src
git clone <GITLAB-REPOSITORY-URL>
```

### 2. Configure environment

```powershell
copy .env.example .env
```

Edit `.env` and set your own values.

### 3. Check the configuration (optional)

Prints the final, resolved configuration and reports syntax errors:

```powershell
docker compose config
```

### 4. Initialize the database (first start only)

This creates the database schema and the default accounts. It must be run **once** before the first start.
The container exits automatically when it is finished.

```powershell
docker compose run --rm -e INSTALL_TB=true -e LOAD_DEMO=true thingsboard-ce
```

| Variable          | Meaning                                                                                                                                                                                                                           |
|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `INSTALL_TB=true` | Initializes the database schema and loads built-in assets.                                                                                                                                                                        |
| `LOAD_DEMO=true`  | **With demo data (for learning purpose):** additionally loads a sample tenant account, pre-built dashboards and demo devices. Useful for exploring the platform before deploying to production. Omit it for a clean installation. |

### 5. Start the platform

```powershell
docker compose up -d
```

### 6. Check the status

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
- [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

---