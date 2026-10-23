"""Protocolo LoRa do projeto (espelho de firmware/lib/lora_protocol).

Formato do pacote (todos os campos multibyte em little-endian):

    byte 0      net_id
    byte 1      versao (4 bits altos) | tipo (4 bits baixos)
    byte 2      src
    byte 3      dst
    bytes 4-5   seq (uint16)
    byte 6      flags
    byte 7      len (tamanho do payload)
    bytes 8..   payload
    ultimos 2   CRC-16/CCITT-FALSE sobre cabecalho + payload

Ver docs/protocolo-lora.md.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag

PROTOCOL_VERSION = 1
ADDR_GATEWAY = 0x00
ADDR_BROADCAST = 0xFF
HEADER_SIZE = 8
CRC_SIZE = 2
MAX_PAYLOAD = 64


class MsgType(IntEnum):
    JOIN = 0x1
    JOIN_ACCEPT = 0x2
    TELEMETRY = 0x3
    EVENT = 0x4
    CMD_WRITE = 0x5
    CMD_CONFIG = 0x6
    ACK = 0x7
    DIAG = 0x8
    HEARTBEAT = 0x9


class Flags(IntFlag):
    NONE = 0
    ACK_REQ = 0x01
    RETX = 0x02
    ENCRYPTED = 0x04


class ProtocolError(ValueError):
    pass


@dataclass
class Frame:
    net_id: int
    type: MsgType
    src: int
    dst: int
    seq: int
    flags: Flags = Flags.NONE
    payload: bytes = b""
    version: int = PROTOCOL_VERSION


def crc16(data: bytes) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def encode(frame: Frame) -> bytes:
    if len(frame.payload) > MAX_PAYLOAD:
        raise ProtocolError("payload muito longo")
    header = struct.pack(
        "<BBBBHBB",
        frame.net_id,
        ((frame.version & 0x0F) << 4) | (int(frame.type) & 0x0F),
        frame.src,
        frame.dst,
        frame.seq & 0xFFFF,
        int(frame.flags),
        len(frame.payload),
    )
    body = header + frame.payload
    return body + struct.pack("<H", crc16(body))


def decode(data: bytes) -> Frame:
    if len(data) < HEADER_SIZE + CRC_SIZE:
        raise ProtocolError("pacote curto demais")
    net_id, ver_type, src, dst, seq, flags, length = struct.unpack_from("<BBBBHBB", data)
    if length > MAX_PAYLOAD or len(data) != HEADER_SIZE + length + CRC_SIZE:
        raise ProtocolError("tamanho inconsistente")
    (crc,) = struct.unpack_from("<H", data, HEADER_SIZE + length)
    if crc != crc16(data[: HEADER_SIZE + length]):
        raise ProtocolError("CRC invalido")
    version = ver_type >> 4
    if version != PROTOCOL_VERSION:
        raise ProtocolError(f"versao {version} nao suportada")
    try:
        msg_type = MsgType(ver_type & 0x0F)
    except ValueError as exc:
        raise ProtocolError("tipo desconhecido") from exc
    return Frame(
        net_id=net_id,
        type=msg_type,
        src=src,
        dst=dst,
        seq=seq,
        flags=Flags(flags),
        payload=bytes(data[HEADER_SIZE : HEADER_SIZE + length]),
        version=version,
    )


# --- Payloads -------------------------------------------------------------


@dataclass
class Telemetry:
    di: list[int]
    do: list[int]
    ai_mv: list[int] = field(default_factory=list)
    uptime_s: int = 0


def encode_telemetry(t: Telemetry) -> bytes:
    di = sum((1 << i) for i, v in enumerate(t.di) if v)
    do = sum((1 << i) for i, v in enumerate(t.do) if v)
    return struct.pack(f"<BB{len(t.ai_mv)}hI", di, do, *t.ai_mv, t.uptime_s)


def decode_telemetry(payload: bytes, n_di: int, n_do: int) -> Telemetry:
    n_ai = (len(payload) - 6) // 2
    if n_ai < 0 or len(payload) != 6 + 2 * n_ai:
        raise ProtocolError("payload de telemetria invalido")
    di, do, *rest = struct.unpack(f"<BB{n_ai}hI", payload)
    return Telemetry(
        di=[(di >> i) & 1 for i in range(n_di)],
        do=[(do >> i) & 1 for i in range(n_do)],
        ai_mv=list(rest[:-1]),
        uptime_s=rest[-1],
    )


# --- Enquadramento serial (gateway-radio <-> Pi) ---------------------------


def cobs_encode(data: bytes) -> bytes:
    out = bytearray()
    block = bytearray()
    for byte in data:
        if byte == 0:
            out.append(len(block) + 1)
            out += block
            block.clear()
        else:
            block.append(byte)
            if len(block) == 254:
                out.append(255)
                out += block
                block.clear()
    out.append(len(block) + 1)
    out += block
    return bytes(out)


def cobs_decode(data: bytes) -> bytes:
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        code = data[i]
        if code == 0 or i + code > n:
            raise ProtocolError("COBS invalido")
        out += data[i + 1 : i + code]
        i += code
        if code < 255 and i < n:
            out.append(0)
    return bytes(out)
