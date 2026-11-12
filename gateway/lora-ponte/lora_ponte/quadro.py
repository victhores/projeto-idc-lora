"""Linhas do enlace modem <-> Pi: ``$TIPO,campo,...*CRC``.

Espelho de ``firmware/no-gateway/lib/enlace/quadro.h``. Especificação em
``docs/enlace-modem-pi.md``.
"""

from __future__ import annotations

from typing import List, Optional

MAX_LINHA = 600


def crc16(dados: bytes) -> int:
    """CRC-16/CCITT-FALSE (polinômio 0x1021, início 0xFFFF). b"123456789" -> 0x29B1."""
    crc = 0xFFFF
    for b in dados:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def montar(*campos: object) -> bytes:
    """montar("TX", 7, "42AB") -> b"$TX,7,42AB*1234\\n"."""
    corpo = ",".join(str(c) for c in campos).encode("ascii")
    return b"$" + corpo + b"*%04X\n" % crc16(corpo)


def abrir(linha: bytes) -> Optional[List[str]]:
    """Confere o CRC e devolve os campos, ou None se a linha não for um quadro válido.

    Linhas que não começam com '$' (debug '#', mensagens do bootloader, ruído) dão None.
    """
    linha = linha.rstrip(b"\r\n")
    if len(linha) < 7 or linha[:1] != b"$" or linha[-5:-4] != b"*":
        return None
    try:
        crc_lido = int(linha[-4:], 16)
    except ValueError:
        return None
    corpo = linha[1:-5]
    if crc16(corpo) != crc_lido:
        return None
    try:
        return corpo.decode("ascii").split(",")
    except UnicodeDecodeError:
        return None
