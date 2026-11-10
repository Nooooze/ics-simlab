"""Replay PCAP frames or synthesize the documented PLC1 CIP capture from CSV."""

import argparse
from datetime import datetime
import logging
import math
import os
from pathlib import Path
import tempfile
import time
from collections.abc import Callable

from scapy.all import Ether, IP, PcapReader, PcapWriter, Raw, TCP, sendp

from src.common.codec import CIP_RESPONSE_FIELDS, build_cip_request, build_cip_response
from src.common.specs import load_network_topology, load_tag_catalog
from src.hil_physics.swat_plant import iter_csv_rows


LOGGER = logging.getLogger(__name__)


def _capture_time(timestamp: str | None) -> float:
    if timestamp:
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.timestamp()
        except ValueError:
            pass
    LOGGER.warning("CSV timestamp has no unambiguous ISO timezone; using current capture time")
    return time.time()


def csv_to_pcap(csv_path: str | Path, output_path: str | Path, *, interval: float = 1.0) -> int:
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("CSV-to-PCAP interval must be positive and finite")
    catalog = load_tag_catalog()
    topology = load_network_topology()
    endpoints = {endpoint["name"]: endpoint for endpoint in topology["endpoints"]}
    hmi = endpoints["SCADA_HMI"]
    plc = endpoints["PLC1_PCN_Primary"]
    state = {tag_id: tag["initial_value"] for tag_id, tag in catalog.items()}
    request = build_cip_request()
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, prefix=destination.name + ".", suffix=".tmp", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)

    def packet(source, target, sport, dport, seq, ack, flags, payload=b""):
        frame = (
            Ether(src=source["mac"], dst=target["mac"])
            / IP(src=source["ip"], dst=target["ip"])
            / TCP(sport=sport, dport=dport, seq=seq, ack=ack, flags=flags)
        )
        return frame / Raw(payload) if payload else frame

    count = 0
    client_seq = 1
    server_seq = 1
    source_port = 49667
    destination_port = 44818
    first_time = 0.0
    try:
        with PcapWriter(str(temporary_path), sync=True) as writer:
            for values, metadata in iter_csv_rows(csv_path, catalog):
                state.update(values)
                if count == 0:
                    first_time = _capture_time(metadata.get("timestamp"))
                    handshake = [
                        packet(hmi, plc, source_port, destination_port, 0, 0, "S"),
                        packet(plc, hmi, destination_port, source_port, 0, 1, "SA"),
                        packet(hmi, plc, source_port, destination_port, 1, 1, "A"),
                    ]
                    for frame in handshake:
                        frame.time = first_time
                        writer.write(frame)
                response = build_cip_response(
                    {tag_id: state[tag_id] for tag_id in CIP_RESPONSE_FIELDS},
                    request=request,
                )
                timestamp = first_time + count * interval
                outbound = packet(
                    hmi, plc, source_port, destination_port, client_seq, server_seq, "PA", request
                )
                client_seq += len(request)
                inbound = packet(
                    plc, hmi, destination_port, source_port, server_seq, client_seq, "PA", response
                )
                server_seq += len(response)
                outbound.time = timestamp
                inbound.time = timestamp
                writer.write(outbound)
                writer.write(inbound)
                count += 1
            if count == 0:
                raise ValueError(f"{csv_path}: CSV contains no data rows")
            final_ack = packet(
                hmi, plc, source_port, destination_port, client_seq, server_seq, "A"
            )
            final_ack.time = first_time + (count - 1) * interval
            writer.write(final_ack)
        os.replace(temporary_path, destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return count


def replay_pcap(
    pcap_path: str | Path,
    iface: str,
    *,
    interval: float = 1.0,
    sender: Callable = sendp,
    sleeper: Callable[[float], None] = time.sleep,
) -> int:
    if not iface:
        raise ValueError("An output interface is required")
    if not math.isfinite(interval) or interval < 0:
        raise ValueError("Replay interval must be non-negative and finite")
    count = 0
    with PcapReader(str(pcap_path)) as reader:
        for frame in reader:
            if count and interval:
                sleeper(interval)
            sender(frame, iface=iface, verbose=False)
            count += 1
    if count == 0:
        raise ValueError(f"{pcap_path}: PCAP contains no frames")
    return count


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("replay", "csv-to-pcap"), required=True)
    parser.add_argument("--iface")
    parser.add_argument("--pcap", type=Path)
    parser.add_argument("--csv-file", type=Path)
    parser.add_argument("--out-pcap", type=Path)
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.mode == "replay":
        if not args.iface or args.pcap is None:
            parser.error("--iface and --pcap are required for replay")
        count = replay_pcap(args.pcap, args.iface, interval=args.interval)
        LOGGER.info("Replayed %s Ethernet frames", count)
    else:
        if args.csv_file is None or args.out_pcap is None:
            parser.error("--csv-file and --out-pcap are required for csv-to-pcap")
        count = csv_to_pcap(args.csv_file, args.out_pcap, interval=args.interval)
        LOGGER.info("Wrote %s PLC1 request/response pairs", count)


if __name__ == "__main__":
    main()
