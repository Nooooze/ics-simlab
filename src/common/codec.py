"""Modbus float32 and Figure 11 connected EtherNet/IP CIP payload codecs."""

from dataclasses import dataclass
import struct
from collections.abc import Mapping


REFERENCE_REQUEST = bytes.fromhex(
    "70 00 1e 00 02 00 16 00 00 00 00 00 00 00 00 00 "
    "00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00 "
    "a1 00 04 00 20 42 b5 ff b1 00 0a 00 8a 07 4c 03 "
    "20 b2 25 00 22 00"
)

REFERENCE_RESPONSE = bytes.fromhex(
    "70 00 65 00 02 00 25 00 00 00 00 00 00 00 00 00 "
    "00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00 "
    "a1 00 04 00 db e8 00 80 b1 00 51 00 78 ed cc 00 "
    "00 00 01 00 00 00 00 00 c5 8e 6d 44 01 00 02 00 "
    "01 00 02 00 0c 00 00 00 40 40 00 00 80 40 00 00 "
    "80 3f 00 00 00 3f 22 00 00 48 44 00 80 89 44 00 "
    "00 fa 43 00 00 7a 43 13 01 00 0b 02 00 01 0b 01 "
    "00 01 01 01 00 00 00 00 03 00 02 00 01"
)

# Only these PLC1 tag offsets are specified in the checked-in protocol contract.
CIP_RESPONSE_FIELDS: dict[str, tuple[int, str]] = {
    "LIT-101": (0x38, "<f"),
    "MV-101": (0x3C, "<H"),
    "P-101": (0x3E, "<H"),
    "P-102": (0x40, "<H"),
    "FIT-101": (0x58, "<f"),
    "FIT-201": (0x5C, "<f"),
}

_ENIP_HEADER = struct.Struct("<HHII8sI")
_CPF_HEADER = struct.Struct("<IHH")
_ITEM_HEADER = struct.Struct("<HH")
_REQUEST_CIP = bytes.fromhex("4c 03 20 b2 25 00 22 00")
_RESPONSE_CIP_HEADER = bytes.fromhex("cc 00 00 00")


@dataclass(frozen=True)
class ConnectedPacket:
    session_handle: int
    sender_context: bytes
    connection_id: int
    sequence: int
    cip_data: bytes


def float32_to_registers(value: float) -> tuple[int, int]:
    """Encode an IEEE-754 little-endian float as low-word-first registers."""
    return struct.unpack("<HH", struct.pack("<f", value))


def registers_to_float32(low_word: int, high_word: int) -> float:
    """Decode low-word-first Modbus registers as a little-endian float32."""
    for word in (low_word, high_word):
        if not isinstance(word, int) or not 0 <= word <= 0xFFFF:
            raise ValueError("Each Modbus register must be a uint16")
    return struct.unpack("<f", struct.pack("<HH", low_word, high_word))[0]


def parse_connected_packet(payload: bytes) -> ConnectedPacket:
    if len(payload) < _ENIP_HEADER.size + _CPF_HEADER.size:
        raise ValueError("Truncated EtherNet/IP header")
    command, length, session, status, context, options = _ENIP_HEADER.unpack_from(
        payload
    )
    if command != 0x70:
        raise ValueError("Expected EtherNet/IP SendUnitData command")
    if len(payload) != _ENIP_HEADER.size + length:
        raise ValueError("EtherNet/IP payload length does not match header")
    if status != 0 or options != 0:
        raise ValueError("EtherNet/IP status or options is nonzero")

    cursor = _ENIP_HEADER.size
    interface, _timeout, item_count = _CPF_HEADER.unpack_from(payload, cursor)
    cursor += _CPF_HEADER.size
    if interface != 0 or item_count != 2:
        raise ValueError("Expected two EtherNet/IP CPF items")
    if len(payload) < cursor + _ITEM_HEADER.size + 4 + _ITEM_HEADER.size:
        raise ValueError("Truncated EtherNet/IP CPF items")
    address_type, address_length = _ITEM_HEADER.unpack_from(payload, cursor)
    cursor += _ITEM_HEADER.size
    if address_type != 0xA1 or address_length != 4:
        raise ValueError("Expected a four-byte connected address item")
    connection_id = struct.unpack_from("<I", payload, cursor)[0]
    cursor += address_length
    data_type, data_length = _ITEM_HEADER.unpack_from(payload, cursor)
    cursor += _ITEM_HEADER.size
    if data_type != 0xB1 or data_length < 2:
        raise ValueError("Expected a connected data item with a sequence")
    if cursor + data_length != len(payload):
        raise ValueError("Connected data item length does not match payload")
    sequence = struct.unpack_from("<H", payload, cursor)[0]
    return ConnectedPacket(
        session_handle=session,
        sender_context=context,
        connection_id=connection_id,
        sequence=sequence,
        cip_data=payload[cursor + 2 :],
    )


