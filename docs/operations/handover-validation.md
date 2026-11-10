# Handover validation and proof

This workflow proves Group 1's network, protocol mapping, observation pipeline,
and isolated attack-surface fixtures. It does not install or claim to validate
a live countermeasure.

> The IDS/anomaly-guard countermeasure is Group 2's deliverable, not Group 1's
> (Networking). This handover proves the network, protocol mapping, and
> attack-surface fixtures are in place and correct; implementing and
> live-validating the countermeasure itself is intentionally left for Group 2
> to build using this testbed.

The [master context](../../specs/00_PROJECT_MASTER_CONTEXT.md) and specifications
01-04 remain ground truth. The requested `192.168.1.101` is the documented
SCADA wireless-client alias, **not** the attacker. The workstation stays at its
specified simulation address, **192.168.1.250**, on the PCN only.

To walk an audience through this proof live, use the
[Networking team presentation](../presentation/networking-team.html). Its demo
slides follow the commands on this page, and its presenter notes explain what
to say while the proof runs.

## Run one proof

Prerequisites:

- The [normal Docker lab prerequisites](running.md#prerequisites-and-startup).
- A host Python environment with [development dependencies](../../requirements-dev.txt),
  installed as described in the [contributor guide](../contributing.md#local-python-environment).
- Bash, including Git Bash on Windows. The script selects an existing Windows
  or Linux `.venv`, then `python3`/`python`; `SWAT_PROOF_PYTHON` overrides it.
- An authorized, otherwise idle lab. Run one proof at a time; the latest report
  and baseline filenames are intentionally fixed.

From the repository root:

```bash
./prove_handover.sh
```

From PowerShell with a standard Git for Windows installation:

```powershell
& 'C:\Program Files\Git\bin\bash.exe' .\prove_handover.sh
```

The [shell wrapper](../../prove_handover.sh) invokes the
[Python orchestrator](../../src/tools/handover_proof.py), which:

1. Builds/starts the normal deployment without recreating existing containers.
   Existing plant state and producer configuration are retained.
2. Runs host unit/component and Docker integration suites covering Phases 1-5,
   plus the Phase 6 support-code regression tests, with JUnit evidence.
3. Probes each of the **65 documented addresses from dual-homed PLC1**.
4. Captures **ten seconds passively from the HMI's PCN interface**. The attacker
   is not assumed to see another pair's switched unicast traffic.
5. Builds the Dockerfile's separate `validation` target, temporarily replaces
   **only the attacker**, and executes all five Phase 6 tests there. No RIO,
   shared-state volume, or Docker socket is added. Normal images omit pytest.
6. Restores the normal attacker image in cleanup, including after validation
   failures, and prints/writes actual pass/fail results.

The capture/probe helper source is provided to existing HMI/PLC1 Python
processes over standard input. Those services do not need restarting merely
to obtain the new helper module. A unique run ID, capture SHA-256, complete
inventories, and nonempty JUnit results prevent old evidence being counted
as a new pass. Unexpected skips or genuine in-scope failures fail the proof.

## What the five Phase 6 tests establish

The suite is [tests/test_phase6_validation.py](../../tests/test_phase6_validation.py).

| Test | Evidence and scope |
|---|---|
| 1. Baseline timing | Passive HMI `192.168.1.100` to PLC1 `192.168.1.10:44818` traffic, HMI source port `49667`, 54-byte requests, exactly 125-byte responses, and `cc 00 00 00` at TCP-payload offset `0x2e`. Reads all 68 healthy live API observations from attacker `.250`. |
| 2. Value modification | An in-memory PLC1 response has `LIT-101` bytes `0x38..0x3b` set to `00 00 d2 43` (420.0 mm). The actual HMI decoder/API path displays 420.0 while an isolated physics database advances beyond 800.0 mm. **No live interception or live producer change.** |
| 3. Out-of-policy write | Direct calls to the Modbus parser in a temporary PLC/database set `MV-101 = 2` and `P-101 = 1` at the specified HH level. Demonstrates the write surface; **no live listener or network write** is used. |
| 4. Guard-policy reference | An offline policy oracle evaluates documented IP/MAC pairs and the proposed 15 mm/s rate limit. It rejects the fixture conditions and writes two `Attack` rows to a separate fixture CSV. **Not a running IDS or proof of live blocking.** |
| 5. Replay | CSV CLI smoke check, all 300 synthetic rows read through a temporary localhost PLC's normal CIP path, synthetic capture content, and byte-identical baseline-frame replay into an in-memory sink. **No raw-frame transmission or live plant mode switch.** |

Baseline TCP data is reassembled across segments, reordered packets, and
identical retransmissions. Conflicting bytes, gaps, failed status, wrong
sizes/ports, or insufficient samples fail. Each request and response interval
must be 0.6-1.4 seconds; its median must be 0.8-1.2 seconds. These are explicit
test tolerances around the specified 1 Hz cadence, not new SWaT specifications.
Request-to-response completion latency must fit the existing one-second
client timeout. A ten-second capture naturally has a shorter first-to-last
message span; both quantities are distinguished in the report.

No Group 1 `--enable-ids-guard` runtime flag exists. The oracle is a fixture
contract for Group 2, not a complete runtime allowlist. It does not choose
every future authorized writer or implement networking enforcement.

## Outputs and interpretation

All generated evidence is gitignored under `verification/`:

| Path | Contents |
|---|---|
| `swat_baseline_capture.pcap` | Requested live passive baseline, not a synthetic capture |
| `handover_proof_report.md` | Human-readable checklist, 65 endpoint rows, 68 tag rows, cadence/latency, fixture/replay results, ownership boundary, and limitations |
| `handover_proof_report.json` | Machine-readable results and measurements |
| `handover/<run-id>/` | Host/attacker JUnit, command logs, address results, Phase 6 evidence, and `guard_policy_fixture.csv` |

The live `logs/swat_live_dataset.csv` is **not modified or relabelled** by these
scenarios. Fixture `Attack` labels prove the fixture logging path, not IDS
detection. A PASS means all in-scope checks passed; the intentionally separate
Group 2 countermeasure is not a failed/omitted Group 1 requirement.

If a proof fails, read its checklist and per-run stdout/stderr logs. Do not
reuse another run's PCAP or add network/state access to force a pass. A
restoration failure is also a failed check; restore the normal attacker with:

```powershell
docker compose up -d --no-build --no-deps attacker
```

Ordinary host pytest runs explicitly skip the two live-capture-dependent
Phase 6 cases unless this orchestrator supplies the evidence and attacker
environment. The other three scenarios remain self-contained. See
[test selection](../contributing.md#test-organization).

## Limits that remain in force

- CIP requests are **54 bytes** and successful PLC1 responses **125 bytes**.
- **Only PLC1** has a documented CIP layout; **no CIP write format exists**
  in the supplied contracts.
- The attacker remains **PCN-only**, without a physical-state mount.
- The **65 documented addresses are primary addresses and aliases on ten
  containers**, not 65 independent devices.
- The sample dataset and generated dataset captures are **synthetic**.
- Baseline replay proves byte-accurate dataset/training content, **not a
  recreated interactive TCP session**.
- The optional **Mininet wrapper remains untested** in live Mininet.
- There is no dashboard UI here; display assertions exercise the shared
  HMI/API observation path, not Group 3's future frontend.

See the complete [known limitations](../known-limitations.md) and
[Group 2 handover](../handovers/group-2-cybersecurity.md).
