# IoT-SimLab

## Codec and reference packet

The shared codec implements low-word-first Modbus float32 conversion and the
EtherNet/IP CIP reference payloads in `specs/04_protocol_contract.md`. The
reference request is 54 bytes and the reference response is 125 bytes; the
response preserves the specified PLC1 tag offsets, including `LIT-101` at
TCP-payload offset `0x38`.

Install dependencies with `python -m pip install -r requirements.txt` and run
the codec checks with `python -m pytest tests/test_phase1_codec.py`.

## Plant simulation and CSV replay

The plant and its consumers share a SQLite database. By default it is
`data/swat_state.sqlite3`; set `SWAT_STATE_DB` or pass `--db` to choose a
different file. Start either one-second mode from the repository root:

```powershell
python -m src.hil_physics.swat_plant --mode physics --dt 1.0
python -m src.hil_physics.swat_plant --mode csv-replay --csv-file datasets/swat_sample_normal_and_attack.csv --interval 1.0
```

CSV replay stops at end-of-file unless `--loop` is supplied. It maps the 68
specified non-hyphenated columns and also recognizes the `.Pv`, `.Status`, and
`.Alarm` suffixes in CSV exports of the supplied June 2020 workbooks. A partial
file emits a warning listing missing tags, whose current values are retained.
Switch alarm text `Active`/`Inactive` maps to the specified `2`/`1` state codes.

The 300-row sample is **synthetic**, not an exact export or a capture of an
iTrust dataset. It uses `Timestamp`, the 68 specified dataset columns, and
`Normal/Attack`; the last 100 rows demonstrate the documented `LIT-101` value
of `420.0`. Generate it again with:

```powershell
python -m src.hil_physics.sample_data --output datasets/swat_sample_normal_and_attack.csv
python -m pytest tests/test_phase2_plant.py
```

The process graph supplies tank mass balance, pump ratings, valve routes, and
RO split fractions, but no chemical-concentration or pressure equations.
Consequently analyzer and pressure readings retain their current values in
physics mode; they can still be supplied by CSV replay. Continuous tank levels
start from the specified readings; chemical tanks start full; switch-only
tanks start at their specified high/low threshold or midway between thresholds
when normal. These are simulation initial-volume assumptions, not measured
values. P1/P3 transfers require their outlet valves, and backwash requires
`MV-301`. RO flow requires an open route on each output branch; feed not
passed into RO and any overflow are outside the modeled storage network.
No independent flow is invented for the UF drain valves.

## PLC servers

Each PLC can be started with, for example:

```powershell
python -m src.controllers.plc_node --plc-id PLC1
```

The daemon serves Modbus-TCP on port `502` and EtherNet/IP CIP on port
`44818`. PLC1 provides the documented CIP read; PLC2–PLC7 and CIP writes
return an explicit service-not-supported response. All published register
addresses are accessible through Modbus; PLC7 has no published tag registers.
In Auto/Start mode the specified interlocks read peer PLCs over Modbus, and
network read failures stop or close the dependent equipment. UF backwash is
latched when the specified high differential-pressure threshold is reached;
the supplied graph does not specify a completion sequence.

## SCADA, historian, and PCAP tools

Install development dependencies with
`python -m pip install -r requirements-dev.txt`. Run the plant and PLC
processes, then start:

```powershell
python -m src.supervisory.hmi_poller
python -m src.supervisory.historian
```

In the specified network the historian serves `GET /api/state`,
`POST /api/control`, and `WS /ws/live` at `192.168.1.200:8000`. The poller
reads PLC1's documented CIP fields and all remaining fields over Modbus; its
observations are stored separately from physical values. The response exposes
per-tag source and quality, and stale or unavailable readings are marked
explicitly. `SetActuator` requires Manual mode. `Stop` and `Reset` issue
Modbus stop/close writes; Reset also clears the IDS flag and the documented
initial `FIT-502` HH latch without resetting tank volumes.

Generate or replay a capture (raw replay requires a suitable interface and
permissions):

