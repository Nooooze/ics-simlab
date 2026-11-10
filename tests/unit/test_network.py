from pathlib import Path

import yaml

from network.interface_plan import assignments, interface_plan, primary_addresses
from src.common.specs import load_network_topology


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
SERVICES = {*(f"plc{number}" for number in range(1, 8)), "scada_hmi", "historian", "attacker"}


def test_compose_matches_specified_networks_and_container_capabilities():
    topology = load_network_topology()
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    assert set(compose["services"]) == SERVICES
    for service in compose["services"].values():
        assert set(service["cap_add"]) == {"NET_ADMIN", "NET_RAW"}
        assert str(service["sysctls"]["net.ipv4.ip_forward"]) == "1"
    assert compose["networks"]["pcn_net"]["ipam"]["config"][0]["subnet"] == topology["networks"]["pcn"]["cidr"]
    assert compose["networks"]["rio_net"]["ipam"]["config"][0]["subnet"] == topology["networks"]["rio"]["cidr"]
    assert compose["networks"]["pcn_net"]["internal"] is True
    assert compose["networks"]["rio_net"]["internal"] is True
    assert not compose["networks"]["host_access"].get("internal", False)
    assert {
        name for name, service in compose["services"].items()
        if "host_access" in service["networks"]
    } == {"historian"}
    assert "ipv4_address" not in compose["services"]["historian"]["networks"]["host_access"]
    assert compose["services"]["historian"]["ports"] == ["127.0.0.1:8000:8000"]
    for number in range(1, 8):
        service = compose["services"][f"plc{number}"]
        assert service["networks"]["pcn_net"]["ipv4_address"] == topology["primary_container_ips"][f"PLC{number}"]
        rio_primary = next(
            endpoint["ip"]
            for endpoint in topology["endpoints"]
            if endpoint["name"] == f"PLC{number}_RIO_Primary"
        )
        assert service["networks"]["rio_net"]["ipv4_address"] == rio_primary
    assert compose["services"]["attacker"]["networks"]["pcn_net"]["ipv4_address"] == topology["simulation_infrastructure"]["attacker"]["ip"]
    assert set(compose["services"]["attacker"]["networks"]) == {"pcn_net"}
    assert not any("swat_state:" in volume for volume in compose["services"]["attacker"]["volumes"])


def test_compose_builds_from_the_repository_root_and_preserves_bind_mounts():
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    for service in compose["services"].values():
        build = service["build"]
        assert build["target"] == "runtime"
        context = (COMPOSE.parent / build["context"]).resolve()
        assert context == ROOT
        assert (context / build["dockerfile"]).is_file()
        assert service["image"] == "iot-simlab-swat:local"
    assert compose["services"]["historian"]["volumes"] == [
        "swat_state:/app/data",
        "./logs:/app/logs",
        "./datasets:/app/datasets:ro",
    ]
    assert compose["services"]["attacker"]["volumes"] == [
        "./datasets:/app/datasets:ro",
        "./verification:/app/verification",
    ]
    assert (ROOT / "datasets" / "swat_sample_normal_and_attack.csv").is_file()


def test_interface_assignments_cover_65_documented_ips_and_the_separate_attacker():
    topology = load_network_topology()
    roles = [*(f"PLC{number}" for number in range(1, 8)), "SCADA_HMI", "Historian", "attacker"]
    all_addresses = []
    for role in roles:
        selected = assignments(topology, role)
        all_addresses.extend(address for addresses in selected.values() for address in addresses)
        primary = primary_addresses(topology, role)
        interfaces = [
            {"ifname": f"eth{index}", "addr_info": [{"local": address}]}
            for index, address in enumerate(primary.values())
        ]
        plan = interface_plan(topology, role, interfaces)
        assert sum(action[0] == "ADDRESS" for action in plan) == sum(map(len, selected.values()))
        assert sum(action[0] == "PROMISC" for action in plan) == len(primary)
        if role in {"PLC1", "SCADA_HMI"}:
            assert any(action[0] == "MAC" for action in plan)
    documented = {endpoint["ip"] for endpoint in topology["endpoints"]}
    attacker = topology["simulation_infrastructure"]["attacker"]["ip"]
    assert len(documented) == 65
    assert len(all_addresses) == len(set(all_addresses))
    assert set(all_addresses) == documented | {attacker}
    assert attacker not in documented
