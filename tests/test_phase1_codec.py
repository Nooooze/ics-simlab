import math
import re
import struct
from pathlib import Path

import pytest

from src.common.codec import (
    CIP_RESPONSE_FIELDS,
    build_cip_request,
    build_cip_response,
    float32_to_registers,
    parse_cip_request,
    parse_cip_response,
    registers_to_float32,
)
from src.common.specs import load_network_topology, load_register_map, load_tag_catalog


ROOT = Path(__file__).resolve().parents[1]


def reference_packets():
    contract = (ROOT / "specs" / "04_protocol_contract.md").read_text(
        encoding="utf-8"
    )
    blocks = re.findall(r"```text\s*(.*?)```", contract, flags=re.DOTALL)
    return tuple(bytes.fromhex(block) for block in blocks)


@pytest.mark.parametrize("value", [0.0, -0.0, 420.0, -123.5, 950.2307739257812])
def test_float32_modbus_register_round_trip(value):
    low, high = float32_to_registers(value)
    expected = struct.unpack("<f", struct.pack("<f", value))[0]
    assert registers_to_float32(low, high) == expected
    assert struct.pack("<HH", low, high) == struct.pack("<f", value)


def test_float32_attack_bytes_and_ieee_special_values():
    assert struct.pack("<HH", *float32_to_registers(420.0)) == bytes.fromhex(
        "00 00 d2 43"
    )
    assert math.isinf(registers_to_float32(*float32_to_registers(math.inf)))
    assert math.isnan(registers_to_float32(*float32_to_registers(math.nan)))


@pytest.mark.parametrize("words", [(-1, 0), (0, 65536), (1.5, 0)])
def test_reject_invalid_modbus_registers(words):
    with pytest.raises(ValueError, match="uint16"):
        registers_to_float32(*words)


def test_exact_reference_packets_and_cip_request():
    reference_request, reference_response = reference_packets()
    request = build_cip_request()
    response = build_cip_response()
    assert len(request) == 54
    assert len(response) == 125
    assert request == reference_request
    assert response == reference_response
    parsed_request = parse_cip_request(request)
    assert parsed_request.cip_data == bytes.fromhex("4c 03 20 b2 25 00 22 00")


def test_figure_11_offsets_and_values_match_register_map():
    response = build_cip_response()
    layout = load_register_map()["eip_cip_reference_payload"]["offsets"]
    for tag_id, specification in layout.items():
        assert CIP_RESPONSE_FIELDS[tag_id][0] == int(specification["offset"], 16)
    assert response[0x38:0x3C] == bytes.fromhex("c5 8e 6d 44")
    assert struct.unpack_from("<f", response, 0x38)[0] == 950.2307739257812
    assert response[0x3C:0x3E] == b"\x01\x00"
    assert response[0x3E:0x40] == b"\x02\x00"
    assert response[0x40:0x42] == b"\x01\x00"
    parsed = parse_cip_response(response)
    assert parsed["LIT-101"] == 950.2307739257812
    assert (parsed["MV-101"], parsed["P-101"], parsed["P-102"]) == (1, 2, 1)


def test_build_and_parse_cip_response_with_live_values():
    values = {
        "LIT-101": 420.0,
        "MV-101": 2,
        "P-101": 1,
        "P-102": 2,
        "FIT-101": 2.5,
        "FIT-201": 1.25,
    }
    response = build_cip_response(values)
    assert response[0x38:0x3C] == bytes.fromhex("00 00 d2 43")
    assert parse_cip_response(response) == values
    assert len(response) == 125


@pytest.mark.parametrize("values", [{"P-101": 3}, {"MV-101": 2.0}, {"unknown": 1}])
def test_reject_invalid_cip_values(values):
    with pytest.raises(ValueError):
        build_cip_response(values)


@pytest.mark.parametrize(
    "packet, parser",
    [
        (build_cip_request()[:-1], parse_cip_request),
        (build_cip_request() + b"\x00", parse_cip_request),
        (build_cip_response()[:-1], parse_cip_response),
        (b"", parse_cip_response),
    ],
)
def test_reject_truncated_or_overlong_packets(packet, parser):
    with pytest.raises(ValueError):
        parser(packet)


def test_reject_wrong_cip_path_and_unsuccessful_response():
    request = bytearray(build_cip_request())
    request[-1] ^= 1
    with pytest.raises(ValueError, match="class"):
        parse_cip_request(bytes(request))

    response = bytearray(build_cip_response())
    response[0x30] = 1
    with pytest.raises(ValueError, match="CIP"):
        parse_cip_response(bytes(response))


def test_all_tags_and_network_addresses_load_from_ground_truth():
    catalog = load_tag_catalog()
    register_map = load_register_map()
    topology = load_network_topology()
    assert len(catalog) == 68
    assert sum(plc["tag_count"] for plc in register_map["plcs"].values()) == 68
    assert catalog["LIT-101"]["dataset_column"] == "LIT101"
    assert catalog["LIT-101"]["plc_id"] == "PLC1"
    assert len(topology["endpoints"]) == 65
    assert len({endpoint["ip"] for endpoint in topology["endpoints"]}) == 65
