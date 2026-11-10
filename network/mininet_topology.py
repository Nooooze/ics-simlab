"""Optional Linux Mininet wrapper for the specified SWaT topology."""

import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import time

from network.interface_plan import interface_plan, primary_addresses
from src.common.specs import load_network_topology


ROOT = Path(__file__).resolve().parents[1]


def _checked(host, *command: str) -> None:
    stdout, stderr, status = host.pexec(list(command))
    if status != 0:
        raise RuntimeError(f"{host.name}: {' '.join(command)} failed: {stderr or stdout}")


def _configure_host(host, role: str, topology: dict) -> None:
    primary = primary_addresses(topology, role)
    interfaces = []
    for index, (network_name, address) in enumerate(primary.items()):
        interface = f"{host.name}-eth{index}"
        prefix = topology["networks"][network_name]["cidr"].split("/")[-1]
        _checked(host, "ip", "address", "replace", f"{address}/{prefix}", "dev", interface)
        interfaces.append({"ifname": interface, "addr_info": [{"local": address}]})
    for action in interface_plan(topology, role, interfaces):
        operation, interface, *arguments = action
        if operation == "ADDRESS":
            _checked(host, "ip", "address", "replace", arguments[0], "dev", interface)
        elif operation == "PROMISC":
            _checked(host, "ip", "link", "set", "dev", interface, "promisc", "on")
        elif operation == "MAC":
            _checked(host, "ip", "link", "set", "dev", interface, "address", arguments[0])
        else:
            raise ValueError(f"Unknown interface operation: {operation}")
    _checked(host, "sysctl", "-w", "net.ipv4.ip_forward=1")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default=sys.executable, help="Python with project dependencies")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "swat_mininet.sqlite3")
    parser.add_argument("--no-services", action="store_true", help="create only the network")
    args = parser.parse_args(argv)
    if sys.platform != "linux" or os.geteuid() != 0:
        parser.error("Mininet requires Linux and root privileges")
    try:
        from mininet.cli import CLI
        from mininet.net import Mininet
        from mininet.node import LinuxBridge
    except ImportError as error:
        parser.error(f"Mininet is not installed: {error}")

    topology = load_network_topology()
    network = Mininet(controller=None, switch=LinuxBridge, build=False)
    pcn = network.addSwitch("pcn")
    rio = network.addSwitch("rio")
    roles = {
        **{f"plc{number}": f"PLC{number}" for number in range(1, 8)},
        "scada_hmi": "SCADA_HMI",
        "historian": "Historian",
        "attacker": "attacker",
    }
    hosts = {}
    for name, role in roles.items():
        host = network.addHost(name, ip=None)
        hosts[name] = host
        network.addLink(host, pcn)
        if role.startswith("PLC"):
            network.addLink(host, rio)
    processes = []
    try:
        network.build()
        network.start()
        for name, role in roles.items():
            _configure_host(hosts[name], role, topology)
        with ExitStack() as stack:
            if not args.no_services:
                log_dir = ROOT / "logs"
                log_dir.mkdir(parents=True, exist_ok=True)
                environment = {**os.environ, "SWAT_STATE_DB": str(args.db.resolve())}

                def start(host_name: str, label: str, *command: str) -> None:
                    output = stack.enter_context((log_dir / f"mininet-{label}.log").open("a"))
                    processes.append(
                        hosts[host_name].popen(
                            [args.python, "-m", *command],
                            cwd=str(ROOT),
                            env=environment,
                            stdout=output,
                            stderr=subprocess.STDOUT,
                        )
                    )

                start("historian", "plant", "src.hil_physics.swat_plant", "--mode", "physics")
                start("historian", "historian", "src.supervisory.historian")
                for number in range(1, 8):
                    start(
                        f"plc{number}",
                        f"plc{number}",
                        "src.controllers.plc_node",
                        "--plc-id",
                        f"PLC{number}",
                    )
                start("scada_hmi", "hmi", "src.supervisory.hmi_poller")
                time.sleep(1.0)
                failed = [process.pid for process in processes if process.poll() is not None]
                if failed:
                    raise RuntimeError(f"Mininet service processes exited at startup: {failed}")
            CLI(network)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        network.stop()


if __name__ == "__main__":
    main()
