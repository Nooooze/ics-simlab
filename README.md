# IoT-SimLab: SWaT digital twin

IoT-SimLab is a runnable, containerized **digital twin of the iTrust Secure
Water Treatment (SWaT) testbed**, built for the FH Aachen interdisciplinary
coursework project *Simulating Industrial Control Systems*. It models the
six-stage water-treatment process and the industrial network around it.

The project gives three teams a common, repeatable lab:

| Team | Responsibility |
|---|---|
| Group 1 - Networking | Plant simulation, seven simulated PLCs, container networking, SCADA polling, and Historian/API infrastructure |
| Group 2 - Cybersecurity | Controlled lab experiments, traffic analysis, and countermeasure evaluation using the running twin |
| Group 3 - Industrial Interface | An operator dashboard consuming live values, alarms, and control APIs |

This repository contains the shared simulation backend and integration
contracts, **not a finished dashboard or a production industrial deployment**.

## What is included

- A Level 0 HIL-style plant engine: tank mass balance, equipment flows, and
  either physics simulation or CSV replay at a one-second cadence.
- PLC1-PLC6 controlling stages P1-P6, plus a PLC7/SIS placeholder without a
  published tag map.
- Modbus-TCP servers on port `502`, limited EtherNet/IP CIP compatibility on
  port `44818`, and real 1 Hz HMI polling over the PCN.
- A Historian serving all **68 documented tags**, alarm states, data quality,
  operator commands, a live WebSocket, and one-second CSV logging.
- **10 containers**: seven PLCs, an HMI, a combined Historian/HIL service, and
  the PCN-only lab workstation `attacker`. Documented network endpoints are
  represented with primary addresses and IP aliases.
- A synthetic sample dataset, offline capture-generation tooling, component
  and live-deployment tests, and a passive handover proof with isolated fixtures.

## Run the whole lab

Install Docker Desktop in **Linux-container mode**, or Docker Engine on Linux,
with Docker Compose v2 or newer. Host port `8000` must be free, and the
specified `192.168.1.0/24` and `192.168.0.0/24` subnets must not overlap your
host, VPN, or another Docker network. Do not connect this lab to a real plant.

From the repository root, build and start everything with **one command**:

```powershell
docker compose up --build -d
```

Once polling is established:

