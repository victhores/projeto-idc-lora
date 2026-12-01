"""Pacotes LoRa entre nó e gateway (protocolo v2).

Espelho de ``firmware/no-gateway/lib/protocolo/protocolo.h``. Se mudar lá, mude aqui
(o teste ``tests/test_contrato_c.py`` compila o .h e compara os bytes).
Formato descrito em ``docs/protocolo-lora.md``.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import List, Optional

from .quadro import crc16

PROTO_VERSAO = 2
NET_ID = 0x42
N_DI = 4
N_DO = 2
N_AI = 2
AI_ERRO = 0xFFFF

MSG_STATUS = 1
MSG_COMANDO = 2
MSG_ACK = 3
MSG_OTA = 4          # gateway -> nó: atualize para esta imagem (tamanho + SHA-256)
MSG_INFO = 5         # nó -> gateway: versão do firmware e andamento da OTA
MSG_ACK_INFO = 6     # gateway -> nó: recebi o seu INFO

# Eventos do MSG_INFO (EventoInfo em protocolo.h)
INFO_BOOT = 0
INFO_OTA_ACEITA = 1
INFO_OTA_ERRO = 2
INFO_OTA_NOVA = 3
INFO_OTA_VOLTOU = 4
EVENTOS_INFO = {0: "boot", 1: "ota_aceita", 2: "ota_erro", 3: "ota_nova", 4: "ota_voltou"}

# ErroOta em protocolo.h
ERROS_OTA = {0: "ok", 1: "wifi", 2: "http", 3: "tamanho", 4: "espaco", 5: "gravacao",
             6: "sha256", 7: "ocupado", 8: "tempo"}
OTA_CONFIRMAR_S = 5 * 60          # OTA_CONFIRMAR_MS do nó
OTA_PORTA_PADRAO = 8070

MOTIVOS = {
    0: "periodico",
    1: "mudanca_di",
    2: "mudanca_ai",
    3: "resposta_cmd",
    4: "boot",
}
MOT_MUDANCA_DI = 1
MOT_BOOT = 4

# Mesma temporização do protocolo.h
HEARTBEAT_MS = 10_000
HEARTBEAT_JITTER = 2_000
HEARTBEAT_MAX_MS = HEARTBEAT_MS + HEARTBEAT_JITTER // 2
HEARTBEATS_OFFLINE = 3
OFFLINE_S = HEARTBEATS_OFFLINE * HEARTBEAT_MAX_MS / 1000  # ~33 s

_CAB = struct.Struct("<BBBHH")                      # netId, versao, tipo, nodeId, seq
_STATUS = struct.Struct("<BBBHHBBB" + "H" * N_AI + "H")
_COMANDO = struct.Struct("<BBBHHBBH")
_ACK = struct.Struct("<BBBHHH")
_OTA = struct.Struct("<BBBHHI32sH")                 # cab, tamanho, sha256, crc
_INFO = struct.Struct("<BBBHHBB3s4sH")              # cab, evento, erro, fw[3], sha[4], crc

TAM_STATUS = _STATUS.size    # 16
TAM_COMANDO = _COMANDO.size  # 11
TAM_ACK = _ACK.size          # 9
TAM_OTA = _OTA.size          # 45
TAM_INFO = _INFO.size        # 18


@dataclass
class Status:
    node: int
    seq: int
    motivo: int
    di: int        # bits 0..3 = DI1..DI4
    dout: int      # bits 0..1 = estado real de DO1..DO2
    ai_mv: List[Optional[int]]  # None = sensor sem leitura

    @property
    def nome_motivo(self) -> str:
        return MOTIVOS.get(self.motivo, "desconhecido")

    def lista_di(self) -> List[int]:
        return [(self.di >> i) & 1 for i in range(N_DI)]

    def lista_do(self) -> List[int]:
        return [(self.dout >> i) & 1 for i in range(N_DO)]


@dataclass
class Info:
    node: int
    seq: int
    evento: int
    erro: int
    fw: str          # "1.2.0"
    sha: bytes       # 4 primeiros bytes do SHA-256 da OTA a que se refere

    @property
    def nome_evento(self) -> str:
        return EVENTOS_INFO.get(self.evento, "desconhecido")

    @property
    def nome_erro(self) -> str:
        return ERROS_OTA.get(self.erro, f"erro_{self.erro}")


class PacoteInvalido(ValueError):
    pass


def _selar(corpo: bytes) -> bytes:
    return corpo + struct.pack("<H", crc16(corpo))


def tipo_de(dados: bytes) -> Optional[int]:
    return dados[2] if len(dados) >= _CAB.size else None


def decodificar_status(dados: bytes) -> Status:
    if len(dados) != TAM_STATUS:
        raise PacoteInvalido(f"tamanho {len(dados)} (STATUS tem {TAM_STATUS})")
    campos = _STATUS.unpack(dados)
    net, versao, tipo, node, seq, motivo, di, dout = campos[:8]
    ai = list(campos[8:8 + N_AI])
    crc = campos[-1]
    if net != NET_ID:
        raise PacoteInvalido(f"rede 0x{net:02X}")
    if versao != PROTO_VERSAO:
        raise PacoteInvalido(f"versao {versao} (esperada {PROTO_VERSAO})")
    if tipo != MSG_STATUS:
        raise PacoteInvalido(f"tipo {tipo}")
    if crc != crc16(dados[:-2]):
        raise PacoteInvalido("CRC")
    return Status(node, seq, motivo, di, dout, [None if v == AI_ERRO else v for v in ai])


def montar_status(st: Status) -> bytes:
    """Usado pelo simulador e pelos testes (no sistema real, quem monta é o nó)."""
    ai = [AI_ERRO if v is None else v for v in st.ai_mv]
    corpo = _STATUS.pack(NET_ID, PROTO_VERSAO, MSG_STATUS, st.node, st.seq, st.motivo,
                         st.di, st.dout, *ai, 0)[:-2]
    return _selar(corpo)


def montar_comando(node: int, seq: int, mascara: int, valor: int) -> bytes:
    corpo = _COMANDO.pack(NET_ID, PROTO_VERSAO, MSG_COMANDO, node, seq & 0xFFFF,
                          mascara, valor, 0)[:-2]
    return _selar(corpo)


def decodificar_comando(dados: bytes):
    """-> (node, seq, mascara, valor). Usado pelo simulador."""
    if len(dados) != TAM_COMANDO or dados[2] != MSG_COMANDO or crc16(dados[:-2]) != \
            struct.unpack("<H", dados[-2:])[0]:
        raise PacoteInvalido("comando")
    _, _, _, node, seq, mascara, valor, _ = _COMANDO.unpack(dados)
    return node, seq, mascara, valor


def montar_ack(node: int, seq: int, tipo: int = MSG_ACK) -> bytes:
    """ACK de STATUS (MSG_ACK) ou de INFO (MSG_ACK_INFO): o formato é o mesmo."""
    corpo = _ACK.pack(NET_ID, PROTO_VERSAO, tipo, node, seq & 0xFFFF, 0)[:-2]
    return _selar(corpo)


def decodificar_ack(dados: bytes, tipo: int = MSG_ACK):
    """-> (node, seq). Usado pelo simulador."""
    if len(dados) != TAM_ACK or dados[2] != tipo or crc16(dados[:-2]) != \
            struct.unpack("<H", dados[-2:])[0]:
        raise PacoteInvalido("ack")
    _, _, _, node, seq, _ = _ACK.unpack(dados)
    return node, seq


# ---------------------------------------------------------------------- OTA
def montar_ota(node: int, seq: int, tamanho: int, sha256: bytes) -> bytes:
    if len(sha256) != 32:
        raise ValueError("sha256 precisa de 32 bytes")
    corpo = _OTA.pack(NET_ID, PROTO_VERSAO, MSG_OTA, node, seq & 0xFFFF, tamanho,
                      sha256, 0)[:-2]
    return _selar(corpo)


def decodificar_ota(dados: bytes):
    """-> (node, seq, tamanho, sha256). Usado pelo simulador."""
    if len(dados) != TAM_OTA or dados[2] != MSG_OTA or crc16(dados[:-2]) != \
            struct.unpack("<H", dados[-2:])[0]:
        raise PacoteInvalido("ota")
    _, _, _, node, seq, tamanho, sha, _ = _OTA.unpack(dados)
    return node, seq, tamanho, sha


def montar_info(node: int, seq: int, evento: int, fw: str, sha: bytes = b"\0" * 4,
                erro: int = 0) -> bytes:
    """Usado pelo simulador e pelos testes (no sistema real, quem monta é o nó)."""
    fw_b = bytes(int(x) for x in fw.split("."))
    corpo = _INFO.pack(NET_ID, PROTO_VERSAO, MSG_INFO, node, seq & 0xFFFF, evento, erro,
                       fw_b, sha[:4], 0)[:-2]
    return _selar(corpo)


def decodificar_info(dados: bytes) -> Info:
    if len(dados) != TAM_INFO:
        raise PacoteInvalido(f"tamanho {len(dados)} (INFO tem {TAM_INFO})")
    net, versao, tipo, node, seq, evento, erro, fw, sha, crc = _INFO.unpack(dados)
    if net != NET_ID or versao != PROTO_VERSAO or tipo != MSG_INFO:
        raise PacoteInvalido("cabeçalho do INFO")
    if crc != crc16(dados[:-2]):
        raise PacoteInvalido("CRC")
    return Info(node, seq, evento, erro, ".".join(str(b) for b in fw), sha)
