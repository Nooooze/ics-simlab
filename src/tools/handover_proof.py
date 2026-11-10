"""Run the in-scope handover checks and write evidence without live attack traffic."""

import argparse
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
from pathlib import Path
import subprocess
import sys
from typing import Any
import uuid
from xml.etree import ElementTree

from src.common.specs import load_network_topology, load_tag_catalog
from src.tools.handover_validation import GROUP2_SCOPE, KNOWN_LIMITATIONS


LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = {"baseline", "value_modification", "out_of_policy_write", "guard_policy", "replay"}
PHASE_MODULES = {
    "test_codec": "Phase 1 - codec",
    "test_plant": "Phase 2 - plant and CSV",
    "test_plcs": "Phase 3 - PLC components",
    "test_supervisory": "Phase 4 - supervisory/API",
    "test_network": "Phase 5 - topology/deployment",
    "test_specs": "Phase 5 - topology/deployment",
    "test_repository": "Phase 5 - topology/deployment",
    "test_deployment": "Phase 5 - topology/deployment",
    "test_handover_validation": "Phase 6 - validation support",
    "test_handover_proof": "Phase 6 - validation support",
    "test_phase6_validation": "Phase 6 - attacker validation",
}


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    tests: int = 0
    failures: int = 0
    skipped: int = 0


def _finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def junit_checks(path: Path) -> list[Check]:
    cases = ElementTree.parse(path).findall(".//testcase")
    if not cases:
        raise ValueError(f"{path}: no test results were recorded")
    groups: dict[str, list[ElementTree.Element]] = {}
    for case in cases:
        module = case.get("classname", "").rsplit(".", 1)[-1]
        if module not in PHASE_MODULES:
            raise ValueError(f"Unmapped test module in proof: {module}")
        groups.setdefault(PHASE_MODULES[module], []).append(case)
    results = []
    for name, entries in groups.items():
        failures = sum(case.find("failure") is not None or case.find("error") is not None for case in entries)
        skipped = sum(case.find("skipped") is not None for case in entries)
        results.append(Check(
            name, failures == skipped == 0,
            f"{len(entries)} tests; {failures} failures/errors; {skipped} skipped",
            len(entries), failures, skipped,
        ))
    return results