- Host API: [http://127.0.0.1:8000/api/state](http://127.0.0.1:8000/api/state)
- Interactive API documentation:
  [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- Host WebSocket: `ws://127.0.0.1:8000/ws/live`
- Inside the PCN: `http://192.168.1.200:8000`

Check `docker compose ps` for ten running services. A fresh state starts with
automatic control stopped; use the API's `Start` command with `plant_mode:
Auto` to enable it. There is no dashboard page at the API root.

Stop with `docker compose down`; the named plant-state volume is retained.
See the [operations runbook](docs/operations/running.md) for readiness checks,
operator commands, CSV replay, persistence, and troubleshooting.

**The API is unauthenticated and is published only on host loopback. Keep it
that way.** The privileged lab capabilities are not a production security
boundary.

## Prove the handover

Install the [development dependencies](docs/contributing.md#local-python-environment),
then run from Bash (Git Bash on Windows):

```bash
./prove_handover.sh
```

The runner checks Phases 1-6, captures ten seconds of HMI/PLC1 traffic, and
writes `verification/handover_proof_report.md` and the baseline PCAP.
Phase 6 runs in the PCN-only attacker at `192.168.1.250`. The
[validation guide](docs/operations/handover-validation.md) explains the
65-address/68-tag evidence, temporary validation image, and replay checks.
Adversarial scenarios are **isolated, non-transmitting fixtures**, not live
interception or unauthorized writes. Implementing and live-validating IDS
countermeasures remains Group 2's deliverable.

## Important limits

| Area | Actual behavior |
|---|---|
| CIP packet size | The documented request is **54 bytes** and the PLC1 response is **125 bytes**, measured as TCP payloads. |
| CIP coverage | Only **PLC1** has a documented CIP tag layout. **No CIP write format exists in the supplied specifications**; unsupported reads/services and writes return service-not-supported. |
| Lab workstation | The `attacker` container is **PCN-only**, at the separately specified simulation IP `192.168.1.250`; it has no RIO interface or shared-state mount. |
| Device count | The **65 documented addresses are assigned as primary addresses and aliases on 10 containers**, not 65 independent devices. The attacker IP and Docker infrastructure addresses are additional. |
| Dataset provenance | The bundled 300-row sample is **synthetic**, not an iTrust recording or an exact export of the source workbooks. |
| Mininet | The optional Mininet wrapper is **untested in a live Mininet environment**. Docker Compose is the verified deployment path. |

Chemistry and pressure dynamics, a full physical RIO ring, individual ISA99
gateways/firewalls, vendor PLC firmware, a complete SIS, dashboard UI, and
finished Group 2 live experiments/IDS are outside the implemented scope. See
[known limitations](docs/known-limitations.md) and the
[process model](docs/architecture/process-model.md) before interpreting results.

## Documentation by purpose

| Start here when you need to... | Document |
|---|---|
| Present or learn the networking testbed from zero, with a live-demo script | [Networking team presentation](docs/presentation/networking-team.html) (open in a browser; works offline) |
| Understand zones, containers, and end-to-end data flow | [Architecture and Mermaid diagrams](docs/architecture/overview.md) |
| Understand the water model and its assumptions | [Process model](docs/architecture/process-model.md) |
| Look up Modbus/CIP support and authoritative mappings | [Protocol reference](docs/protocols/README.md) |
| Integrate REST, WebSocket, alarms, and controls | [Historian API](docs/protocols/historian-api.md) |
| Run, stop, inspect, or change simulation mode | [Operations runbook](docs/operations/running.md) |
| Work with CSV inputs and synthetic captures | [Datasets and captures](docs/operations/datasets-and-captures.md) |
| Produce the Phases 1-6 handover proof | [Handover validation](docs/operations/handover-validation.md) |
| Take over cybersecurity integration | [Group 2 handover](docs/handovers/group-2-cybersecurity.md) |
| Build the industrial dashboard | [Group 3 handover](docs/handovers/group-3-dashboard.md) |
| Extend the implementation and run tests | [Contributor guide](docs/contributing.md) |
| Find locked project facts | [Authoritative specifications](specs/README.md) |

The [master context](specs/00_PROJECT_MASTER_CONTEXT.md) and specifications
01-04 are the sole source of truth for addresses, tags, thresholds, protocol
layouts, and schemas. Documentation explains the implementation; it does not
invent missing contracts.

## Repository map

```text
docker-compose.yml     Default whole-lab deployment
network/               Image, entrypoint, address assignment, optional Mininet
src/common/            Spec loaders and wire codecs
src/hil_physics/       Physical state, physics, CSV replay, sample generation
src/controllers/       Simulated PLC servers and interlocks
src/supervisory/       HMI poller, Historian, REST/WebSocket API
src/tools/             Capture-generation and replay utilities
specs/                 Locked, contributor-facing ground truth
datasets/              Tracked synthetic sample and provenance
docs/                  Architecture, protocols, operations, team handovers
tests/unit/            Self-contained unit/component and repository checks
tests/integration/     Checks against the running Docker deployment
tests/test_phase6_validation.py  Attacker handover checks and isolated fixtures
```

Generated state, logs, and captures are ignored. Personal build notes, agent
drafts, original source material, and the old phase checklist live only in the
gitignored `.dev-context/` folder; a fresh checkout does not need them.

For local development, create a Python environment, install
[development requirements](requirements-dev.txt), and run
`python -m pytest -m "not integration"`. After starting Docker Compose,
`python -m pytest` runs the full suite, including live deployment checks.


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
