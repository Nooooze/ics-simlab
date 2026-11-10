from dataclasses import asdict
import json
import subprocess

import pytest
import yaml

from src.common.specs import load_network_topology, load_tag_catalog
from src.tools import handover_proof
from src.tools.handover_proof import (
    Check,
    GROUP2_SCOPE,
    PHASE_MODULES,
    Proof,
    ProofRunner,
    SCENARIOS,
    junit_checks,
    read_address_evidence,
    read_phase6_evidence,
)


ROOT = handover_proof.ROOT


def address_results():
    return [
        {**endpoint, "reachable": True, "detail": "reply"}
        for endpoint in load_network_topology()["endpoints"]
    ]


def phase6_results(run_id):
    topology = load_network_topology()
    tags = [
        {
            "tag_id": tag_id, "plc_id": tag["plc_id"], "value": tag["initial_value"],
            "unit": tag["unit"], "alarm": "Normal", "source": "Modbus",
            "quality": "Good", "observed_at": "2026-11-10T16:00:00Z",
        }
        for tag_id, tag in load_tag_catalog().items()
    ]
    return {
        "run_id": run_id, "countermeasure_scope": GROUP2_SCOPE,
        "scenarios": {
            "baseline": {
                "tags": tags, "tag_count": 68,
                "attacker_ip": topology["simulation_infrastructure"]["attacker"]["ip"],
                "capture": {
                    "request_count": 10, "response_count": 10,
                    "request_payload_bytes": 54, "response_payload_bytes": 125,
                    "response_status_offset": "0x2e", "response_status_hex": "cc 00 00 00",
                    "matched_exchanges": 10, "observed_span_seconds": 9.003,
                    "request_intervals_seconds": [1.0] * 9,
                    "response_intervals_seconds": [1.0] * 9,
                    "request_interval_median_seconds": 1.0,
                    "response_interval_median_seconds": 1.0,
                    "latency_min_ms": 3.0, "latency_median_ms": 3.0,
                    "latency_p95_ms": 3.0, "latency_max_ms": 3.0,
                },
            },
            "value_modification": {"live_interception_performed": False},
            "out_of_policy_write": {"live_write_performed": False},
            "guard_policy": {"live_historian_csv_modified": False},
            "replay": {
                "raw_frame_network_transmission": False, "frame_bytes_identical": True,
                "synthetic_dataset_rows": 300, "loopback_cip_reads": 300,
                "live_plant_producer_changed": False,
            },
        },
    }


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_address_evidence_requires_the_exact_inventory_and_result_types(tmp_path):
    path = write_json(tmp_path / "addresses.json", address_results())
    assert len(read_address_evidence(path)) == 65
    missing = address_results()[:-1]
    write_json(path, missing)
    with pytest.raises(ValueError, match="exactly the 65"):
        read_address_evidence(path)
    invalid = address_results()
    invalid[0]["reachable"] = "yes"
    write_json(path, invalid)
    with pytest.raises(ValueError, match="reachability"):
        read_address_evidence(path)


@pytest.mark.parametrize("change", [
    "run-id", "missing-scenario", "missing-tag", "bad-quality", "live-write",
    "missing-capture", "missing-latency", "invalid-latency", "missing-intervals",
])
def test_phase6_evidence_cannot_be_stale_incomplete_or_outside_scope(tmp_path, change):
    data = phase6_results("current-run")
    if change == "run-id":
        data["run_id"] = "older-run"
    elif change == "missing-scenario":
        del data["scenarios"]["guard_policy"]
    elif change == "missing-tag":
        data["scenarios"]["baseline"]["tags"].pop()
    elif change == "bad-quality":
        data["scenarios"]["baseline"]["tags"][0]["quality"] = "Stale"
    elif change == "live-write":
        data["scenarios"]["out_of_policy_write"]["live_write_performed"] = True
    elif change == "missing-capture":
        del data["scenarios"]["baseline"]["capture"]
    elif change == "missing-latency":
        del data["scenarios"]["baseline"]["capture"]["latency_p95_ms"]
    elif change == "invalid-latency":
        data["scenarios"]["baseline"]["capture"]["latency_max_ms"] = float("nan")
    else:
        del data["scenarios"]["baseline"]["capture"]["request_intervals_seconds"]
    path = write_json(tmp_path / "evidence.json", data)
    with pytest.raises(ValueError):
        read_phase6_evidence(path, "current-run")


def test_valid_phase6_evidence_preserves_the_group2_scope_boundary(tmp_path):
    path = write_json(tmp_path / "evidence.json", phase6_results("current-run"))
    evidence = read_phase6_evidence(path, "current-run")
    assert set(evidence["scenarios"]) == SCENARIOS
    assert evidence["countermeasure_scope"] == GROUP2_SCOPE


def test_junit_reports_failures_skips_and_missing_tests_explicitly(tmp_path):
    path = tmp_path / "tests.xml"
    path.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="tests.unit.test_codec" name="ok"/>'
        '<testcase classname="tests.unit.test_plant" name="bad"><failure/></testcase>'
        '<testcase classname="tests.unit.test_plcs" name="skip"><skipped/></testcase>'
        '</testsuite></testsuites>', encoding="utf-8",
    )
    checks = junit_checks(path)
    assert [check.passed for check in checks] == [True, False, False]
    assert checks[1].failures == 1 and checks[2].skipped == 1
    path.write_text("<testsuites/>", encoding="utf-8")
    with pytest.raises(ValueError, match="no test results"):
        junit_checks(path)