```powershell
python -m src.tools.pcap_replayer --mode csv-to-pcap --csv-file datasets/swat_sample_normal_and_attack.csv --out-pcap verification/synthesized_swat.pcap
python -m src.tools.pcap_replayer --mode replay --iface eth0 --pcap verification/synthesized_swat.pcap --interval 1.0
python -m pytest tests/test_phase4_supervisory.py
```

The synthetic capture contains the specified PLC1 CIP layout only. Raw frame
replay does not recreate established TCP sessions.

## Containerized network

Docker Desktop with Linux containers (or Docker Engine on Linux) and Compose
are required. The specified PCN and RIO subnets must not overlap existing
Docker or host networks, and host port 8000 must be free. From the repository
root, build and start the ten containers:

```powershell
docker compose -f network\docker-compose.yml build plc1
docker compose -f network\docker-compose.yml up -d --no-build
docker compose -f network\docker-compose.yml ps
python -m pytest tests\test_phase5_network.py
```

The historian and HIL run together; PLCs, the HMI and the historian share a
Docker-managed SQLite volume. The historian writes
`logs/swat_live_dataset.csv` on the host. The attack container does not mount
the state volume. The HIL defaults to physics mode. To switch it to the bundled
CSV replay, set the following variables in the same shell and recreate the
historian:

```powershell
$env:SWAT_PLANT_MODE = "csv-replay"
$env:SWAT_CSV_FILE = "/app/datasets/swat_sample_normal_and_attack.csv"
docker compose -f network\docker-compose.yml up -d --no-build historian
```

The `datasets` directory is mounted read-only at `/app/datasets`, and replay
loops at 1 Hz. Unset those variables and recreate the historian to return to
physics mode. The shared state volume persists across container recreation.

The API is available at `http://192.168.1.200:8000` to PCN containers and at
`http://127.0.0.1:8000` on the Docker host. The WebSocket is `/ws/live`. A
separate Docker-managed network connects **only** the historian for the
loopback port publication; its dynamically allocated address is not a SWaT
endpoint. The historian has no default outbound route. The API has no
authentication and must not be exposed to untrusted networks.

`pcn_net` and `rio_net` are internal Docker bridges. PLCs have an interface on
each; the attacker is PCN-only at the separately approved simulation address
`192.168.1.250`. Docker's internal-network filtering prevents routing from the
PCN-only attacker into RIO. The 65-address ping test therefore runs from
dual-homed PLC1 and checks the documented endpoint list, not the total number
of Docker-assigned addresses. Secondary, wireless, RIO, and VSD addresses are
IP aliases on the ten containers, not separate device implementations; the
bridges do not reproduce the physical RIO ring or individual ISA99 gateways.
The containers have `NET_ADMIN`/`NET_RAW` for lab experiments and are not a
security boundary suitable for production networks.

For capture and replay, enter the attacker container with
`docker compose -f network\docker-compose.yml exec attacker bash`. Its PCN
interface can be identified with `ip -br -4 addr`; `/app/verification` maps to
the host's `verification` directory. See the protocol contract for the
capture and replay commands. To stop the deployment while retaining its
state volume, run `docker compose -f network\docker-compose.yml down`.

An optional `python -m network.mininet_topology` wrapper is provided for Linux
with Mininet and root privileges. It uses two virtual bridges, not a physical
RIO ring, and has not been live-tested in this Windows/Docker environment.


## Getting started

To make it easy for you to get started with GitLab, here's a list of recommended next steps.

