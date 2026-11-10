"""Load and validate the checked-in SWaT specifications."""

import ipaddress
import json
from pathlib import Path
from typing import Any

import yaml


SPEC_DIR = Path(__file__).resolve().parents[2] / "specs"


def load_register_map() -> dict[str, Any]:
    path = SPEC_DIR / "02_plc_register_map.json"
    with path.open(encoding="utf-8") as source:
        register_map = json.load(source)
    if not isinstance(register_map, dict) or not isinstance(
        register_map.get("plcs"), dict
    ):
        raise ValueError(f"Invalid PLC register map: {path}")

    tags: set[str] = set()
    columns: set[str] = set()
    for plc_id, plc in register_map["plcs"].items():
        if plc["tag_count"] != len(plc["tags"]):
            raise ValueError(f"Tag count mismatch for {plc_id}")
        for tag in plc["tags"]:
            tag_id = tag["tag_id"]
            column = tag["dataset_column"]
            if tag_id in tags or column in columns:
                raise ValueError(f"Duplicate tag or dataset column: {tag_id}")
            if column != tag_id.replace("-", ""):
                raise ValueError(f"Invalid dataset column for {tag_id}: {column}")
            if tag["data_type"] not in {"uint16", "float32"}:
                raise ValueError(f"Unsupported data type for {tag_id}")
            tags.add(tag_id)
            columns.add(column)
    if len(tags) != 68:
        raise ValueError(f"Expected 68 tags, found {len(tags)}")
    return register_map


def load_tag_catalog() -> dict[str, dict[str, Any]]:
    """Return all specified tags keyed by tag ID, including their owning PLC."""
    catalog = {}
    for plc_id, plc in load_register_map()["plcs"].items():
        for tag in plc["tags"]:
            catalog[tag["tag_id"]] = {**tag, "plc_id": plc_id}
    return catalog


def load_network_topology() -> dict[str, Any]:
    path = SPEC_DIR / "01_network_topology.yaml"
    with path.open(encoding="utf-8") as source:
        topology = yaml.safe_load(source)
    if not isinstance(topology, dict) or not isinstance(
        topology.get("endpoints"), list
    ):
        raise ValueError(f"Invalid network topology: {path}")

    networks = [
        ipaddress.ip_network(network["cidr"])
        for network in topology["networks"].values()
    ]
    addresses = []
    for endpoint in topology["endpoints"]:
        address = ipaddress.ip_address(endpoint["ip"])
        if not any(address in network for network in networks):
            raise ValueError(f"Endpoint outside specified networks: {address}")
        addresses.append(address)
    if len(addresses) != topology["address_count"] or len(set(addresses)) != len(
        addresses
    ):
        raise ValueError("Topology address count mismatch or duplicate IP address")
    if len(addresses) != 65:
        raise ValueError(f"Expected 65 IP addresses, found {len(addresses)}")
    for name, address in topology["primary_container_ips"].items():
        if ipaddress.ip_address(address) not in addresses:
            raise ValueError(f"Primary address for {name} has no endpoint: {address}")
    infrastructure_addresses: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for name, node in topology.get("simulation_infrastructure", {}).items():
        address = ipaddress.ip_address(node["ip"])
        if node["network"] not in topology["networks"]:
            raise ValueError(f"Unknown network for simulation infrastructure {name}")
        network = ipaddress.ip_network(topology["networks"][node["network"]]["cidr"])
        if address not in network or address in addresses or address in infrastructure_addresses:
            raise ValueError(f"Invalid or duplicate simulation infrastructure address: {address}")
        infrastructure_addresses.add(address)
    return topology


def load_process_graph() -> dict[str, Any]:
    path = SPEC_DIR / "03_physical_process_graph.yaml"
    with path.open(encoding="utf-8") as source:
        graph = yaml.safe_load(source)
    if not isinstance(graph, dict) or not isinstance(graph.get("storage_tanks"), dict):
        raise ValueError(f"Invalid physical process graph: {path}")
    return graph
