import csv
import logging
from pathlib import Path
import subprocess
import sys

import pytest

from src.common.specs import load_tag_catalog
from src.hil_physics import swat_plant
from src.hil_physics.sample_data import write_sample
from src.hil_physics.state import StateStore
from src.hil_physics.swat_plant import CsvReplayer, Plant


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "datasets" / "swat_sample_normal_and_attack.csv"


@pytest.fixture
def store(tmp_path):
    return StateStore(tmp_path / "plant.sqlite3")


def test_initial_state_and_sqlite_persistence(store):
    catalog = load_tag_catalog()
    initial = store.snapshot()
    assert len(initial) == 68
    assert initial == {tag_id: tag["initial_value"] for tag_id, tag in catalog.items()}
    assert initial["LS-602"] == 2
    assert initial["LS-603"] == 2
    assert store.tank_volumes()["T-101"] == pytest.approx(1800 * 520 / 1360)

    store.update_tags({"P-101": 2, "LIT-101": 777.0})
    reopened = StateStore(store.path)
    assert reopened.snapshot()["P-101"] == 2
    assert reopened.snapshot()["LIT-101"] == 777.0
    assert reopened.metadata()["plant_mode"] == "Auto"


def test_physics_pump_valve_flows_and_mass_balance(store):
    plant = Plant(store)
    before = store.snapshot()
    store.update_tags({"MV-101": 2, "MV-201": 2, "P-101": 2})
    after = plant.step()
    assert after["FIT-101"] == pytest.approx(2.5)
    assert after["FIT-201"] == pytest.approx(2.5)
    assert after["LIT-101"] == pytest.approx(before["LIT-101"])
    expected_delta_mm = (2.5 * 1000 / 3600) * (1360 / 1800)
    assert after["LIT-301"] == pytest.approx(before["LIT-301"] + expected_delta_mm)

    store.update_tags({"MV-201": 1})
    assert plant.step()["FIT-201"] == 0.0


def test_tank_bounds_prevent_flow_from_empty_or_into_full(store):
    plant = Plant(store)
    store.update_tank_volumes({"T-101": 1800.0})
    store.update_tags({"MV-101": 2})
    assert plant.step()["FIT-101"] == 0.0
    assert store.tank_volumes()["T-101"] == pytest.approx(1800.0)

    store.update_tank_volumes({"T-101": 0.0})
    store.update_tags({"MV-101": 1, "MV-201": 2, "P-101": 2})
    after = plant.step()
    assert after["FIT-201"] == 0.0
    assert after["LIT-101"] == 0.0
    assert store.tank_volumes()["T-101"] == 0.0


def test_chemical_consumption_and_unspecified_sensor_dynamics(store):
    store.update_tank_volumes({"T-201": 50.01})
    initial = store.snapshot()
    store.update_tags({"P-201": 2})
    after = Plant(store).step()
    assert store.tank_volumes()["T-201"] == pytest.approx(50.01 - 50 / 3600)
    assert after["LS-201"] == 2
    for tag_id in ("AIT-201", "AIT-202", "AIT-203", "DPIT-301", "PIT-501"):
        assert after[tag_id] == initial[tag_id]


def test_ro_split_and_backwash_are_gated_by_specified_valves(store):
    store.update_tags(
        {"P-401": 2, "P-501": 2, "MV-501": 2, "MV-502": 2, "P-602": 2}
    )
    plant = Plant(store)
    before = store.tank_volumes()
    after = plant.step()
    assert after["FIT-401"] == pytest.approx(2.5)
    assert after["FIT-501"] == pytest.approx(2.0)
    assert after["FIT-502"] == pytest.approx(1.1)
    assert after["FIT-503"] == pytest.approx(0.9)
    assert after["FIT-504"] == pytest.approx(0.3)
    assert after["FIT-601"] == 0.0
    assert store.tank_volumes()["T-601"] == pytest.approx(before["T-601"] + 1.1 * 1000 / 3600)

    store.update_tags({"MV-301": 2, "MV-501": 1})
    after = plant.step()
    assert after["FIT-601"] == pytest.approx(2.5)
    assert after["FIT-501"] == 0.0


def test_invalid_state_updates_are_atomic(store):
    before = store.snapshot()
    with pytest.raises(ValueError, match="state code"):
        store.update_tags({"LIT-101": 400.0, "P-101": 3})
    assert store.snapshot() == before
    with pytest.raises(ValueError, match="tank capacity"):
        store.update_tank_volumes({"T-101": 1801.0})
    with pytest.raises(ValueError, match="Unknown tag"):
        store.update_tags({"not-a-specified-tag": 1})