Already a pro? Just edit this README.md and make it your own. Want to make it easy? [Use the template at the bottom](#editing-this-readme)!

## Add your files

* [Create](https://docs.gitlab.com/user/project/repository/web_editor/#create-a-file) or [upload](https://docs.gitlab.com/user/project/repository/web_editor/#upload-a-file) files
* [Add files using the command line](https://docs.gitlab.com/topics/git/add_files/#add-files-to-a-git-repository) or push an existing Git repository with the following command:

```
cd existing_repo
git remote add origin https://git.fh-aachen.de/iot-simlab/iot-simlab.git
git branch -M main
git push -uf origin main
```

## Integrate with your tools

* [Set up project integrations](https://git.fh-aachen.de/iot-simlab/iot-simlab/-/settings/integrations)

## Collaborate with your team

* [Invite team members and collaborators](https://docs.gitlab.com/user/project/members/)
* [Create a new merge request](https://docs.gitlab.com/user/project/merge_requests/creating_merge_requests/)
* [Automatically close issues from merge requests](https://docs.gitlab.com/user/project/issues/managing_issues/#closing-issues-automatically)
* [Enable merge request approvals](https://docs.gitlab.com/user/project/merge_requests/approvals/)
* [Set auto-merge](https://docs.gitlab.com/user/project/merge_requests/auto_merge/)

## Test and Deploy

Use the built-in continuous integration in GitLab.

* [Get started with GitLab CI/CD](https://docs.gitlab.com/ci/quick_start/)
* [Analyze your code for known vulnerabilities with Static Application Security Testing (SAST)](https://docs.gitlab.com/user/application_security/sast/)
* [Deploy to Kubernetes, Amazon EC2, or Amazon ECS using Auto Deploy](https://docs.gitlab.com/topics/autodevops/requirements/)
* [Use pull-based deployments for improved Kubernetes management](https://docs.gitlab.com/user/clusters/agent/)
* [Set up protected environments](https://docs.gitlab.com/ci/environments/protected_environments/)

***

# Editing this README

When you're ready to make this README your own, just edit this file and use the handy template below (or feel free to structure it however you want - this is just a starting point!). Thanks to [makeareadme.com](https://www.makeareadme.com/) for this template.

## Suggestions for a good README

Every project is different, so consider which of these sections apply to yours. The sections used in the template are suggestions for most open source projects. Also keep in mind that while a README can be too long and detailed, too long is better than too short. If you think your README is too long, consider utilizing another form of documentation rather than cutting out information.

## Name
Choose a self-explaining name for your project.

## Description
Let people know what your project can do specifically. Provide context and add a link to any reference visitors might be unfamiliar with. A list of Features or a Background subsection can also be added here. If there are alternatives to your project, this is a good place to list differentiating factors.

## Badges
On some READMEs, you may see small images that convey metadata, such as whether or not all the tests are passing for the project. You can use Shields to add some to your README. Many services also have instructions for adding a badge.

## Visuals
Depending on what you are making, it can be a good idea to include screenshots or even a video (you'll frequently see GIFs rather than actual videos). Tools like ttygif can help, but check out Asciinema for a more sophisticated method.

## Installation
Within a particular ecosystem, there may be a common way of installing things, such as using Yarn, NuGet, or Homebrew. However, consider the possibility that whoever is reading your README is a novice and would like more guidance. Listing specific steps helps remove ambiguity and gets people to using your project as quickly as possible. If it only runs in a specific context like a particular programming language version or operating system or has dependencies that have to be installed manually, also add a Requirements subsection.

## Usage
Use examples liberally, and show the expected output if you can. It's helpful to have inline the smallest example of usage that you can demonstrate, while providing links to more sophisticated examples if they are too long to reasonably include in the README.

## Support
Tell people where they can go to for help. It can be any combination of an issue tracker, a chat room, an email address, etc.

## Roadmap
If you have ideas for releases in the future, it is a good idea to list them in the README.

## Contributing
State if you are open to contributions and what your requirements are for accepting them.

For people who want to make changes to your project, it's helpful to have some documentation on how to get started. Perhaps there is a script that they should run or some environment variables that they need to set. Make these steps explicit. These instructions could also be useful to your future self.

You can also document commands to lint the code or run tests. These steps help to ensure high code quality and reduce the likelihood that the changes inadvertently break something. Having instructions for running tests is especially helpful if it requires external setup, such as starting a Selenium server for testing in a browser.

## Authors and acknowledgment
Show your appreciation to those who have contributed to the project.

## License
For open source projects, say how it is licensed.

## Project status
If you have run out of energy or time for your project, put a note at the top of the README saying that development has slowed down or stopped completely. Someone may choose to fork your project or volunteer to step in as a maintainer or owner, allowing your project to keep going. You can also make an explicit request for maintainers.

Test
