"""Quadros da serial entre o radio do gateway (RadioHead) e o Pi.

Cada quadro vai codificado em COBS e terminado em 0x00 (ver protocol.cobs_encode).
O primeiro byte diz o tipo do quadro:

    radio -> Pi
      0x01 RX        [rssi int16 LE][origem][destino][id][tipo da msg][corpo...]
      0x02 TX_RESULT [ref][ok]
      0x03 READY     [ok]
    Pi -> radio
      0x10 TX        [ref][destino][confiavel][tipo da msg][corpo...]

Espelha firmware/gateway-radio/src/main.cpp. Ver docs/protocolo-lora.md.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from .protocol import MsgType, ProtocolError

SER_RX = 0x01
SER_TX_RESULT = 0x02
SER_READY = 0x03
SER_TX = 0x10


@dataclass
class RxMessage:
    rssi: int
    src: int
    dst: int
    seq: int  # id da RadioHead (0-255)
    type: MsgType
    body: bytes


@dataclass
class TxResult:
    ref: int
    ok: bool


@dataclass
class Ready:
    ok: bool


def parse_frame(frame: bytes) -> RxMessage | TxResult | Ready:
    """Interpreta um quadro ja decodificado do COBS."""
    if not frame:
        raise ProtocolError("quadro vazio")
    kind = frame[0]
    if kind == SER_RX:
        if len(frame) < 7:
            raise ProtocolError("quadro RX curto demais")
        rssi, src, dst, seq, msg_type = struct.unpack_from("<hBBBB", frame, 1)
        try:
            msg_type = MsgType(msg_type)
        except ValueError as exc:
            raise ProtocolError(f"tipo de mensagem desconhecido: {msg_type}") from exc
        return RxMessage(rssi=rssi, src=src, dst=dst, seq=seq, type=msg_type, body=bytes(frame[7:]))
    if kind == SER_TX_RESULT:
        if len(frame) != 3:
            raise ProtocolError("quadro TX_RESULT invalido")
        return TxResult(ref=frame[1], ok=bool(frame[2]))
    if kind == SER_READY:
        if len(frame) != 2:
            raise ProtocolError("quadro READY invalido")
        return Ready(ok=bool(frame[1]))
    raise ProtocolError(f"tipo de quadro desconhecido: 0x{kind:02x}")


def build_tx(ref: int, dst: int, msg_type: MsgType, body: bytes, reliable: bool = True) -> bytes:
    """Monta um pedido de envio (ainda sem COBS)."""
    return bytes([SER_TX, ref & 0xFF, dst, int(reliable), int(msg_type)]) + body