def read_address_evidence(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("Address evidence must be a JSON list of endpoint results")
    expected = {endpoint["ip"]: endpoint for endpoint in load_network_topology()["endpoints"]}
    if len(data) != 65 or {row.get("ip") for row in data} != set(expected):
        raise ValueError("Address evidence must cover exactly the 65 documented endpoints")
    for row in data:
        if (
            any(row.get(key) != expected[row["ip"]][key] for key in ("name", "role", "layer", "zone"))
            or not isinstance(row.get("reachable"), bool)
            or not isinstance(row.get("detail"), str)
        ):
            raise ValueError("Invalid endpoint identity or reachability result")
    return data


def read_phase6_evidence(path: Path, run_id: str) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("run_id") != run_id:
        raise ValueError("Phase 6 evidence does not belong to this proof run")
    if data.get("countermeasure_scope") != GROUP2_SCOPE:
        raise ValueError("Phase 6 evidence changed the agreed Group 2 scope boundary")
    scenarios = data.get("scenarios")
    if not isinstance(scenarios, dict) or set(scenarios) != SCENARIOS:
        raise ValueError("Phase 6 must record all five in-scope scenarios")
    if not all(isinstance(value, dict) for value in scenarios.values()):
        raise ValueError("Scenario evidence must contain structured objects")
    tags = scenarios["baseline"].get("tags")
    if (
        not isinstance(tags, list) or len(tags) != 68
        or not all(isinstance(tag, dict) for tag in tags)
        or {tag.get("tag_id") for tag in tags} != set(load_tag_catalog())
        or any(tag.get("quality") != "Good" for tag in tags)
    ):
        raise ValueError("Phase 6 must record every one of the 68 Good-quality tags")
    catalog = load_tag_catalog()
    for tag in tags:
        if (
            tag.get("plc_id") != catalog[tag["tag_id"]]["plc_id"]
            or not _finite_number(tag.get("value"))
            or tag.get("source") not in {"CIP", "Modbus"}
            or not all(isinstance(tag.get(key), str) and tag[key] for key in ("unit", "alarm", "observed_at"))
        ):
            raise ValueError("Invalid live tag observation in Phase 6 evidence")
    capture = scenarios["baseline"].get("capture")
    if (
        not isinstance(capture, dict)
        or capture.get("request_payload_bytes") != 54
        or capture.get("response_payload_bytes") != 125
        or capture.get("response_status_offset") != "0x2e"
        or capture.get("response_status_hex") != "cc 00 00 00"
        or not isinstance(capture.get("matched_exchanges"), int)
        or capture["matched_exchanges"] < 8
    ):
        raise ValueError("Incomplete or invalid baseline packet evidence")
    timing_fields = (
        "observed_span_seconds", "request_interval_median_seconds",
        "response_interval_median_seconds", "latency_min_ms", "latency_median_ms",
        "latency_p95_ms", "latency_max_ms",
    )
    if any(not _finite_number(capture.get(key)) or capture[key] < 0 for key in timing_fields):
        raise ValueError("Baseline evidence must include finite cadence and latency measurements")
    for direction in ("request", "response"):
        count = capture.get(f"{direction}_count")
        intervals = capture.get(f"{direction}_intervals_seconds")
        if (
            not isinstance(count, int) or count < 8
            or not isinstance(intervals, list) or len(intervals) != count - 1
            or any(not _finite_number(value) or value < 0 for value in intervals)
        ):
            raise ValueError("Baseline evidence must include every measured polling interval")
    if scenarios["baseline"].get("attacker_ip") != load_network_topology()["simulation_infrastructure"]["attacker"]["ip"]:
        raise ValueError("Phase 6 ran from an incorrect attacker address")
    for scenario, key in (
        ("value_modification", "live_interception_performed"),
        ("out_of_policy_write", "live_write_performed"),
        ("guard_policy", "live_historian_csv_modified"),
        ("replay", "raw_frame_network_transmission"),
        ("replay", "live_plant_producer_changed"),
    ):
        if scenarios[scenario].get(key) is not False:
            raise ValueError(f"{scenario}: the agreed non-transmitting scope was not preserved")
    if scenarios["replay"].get("frame_bytes_identical") is not True:
        raise ValueError("Baseline replay did not prove byte-identical frame content")
    if scenarios["replay"].get("synthetic_dataset_rows") != 300:
        raise ValueError("Dataset evidence must cover all 300 synthetic rows")
    if scenarios["replay"].get("loopback_cip_reads") != 300:
        raise ValueError("Dataset evidence must include 300 isolated loopback CIP reads")
    return data


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


@dataclass
class Proof:
    run_id: str
    started_at: str
    checks: list[Check] = field(default_factory=list)
    addresses: list[dict[str, Any]] = field(default_factory=list)
    phase6: dict[str, Any] = field(default_factory=dict)
    capture_sha256: str | None = None

    @property
    def complete(self) -> bool:
        measured_phases = {check.name for check in self.checks if check.tests > 0}
        return (
            set(PHASE_MODULES.values()) <= measured_phases
            and len(self.addresses) == 65
            and set(self.phase6.get("scenarios", {})) == SCENARIOS
            and self.phase6.get("run_id") == self.run_id
        )

    @property
    def passed(self) -> bool:
        return self.complete and all(check.passed for check in self.checks)

    def markdown(self, run_relative: str) -> str:
        lines = [
            "# IoT-SimLab handover proof",
            "",
            f"- Run: `{self.run_id}`",
            f"- Started (UTC): {self.started_at}",
            f"- In-scope result: **{'PASS' if self.passed else 'FAIL'}**",
            "- Live plant controls and producer mode are not changed by the validation scenarios.",
            "",
            "## Countermeasure ownership and scope boundary",
            "",
            GROUP2_SCOPE,
            "",
            "`--enable-ids-guard` is not a Group 1 runtime option. Reference-policy",
            "fixture results are not claims of live interception, detection, or blocking.",
            "This is an intentional deliverable boundary, not a failed handover check.",
            "",
            "## Pass/fail checklist",
            "",
            "| Check | Result | Detail |",
            "|---|---|---|",
        ]
        lines.extend(
            f"| {_cell(check.name)} | {'PASS' if check.passed else 'FAIL'} | {_cell(check.detail)} |"
            for check in self.checks
        )
        lines.extend([
            "", "## All 65 documented addresses", "",
            "Probed from dual-homed PLC1; attacker infrastructure is not part of this inventory.",
            "", "| Endpoint | Address | Role | Layer / zone | Reachable |",
            "|---|---|---|---|---|",
        ])
        lines.extend(
            f"| {_cell(row['name'])} | `{row['ip']}` | {_cell(row['role'])} | "
            f"{_cell(row['layer'])} / {_cell(row['zone'])} | {'PASS' if row['reachable'] else 'FAIL'} |"
            for row in self.addresses
        )
        if not self.addresses:
            lines.append("Address evidence was not collected successfully; see the checklist.")
        scenarios = self.phase6.get("scenarios", {})
        baseline = scenarios.get("baseline", {})
        lines.extend([
            "", "## All 68 live tag observations", "",
            "| PLC | Tag | Value | Unit | Alarm | Source | Quality | Observed at |",
            "|---|---|---|---|---|---|---|---|",
        ])
        lines.extend(
            "| " + " | ".join(_cell(tag[key]) for key in (
                "plc_id", "tag_id", "value", "unit", "alarm", "source", "quality", "observed_at",
            )) + " |"
            for tag in baseline.get("tags", [])
        )
        if not baseline:
            lines.append("Tag evidence was not collected successfully; see the checklist.")
        lines.extend([
            "", "## Passive PCAP and polling latency", "",
            "- Capture point: HMI PCN interface, selected by its specified IP, not the attacker's switch visibility.",
            "- Capture window: 10 seconds; application-message span is measured separately below.",
            "- Baseline: [swat_baseline_capture.pcap](swat_baseline_capture.pcap)",
            f"- SHA-256: `{self.capture_sha256 or 'capture unavailable'}`",
        ])
        capture = baseline.get("capture", {})
        for key in (
            "request_count", "response_count", "matched_exchanges", "observed_span_seconds",
            "request_payload_bytes", "response_payload_bytes", "response_status_offset", "response_status_hex",
            "request_interval_median_seconds", "response_interval_median_seconds",
            "latency_min_ms", "latency_median_ms", "latency_p95_ms", "latency_max_ms",
        ):
            if key in capture:
                lines.append(f"- `{key}`: {_cell(capture[key])}")
        lines.extend([
            "- Every request and response interval must be 0.6-1.4 seconds; medians must be 0.8-1.2 seconds.",
            "- Latency is HMI request-to-response completion time from capture timestamps, not dashboard rendering latency.",
            "- TCP segments are reassembled; retransmissions are deduplicated and gaps/conflicts fail validation.",
            "", "## Isolated scenarios and replay", "",
        ])
        for name in ("value_modification", "out_of_policy_write", "guard_policy", "replay"):
            lines.extend([f"### {name.replace('_', ' ').title()}", ""])
            if name in scenarios:
                for key, value in scenarios[name].items():
                    if key != "countermeasure_scope":
                        lines.append(f"- `{key}`: {_cell(value)}")
            else:
                lines.append("Scenario evidence was not collected successfully; see the checklist.")
            lines.append("")
        lines.extend([
            "CSV replay uses a temporary database and an isolated localhost PLC. All 300",
            "rows are checked through normal loopback CIP reads and synthetic PCAP content.",
            "The live plant producer is not switched. Baseline replay goes to an in-memory",
            "sink and proves byte-accurate dataset/training content, **not an interactive TCP session**.",
            "",
            f"The two fixture `Attack` rows are in [{run_relative}/guard_policy_fixture.csv]"
            f"({run_relative}/guard_policy_fixture.csv), not in the live Historian CSV.",
            "",
            "## Known limitations",
            "",
            *(f"- {limitation}" for limitation in KNOWN_LIMITATIONS),
            "",
            "## Detailed evidence",
            "",
            f"- [Host Phases 1-5 and validation-support JUnit]({run_relative}/host-tests.xml)",
            f"- [Attacker Phase 6 JUnit]({run_relative}/phase6-tests.xml)",
            f"- [Phase 6 measurements and fixture results]({run_relative}/phase6_evidence.json)",
            f"- [Run logs]({run_relative}/)",
            "- [Machine-readable proof](handover_proof_report.json)",
            "",
        ])
        return "\n".join(lines)


class ProofRunner:
    def __init__(self, root: Path = ROOT):
        self.root = root.resolve()
        self.output = self.root / "verification"
        started = datetime.now(timezone.utc)
        run_id = started.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        self.run_dir = self.output / "handover" / run_id
        self.run_dir.mkdir(parents=True, exist_ok=False)
        self.proof = Proof(run_id, started.isoformat())
        self.command_index = 0

    def compose(self, *arguments: str, validation: bool = False) -> list[str]:
        command = ["docker", "compose", "-f", str(self.root / "docker-compose.yml")]
        if validation:
            command.extend(["-f", str(self.root / "network" / "docker-compose.validation.yml")])
        return [*command, *arguments]

    def execute(
        self, name: str, command: list[str], *,
        output: Path | None = None, input_data: bytes | None = None, timeout: int = 600,
    ) -> bool:
        self.command_index += 1
        stdout = output or self.run_dir / f"{self.command_index:02d}-stdout.log"
        stderr = self.run_dir / f"{self.command_index:02d}-stderr.log"
        try:
            with stdout.open("wb") as out, stderr.open("wb") as err:
                result = subprocess.run(
                    command, cwd=self.root, input=input_data,
                    stdout=out, stderr=err, timeout=timeout, check=False,
                )
            passed = result.returncode == 0
            detail = f"exit {result.returncode}; logs {stdout.name}, {stderr.name}"
        except (OSError, subprocess.TimeoutExpired) as error:
            passed, detail = False, str(error)
        self.proof.checks.append(Check(name, passed, detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}", flush=True)
        if not passed and stderr.exists():
            diagnostic = stderr.read_text(encoding="utf-8", errors="replace").strip()
            if diagnostic:
                print(diagnostic[-2500:], file=sys.stderr, flush=True)
        return passed

    def add_junit(self, path: Path) -> None:
        try:
            checks = junit_checks(path)
        except (OSError, ValueError, ElementTree.ParseError) as error:
            self.proof.checks.append(Check("JUnit evidence", False, str(error)))
            LOGGER.error("Cannot read JUnit evidence: %s", error)
            return
        self.proof.checks.extend(checks)
        for check in checks:
            print(f"[{'PASS' if check.passed else 'FAIL'}] {check.name}: {check.detail}", flush=True)

    def run(self) -> int:
        helper = (self.root / "src" / "tools" / "handover_validation.py").read_bytes()
        restore_attacker = False
        try:
            started = self.execute(
                "Build/start lab (preserve existing containers)",
                self.compose("up", "--build", "-d", "--no-recreate"),
            )
            if not started:
                return 1
            host_xml = self.run_dir / "host-tests.xml"
            self.execute(
                "Host Phases 1-5 and validation-support tests",
                [sys.executable, "-m", "pytest", "tests/unit", "tests/integration",
                 "-q", "--color=no", f"--junitxml={host_xml}"],
            )
            self.add_junit(host_xml)
            addresses_path = self.run_dir / "address-results.json"
            self.execute(
                "Probe all 65 aliases from PLC1",
                self.compose("exec", "-T", "plc1", "python", "-", "probe-addresses"),
                output=addresses_path, input_data=helper, timeout=90,
            )
            try:
                self.proof.addresses = read_address_evidence(addresses_path)
                self.proof.checks.append(Check(
                    "65-address evidence", all(row["reachable"] for row in self.proof.addresses),
                    f"{sum(row['reachable'] for row in self.proof.addresses)}/65 reachable",
                ))
            except (OSError, ValueError) as error:
                self.proof.checks.append(Check("65-address evidence", False, str(error)))
                LOGGER.error("Cannot validate address evidence: %s", error)
            capture_part = self.run_dir / "baseline.pcap.part"
            captured = self.execute(
                "Capture ten seconds passively at HMI",
                self.compose("exec", "-T", "scada_hmi", "python", "-", "capture", "--seconds", "10"),
                output=capture_part, input_data=helper, timeout=30,
            )
            if not captured:
                return 1
            capture = self.output / "swat_baseline_capture.pcap"
            capture_part.replace(capture)
            self.proof.capture_sha256 = hashlib.sha256(capture.read_bytes()).hexdigest()
            built = self.execute(
                "Build isolated attacker validation target",
                self.compose("build", "attacker", validation=True),
            )
            if not built:
                return 1
            restore_attacker = True
            if not self.execute(
                "Use validation image in the existing attacker role",
                self.compose("up", "-d", "--no-build", "--no-deps", "attacker", validation=True),
            ):
                return 1
            container_dir = f"/app/verification/handover/{self.proof.run_id}"
            phase6_xml = self.run_dir / "phase6-tests.xml"
            self.execute(
                "Phase 6 from attacker 192.168.1.250",
                self.compose(
                    "exec", "-T",
                    "-e", "SWAT_HANDOVER_LIVE=1",
                    "-e", f"SWAT_HANDOVER_RUN_ID={self.proof.run_id}",
                    "-e", f"SWAT_HANDOVER_DIR={container_dir}",
                    "-e", "SWAT_HANDOVER_PCAP=/app/verification/swat_baseline_capture.pcap",
                    "-e", f"SWAT_HANDOVER_PCAP_SHA256={self.proof.capture_sha256}",
                    "attacker", "python", "-m", "pytest", "tests/test_phase6_validation.py",
                    "-q", "--color=no", f"--junitxml={container_dir}/phase6-tests.xml",
                ),
                timeout=120,
            )
            self.add_junit(phase6_xml)
            try:
                self.proof.phase6 = read_phase6_evidence(
                    self.run_dir / "phase6_evidence.json", self.proof.run_id,
                )
                self.proof.checks.append(Check("Complete Phase 6 evidence", True, "5 scenarios and all 68 tags recorded"))
            except (OSError, ValueError) as error:
                self.proof.checks.append(Check("Complete Phase 6 evidence", False, str(error)))
                LOGGER.error("Cannot validate Phase 6 evidence: %s", error)
        finally:
            if restore_attacker:
                self.execute(
                    "Restore the normal attacker runtime image",
                    self.compose("up", "-d", "--no-build", "--no-deps", "attacker"),
                    timeout=90,
                )
            if not self.proof.complete:
                self.proof.checks.append(Check(
                    "Proof completeness", False,
                    "Not all required suites, 65-address results, and five Phase 6 evidence objects completed",
                ))
            report = self.output / "handover_proof_report.md"
            report.write_text(
                self.proof.markdown(self.run_dir.relative_to(self.output).as_posix()),
                encoding="utf-8",
            )
            (self.output / "handover_proof_report.json").write_text(
                json.dumps({**asdict(self.proof), "passed": self.proof.passed}, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"[SCOPE] {GROUP2_SCOPE}", flush=True)
            print(f"Proof report: {report}", flush=True)
        return 0 if self.proof.passed else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(ProofRunner().run())


if __name__ == "__main__":
    main()
