"""Derive container interface assignments from the checked-in topology."""

import argparse
import ipaddress
import json
import subprocess
from typing import Any

from src.common.specs import load_network_topology


_SCADA_ENDPOINTS = {
    "SCADA_HMI",
    "SCADA_Wireless_Client",
    "Firewall",
    "PCN_AP",
    "DMZ_AP",
}
_HISTORIAN_ENDPOINTS = {"Historian", "Engineering_Workstation"}


def assignments(topology: dict[str, Any], role: str) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {"pcn": [], "rio": []}
    if role in {f"PLC{number}" for number in range(1, 8)}:
        selected = [
            endpoint for endpoint in topology["endpoints"] if endpoint["name"].startswith(role + "_")
        ]
    elif role == "SCADA_HMI":
        selected = [
            endpoint for endpoint in topology["endpoints"] if endpoint["name"] in _SCADA_ENDPOINTS
        ]
    elif role == "Historian":
        selected = [
            endpoint for endpoint in topology["endpoints"] if endpoint["name"] in _HISTORIAN_ENDPOINTS
        ]
    elif role == "attacker":
        selected = [topology["simulation_infrastructure"]["attacker"]]
    else:
        raise ValueError(f"Unknown network role: {role}")
    if not selected:
        raise ValueError(f"No specified addresses for {role}")
    networks = {
        name: ipaddress.ip_network(data["cidr"])
        for name, data in topology["networks"].items()
    }
    for endpoint in selected:
        address = ipaddress.ip_address(endpoint["ip"])
        matches = [name for name, network in networks.items() if address in network]
        if len(matches) != 1:
            raise ValueError(f"Address {address} must belong to exactly one network")
        result[matches[0]].append(str(address))
    return result


def primary_addresses(topology: dict[str, Any], role: str) -> dict[str, str]:
    if role == "attacker":
        return {"pcn": topology["simulation_infrastructure"]["attacker"]["ip"]}
    primary = {"pcn": topology["primary_container_ips"][role]}
    if role.startswith("PLC"):
        rio = next(
            endpoint["ip"]
            for endpoint in topology["endpoints"]
            if endpoint["name"] == role + "_RIO_Primary"
        )
        primary["rio"] = rio
    return primary


def interface_plan(
    topology: dict[str, Any], role: str, interfaces: list[dict[str, Any]]
) -> list[tuple[str, ...]]:
    desired = assignments(topology, role)
    primary = primary_addresses(topology, role)
    devices = {}
    for network_name, address in primary.items():
        matches = [
            interface["ifname"]
            for interface in interfaces
            if any(info.get("local") == address for info in interface.get("addr_info", []))
        ]
        if len(matches) != 1:
            raise ValueError(f"Cannot find unique interface for {role} {network_name} {address}")
        devices[network_name] = matches[0]
    actions: list[tuple[str, ...]] = []
    for network_name, addresses in desired.items():
        if not addresses:
            continue
        device = devices[network_name]
        prefix = ipaddress.ip_network(topology["networks"][network_name]["cidr"]).prefixlen
        for address in addresses:
            actions.append(("ADDRESS", device, f"{address}/{prefix}"))
        actions.append(("PROMISC", device))
    if role in {"PLC1", "SCADA_HMI"}:
        endpoint_name = "PLC1_PCN_Primary" if role == "PLC1" else "SCADA_HMI"
        endpoint = next(item for item in topology["endpoints"] if item["name"] == endpoint_name)
        actions.append(("MAC", devices["pcn"], endpoint["mac"]))
    return actions


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True)
    args = parser.parse_args(argv)
    result = subprocess.run(
        ["ip", "-j", "-4", "address", "show"],
        check=True,
        capture_output=True,
        text=True,
    )
    for action in interface_plan(load_network_topology(), args.role, json.loads(result.stdout)):
        print("\t".join(action))


if __name__ == "__main__":
    main()
