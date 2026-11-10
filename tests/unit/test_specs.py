import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def test_network_topology_has_65_unique_ips():
    topology = yaml.safe_load(
        (ROOT / "specs" / "01_network_topology.yaml").read_text(encoding="utf-8")
    )
    ips = [endpoint["ip"] for endpoint in topology["endpoints"]]

    assert len(ips) == 65
    assert len(set(ips)) == 65
    attacker = topology["simulation_infrastructure"]["attacker"]
    assert attacker["ip"] not in ips
    assert attacker["network"] == "pcn"


def test_register_map_has_68_tags_across_plc1_to_plc6():
    register_map = json.loads(
        (ROOT / "specs" / "02_plc_register_map.json").read_text(encoding="utf-8")
    )
    plcs = register_map["plcs"]

    assert set(plcs) == {f"PLC{i}" for i in range(1, 7)}
    assert sum(plc["tag_count"] for plc in plcs.values()) == 68
    tags = [tag for plc in plcs.values() for tag in plc["tags"]]
    assert len(tags) == 68
    assert len({tag["tag_id"] for tag in tags}) == 68
    assert all(tag["dataset_column"] == tag["tag_id"].replace("-", "") for tag in tags)