def build_cip_request() -> bytes:
    """Build the exact reference Read_Tag request for class 0xb2, instance 0x22."""
    return REFERENCE_REQUEST


def parse_cip_request(payload: bytes) -> ConnectedPacket:
    packet = parse_connected_packet(payload)
    if packet.cip_data != _REQUEST_CIP:
        raise ValueError("Expected CIP Read_Tag service for class 0xb2, instance 0x22")
    return packet


def build_cip_response(
    values: Mapping[str, int | float] | None = None, *, request: bytes | None = None
) -> bytes:
    """Build the reference PLC1 response, optionally replacing specified tag values."""
    payload = bytearray(REFERENCE_RESPONSE)
    if values is not None:
        for tag_id, value in values.items():
            if tag_id not in CIP_RESPONSE_FIELDS:
                raise ValueError(f"No specified CIP response offset for {tag_id}")
            offset, encoding = CIP_RESPONSE_FIELDS[tag_id]
            if encoding == "<H" and (
                not isinstance(value, int) or isinstance(value, bool) or value not in (1, 2)
            ):
                raise ValueError(f"{tag_id} must have state code 1 or 2")
            try:
                struct.pack_into(encoding, payload, offset, value)
            except (struct.error, OverflowError, TypeError) as error:
                raise ValueError(f"Invalid value for {tag_id}: {value!r}") from error
    if request is not None:
        packet = parse_cip_request(request)
        command, length, _session, status, _context, options = _ENIP_HEADER.unpack_from(payload)
        payload[: _ENIP_HEADER.size] = _ENIP_HEADER.pack(
            command, length, packet.session_handle, status, packet.sender_context, options
        )
        sequence_offset = (
            _ENIP_HEADER.size + _CPF_HEADER.size + _ITEM_HEADER.size + 4 + _ITEM_HEADER.size
        )
        struct.pack_into("<H", payload, sequence_offset, packet.sequence)
    return bytes(payload)


def build_cip_service_not_supported(request: bytes) -> bytes:
    packet = parse_connected_packet(request)
    if not packet.cip_data or packet.cip_data[0] & 0x80:
        raise ValueError("Invalid CIP request service")
    response = bytes((packet.cip_data[0] | 0x80, 0, 0x08, 0))
    reference = parse_connected_packet(REFERENCE_RESPONSE)
    data = struct.pack("<H", packet.sequence) + response
    body = (
        _CPF_HEADER.pack(0, 0, 2)
        + _ITEM_HEADER.pack(0xA1, 4)
        + struct.pack("<I", reference.connection_id)
        + _ITEM_HEADER.pack(0xB1, len(data))
        + data
    )
    return _ENIP_HEADER.pack(
        0x70, len(body), packet.session_handle, 0, packet.sender_context, 0
    ) + body


def parse_cip_response(payload: bytes) -> dict[str, int | float]:
    packet = parse_connected_packet(payload)
    if len(payload) != len(REFERENCE_RESPONSE):
        raise ValueError("Expected the 125-byte PLC1 CIP response")
    if packet.cip_data[: len(_RESPONSE_CIP_HEADER)] != _RESPONSE_CIP_HEADER:
        raise ValueError("CIP Read_Tag response failed or has an invalid service")
    return {
        tag_id: struct.unpack_from(encoding, payload, offset)[0]
        for tag_id, (offset, encoding) in CIP_RESPONSE_FIELDS.items()
    }
