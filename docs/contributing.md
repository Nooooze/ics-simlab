# Contributor guide

## Start with the contracts

Read the [project README](../README.md),
[architecture](architecture/overview.md), and
[authoritative specifications](../specs/README.md).
The [master context](../specs/00_PROJECT_MASTER_CONTEXT.md) and specifications
01-04 are ground truth. Do not invent addresses, tags, alarm thresholds,
packet offsets, or a CIP write contract. Missing source contracts are
[limitations](known-limitations.md), not opportunities to guess.

## Local Python environment

The [container image](../network/Dockerfile) uses Python 3.12. To reproduce that
runtime locally, install Python 3.12 and create a virtual environment.
PowerShell examples from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -m "not integration"
```

Use the environment's interpreter for subsequent `python` commands. On other
operating systems use the corresponding virtual-environment executable.
No Docker deployment, private dataset, or personal working notes are required
for this self-contained test selection. Some component tests open temporary
loopback sockets and launch bounded local server processes.

## Test organization

| Suite | Coverage | Requirements |
|---|---|---|
| [tests/unit](../tests/unit) | Codec bytes, plant/CSV behavior, PLC components, HMI/API, specs, static Compose configuration, and documentation paths | Development Python dependencies; temporary loopback sockets |
| [tests/integration](../tests/integration) | Ten running services, 65 endpoint aliases, isolation, live protocol access, API/WebSocket, and container replay smoke tests | Running Docker Compose lab |
| [tests/test_phase6_validation.py](../tests/test_phase6_validation.py) | Three isolated adversarial/policy fixtures, passive baseline evidence, and replay verification | Isolated cases use temporary storage; two live-evidence cases run inside attacker through the proof runner |

[pytest.ini](../pytest.ini) discovers these suites and adds the repository root
to Python's import path. Live tests have the registered `integration` marker.
The deployment suite is **not silently skipped** when Docker is unavailable.
Phase 6 also has the registered `handover` marker.

```powershell
python -m pytest -m "not integration"
docker compose up --build -d
python -m pytest tests\integration
python -m pytest
```

The last command runs normal host coverage, explicitly skipping the two
Phase 6 capture-dependent cases unless the proof runner supplies fresh
evidence and the attacker environment. For complete Phases 1-6 proof, use
`./prove_handover.sh` from Bash as described in the
[validation guide](operations/handover-validation.md). It requires all five
attacker cases to execute without skips; missing expected evidence fails.
These cases do not perform live interception, actuator writes, or IDS enforcement.

To focus a change, select the relevant feature-named module, for example:

```powershell
python -m pytest tests\unit\test_codec.py tests\unit\test_specs.py
```

Run pytest after each completed implementation phase and resolve failures
before proceeding. Preserve the exact 54-byte CIP request, 125-byte PLC1
response, 68-tag catalog, and 65-address topology assertions.

## Where changes belong

| Area | Entry points |
|---|---|
| Ground-truth loading and shared encoding | [src/common](../src/common) |
| Physics, persistent state, and CSV input | [src/hil_physics](../src/hil_physics) |
| PLC listeners and closed-loop interlocks | [src/controllers/plc_node.py](../src/controllers/plc_node.py) |
| Network polling | [src/supervisory/hmi_poller.py](../src/supervisory/hmi_poller.py) |
| Historian, alarms, HTTP/WebSocket, operator controls | [src/supervisory/historian.py](../src/supervisory/historian.py) |
| Offline capture generation and replay utility | [src/tools/pcap_replayer.py](../src/tools/pcap_replayer.py) |
| Passive analysis, fixture policy, and handover proof | [src/tools/handover_validation.py](../src/tools/handover_validation.py), [src/tools/handover_proof.py](../src/tools/handover_proof.py) |
| Deployment and interface setup | [docker-compose.yml](../docker-compose.yml), [network](../network) |
| Public explanation and integration guidance | [docs](.), with exact contracts in [specs](../specs) |

The existing `src` and `network` import paths remain stable. Run module CLIs
from the repository root; the default local database is
`data/swat_state.sqlite3`, overridable by `SWAT_STATE_DB` or `--db`.
For focused experiments use a separate database and bounded `--steps` where
supported; do not start a second plant producer against a running lab.

For an extension, obtain an authoritative contract first, update its relevant
specification only through an agreed project change, then wire the producer,
consumer, API, tests, and handover documentation together. Reuse shared codecs
and loaders. Keep physical state distinct from network observations and
surface failures through logging, protocol errors, HTTP errors, or quality.

## Repository hygiene

- Keep all information a contributor or handover team needs tracked in
  purpose-named documentation, not personal notes.
- Put agent prompt drafts, working TODOs, scratch files, build notes, and raw
  source PDFs in the single ignored `.dev-context/` directory.
- Do not read raw PDFs as technical authority; use the corrected specs.
- Local source workbooks are not runtime dependencies. The tracked sample is
  explicitly synthetic; private CSV inputs use ignored `datasets/local/`.
- Generated state, logs, captures, Python caches, and the virtual environment
  remain ignored. The image's build context is allowlisted by
  [.dockerignore](../.dockerignore), excluding personal context/private inputs.
- Do not change specified IPs to work around an unrelated network conflict,
  or add routes that defeat the PCN/RIO isolation contract.

For integration responsibilities, use the
[Group 2 handover](handovers/group-2-cybersecurity.md) and
[Group 3 handover](handovers/group-3-dashboard.md), not an AI resumption prompt.