def test_generated_sample_has_300_rows_and_all_specified_columns(tmp_path):
    generated = tmp_path / "sample.csv"
    write_sample(generated)
    assert generated.read_bytes() == SAMPLE.read_bytes()
    with generated.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
    expected = [tag["dataset_column"] for tag in load_tag_catalog().values()]
    assert reader.fieldnames == ["Timestamp", *expected, "Normal/Attack"]
    assert len(rows) == 300
    assert all(row["Normal/Attack"] == "Normal" for row in rows[:200])
    assert all(row["Normal/Attack"] == "Attack" for row in rows[200:])
    assert float(rows[200]["LIT101"]) == 420.0


def test_sample_replay_maps_columns_and_preserves_attack_labels(store):
    replayer = CsvReplayer(store, SAMPLE)
    try:
        for _ in range(201):
            assert replayer.step()
        assert store.snapshot()["LIT-101"] == 420.0
        assert store.metadata()["status"] == "Attack"
        assert store.metadata()["timestamp"] == "2026-11-10T16:03:20Z"
        for _ in range(99):
            assert replayer.step()
        assert not replayer.step()
    finally:
        replayer.close()


def test_june_2020_csv_export_headers_and_partial_data_are_reported(store, tmp_path, caplog):
    csv_path = tmp_path / "june_export.csv"
    csv_path.write_text(
        "t_stamp,LIT101.Pv,MV101.Status,LS201.Alarm,P1_STATE\n"
        "6/22/20 10:00:00,695.2841,2,Inactive,3\n"
        "6/22/20 10:00:01,700.0,1,Active,3\n",
        encoding="utf-8",
    )
    initial = store.snapshot()
    replayer = CsvReplayer(store, csv_path)
    try:
        with caplog.at_level(logging.WARNING):
            assert replayer.step()
        assert "65 unspecified CSV tags retain their current values" in caplog.text
        assert store.snapshot()["LIT-101"] == pytest.approx(695.2841)
        assert store.snapshot()["MV-101"] == 2
        assert store.snapshot()["LS-201"] == 1
        assert store.snapshot()["P-102"] == initial["P-102"]
        assert replayer.step()
        assert store.snapshot()["LS-201"] == 2
        assert store.metadata()["timestamp"] == "6/22/20 10:00:01"
    finally:
        replayer.close()


def test_replay_rejects_bad_rows_without_partial_updates(store, tmp_path):
    csv_path = tmp_path / "invalid.csv"
    csv_path.write_text("LIT101,MV101\n400,3\n", encoding="utf-8")
    before = store.snapshot()
    replayer = CsvReplayer(store, csv_path)
    try:
        with pytest.raises(ValueError, match="state code"):
            replayer.step()
    finally:
        replayer.close()
    assert store.snapshot() == before


@pytest.mark.parametrize(
    "content, error",
    [
        ("other\n1\n", "no specified tag"),
        ("LIT101,LIT-101.Pv\n1,2\n", "multiple columns"),
        ("LIT101\n\n", None),
        ("LIT101\nNaN\n", "Non-finite"),
    ],
)
def test_replay_rejects_invalid_headers_or_values(store, tmp_path, content, error):
    csv_path = tmp_path / "input.csv"
    csv_path.write_text(content, encoding="utf-8")
    replayer = CsvReplayer(store, csv_path)
    try:
        if error is None:
            assert not replayer.step()
        else:
            with pytest.raises(ValueError, match=error):
                replayer.step()
    finally:
        replayer.close()


def test_physics_cli_runs_at_requested_one_second_cadence(tmp_path, monkeypatch):
    clock = [0.0]
    sleeps = []

    def sleep(duration):
        sleeps.append(duration)
        clock[0] += duration

    monkeypatch.setattr(swat_plant.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(swat_plant.time, "sleep", sleep)
    swat_plant.main(
        ["--mode", "physics", "--db", str(tmp_path / "timing.sqlite3"), "--steps", "3"]
    )
    assert sleeps == [1.0, 1.0]


def test_csv_replay_cli_updates_shared_database(tmp_path):
    database = tmp_path / "cli.sqlite3"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.hil_physics.swat_plant",
            "--mode",
            "csv-replay",
            "--csv-file",
            str(SAMPLE),
            "--db",
            str(database),
            "--steps",
            "2",
            "--interval",
            "0.001",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert StateStore(database).metadata()["timestamp"] == "2026-11-10T16:00:01Z"