def test_proof_never_calls_partial_success_a_pass():
    proof = Proof("run", "2026-11-10T16:00:00Z", [Check("Started", True, "ok")])
    assert not proof.passed
    assert "In-scope result: **FAIL**" in proof.markdown("handover/run")
    assert GROUP2_SCOPE in proof.markdown("handover/run")
    assert "NOT VERIFIED" not in proof.markdown("handover/run")


def test_complete_report_lists_all_addresses_and_tags_without_failing_group2_scope():
    proof = Proof(
        "run", "2026-11-10T16:00:00Z",
        [Check(name, True, "passed", tests=1) for name in set(PHASE_MODULES.values())],
        address_results(), phase6_results("run"), "abc123",
    )
    assert proof.passed
    markdown = proof.markdown("handover/run")
    assert "In-scope result: **PASS**" in markdown
    for row in address_results():
        assert f"`{row['ip']}`" in markdown
    for tag_id in load_tag_catalog():
        assert f"| {tag_id} |" in markdown
    assert GROUP2_SCOPE in markdown
    assert "not an interactive TCP session" in markdown
    assert "not in the live Historian CSV" in markdown
    proof.checks.append(Check("Failed test", False, "failure", tests=1, failures=1))
    assert not proof.passed
    assert asdict(proof)["phase6"]["countermeasure_scope"] == GROUP2_SCOPE


def test_validation_image_override_changes_only_the_attacker():
    base = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    override = yaml.safe_load(
        (ROOT / "network" / "docker-compose.validation.yml").read_text(encoding="utf-8")
    )
    assert set(override["services"]) == {"attacker"}
    assert override["services"]["attacker"]["build"]["target"] == "validation"
    assert not ({"networks", "volumes", "cap_add", "sysctls"} & set(override["services"]["attacker"]))
    assert all(service["build"]["target"] == "runtime" for service in base["services"].values())
    dockerfile = (ROOT / "network" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM runtime AS validation" in dockerfile
    assert "COPY tests/test_phase6_validation.py" in dockerfile


def test_command_timeout_is_a_failed_check_with_logs(tmp_path, monkeypatch):
    runner = ProofRunner(tmp_path)

    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(["docker"], 1)

    monkeypatch.setattr(handover_proof.subprocess, "run", timeout)
    assert not runner.execute("timeout fixture", ["docker"], timeout=1)
    assert not runner.proof.checks[-1].passed
    assert (runner.run_dir / "01-stderr.log").is_file()


def test_proof_writes_a_failed_report_if_startup_fails(tmp_path, monkeypatch):
    helper = tmp_path / "src" / "tools" / "handover_validation.py"
    helper.parent.mkdir(parents=True)
    helper.write_text("# fixture", encoding="utf-8")
    runner = ProofRunner(tmp_path)

    def fail(name, _command, **_kwargs):
        runner.proof.checks.append(Check(name, False, "startup fixture failure"))
        return False

    monkeypatch.setattr(runner, "execute", fail)
    assert runner.run() == 1
    report = (runner.output / "handover_proof_report.md").read_text(encoding="utf-8")
    assert "In-scope result: **FAIL**" in report
    assert "startup fixture failure" in report
    assert GROUP2_SCOPE in report


@pytest.mark.parametrize("failed_step", [
    "Use validation image in the existing attacker role",
    "Phase 6 from attacker 192.168.1.250",
])
def test_normal_attacker_is_restored_after_validation_failure(tmp_path, monkeypatch, failed_step):
    helper = tmp_path / "src" / "tools" / "handover_validation.py"
    helper.parent.mkdir(parents=True)
    helper.write_text("# fixture", encoding="utf-8")
    runner = ProofRunner(tmp_path)
    cases = "".join(
        f'<testcase classname="tests.unit.{module}" name="fixture"/>'
        for module in PHASE_MODULES if module != "test_phase6_validation"
    )
    (runner.run_dir / "host-tests.xml").write_text(
        f"<testsuites><testsuite>{cases}</testsuite></testsuites>", encoding="utf-8",
    )
    commands = []

    def execute(name, command, *, output=None, **_kwargs):
        commands.append((name, command))
        if output is not None:
            if output.suffix == ".json":
                write_json(output, address_results())
            else:
                output.write_bytes(b"capture fixture")
        passed = name != failed_step
        runner.proof.checks.append(Check(name, passed, "fixture"))
        return passed

    monkeypatch.setattr(runner, "execute", execute)
    assert runner.run() == 1
    restore_name, restore_command = commands[-1]
    assert restore_name == "Restore the normal attacker runtime image"
    assert restore_command[-5:] == ["up", "-d", "--no-build", "--no-deps", "attacker"]
    assert str(tmp_path / "network" / "docker-compose.validation.yml") not in restore_command
    assert not runner.proof.passed
    report = json.loads((runner.output / "handover_proof_report.json").read_text(encoding="utf-8"))
    assert report["passed"] is False
