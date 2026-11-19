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
MSG_OTA = 4      # gateway -> nó: atualizar firmware / confirmar versão nova
MSG_INFO = 5     # nó -> gateway: versão do firmware e eventos da OTA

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
_OTA = struct.Struct("<BBBHHB3sBH")                 # cab, acao, versao[3], flags, crc
_INFO = struct.Struct("<BBBHHB3shH")                # cab, evento, fw[3], erro, crc

TAM_STATUS = _STATUS.size    # 16
TAM_COMANDO = _COMANDO.size  # 11
TAM_ACK = _ACK.size          # 9
TAM_OTA = _OTA.size          # 14
TAM_INFO = _INFO.size        # 15

# ---------- Atualização remota (docs/ota-firmware.md) ----------
OTA_ATUALIZAR = 1
OTA_CONFIRMAR = 2
OTA_FLAG_FORCAR = 0x01

INFO_PERIODICO = 0
INFO_BOOT = 1
OTA_INICIANDO = 2
OTA_IGNORADO = 3
OTA_FALHOU = 4
OTA_NOVO_BOOT = 5
OTA_ROLLBACK = 6
EVENTOS_INFO = {
    INFO_PERIODICO: "periodico",
    INFO_BOOT: "boot",
    OTA_INICIANDO: "ota_iniciando",
    OTA_IGNORADO: "ota_ignorado",
    OTA_FALHOU: "ota_falhou",
    OTA_NOVO_BOOT: "ota_novo_boot",
    OTA_ROLLBACK: "ota_rollback",
}

# Códigos próprios de erro em OTA_FALHOU. Os outros vêm da HTTPUpdate do ESP32.
ERROS_OTA = {
    1: "firmware sem include/wifi_segredos.h (OTA desligada)",
    2: "nó não conectou no Wi-Fi",
    3: "a versão atual do nó ainda não foi confirmada",
    4: "nó sem partição OTA (tabela de partições)",
    304: "servidor respondeu 'não modificado'",
    404: "arquivo não encontrado no servidor",
    -1: "não conectou no servidor HTTP",
    -11: "servidor parou de responder (timeout)",
    -100: "firmware maior que a partição",
    -101: "servidor não informou o tamanho",
    -102: "arquivo não encontrado no servidor",
    -103: "acesso negado pelo servidor",
    -104: "código HTTP inesperado",
    -105: "MD5 do arquivo não confere",
    -106: "arquivo não é um firmware de ESP32",
    -107: "firmware para outro tamanho de flash",
    -108: "sem partição OTA livre",
}

OTA_PRAZO_CONFIRMAR_S = 180     # mesmo OTA_PRAZO_CONFIRMAR_MS do protocolo.h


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


@dataclass
class Info:
    node: int
    seq: int
    evento: int
    fw: str        # "1.2.3"
    erro: int

    @property
    def nome_evento(self) -> str:
        return EVENTOS_INFO.get(self.evento, "desconhecido")


def versao_bytes(versao: str) -> bytes:
    """ "1.2.3" -> b'\\x01\\x02\\x03'. ValueError se não for maior.menor.correção (0..255)."""
    partes = str(versao).strip().split(".")
    if len(partes) != 3:
        raise ValueError(f"versão {versao!r} não está no formato maior.menor.correção")
    try:
        numeros = [int(x) for x in partes]
    except ValueError:
        raise ValueError(f"versão {versao!r} não está no formato maior.menor.correção")
    if any(n < 0 or n > 255 for n in numeros):
        raise ValueError(f"versão {versao!r}: cada número vai de 0 a 255")
    return bytes(numeros)


def versao_texto(b: bytes) -> str:
    return ".".join(str(x) for x in b)


def montar_ota(node: int, seq: int, acao: int, versao: str, flags: int = 0) -> bytes:
    corpo = _OTA.pack(NET_ID, PROTO_VERSAO, MSG_OTA, node, seq & 0xFFFF, acao,
                      versao_bytes(versao), flags, 0)[:-2]
    return _selar(corpo)


def decodificar_ota(dados: bytes):
    """-> (node, seq, acao, versao, flags). Usado pelo simulador."""
    if len(dados) != TAM_OTA or dados[2] != MSG_OTA or crc16(dados[:-2]) != \
            struct.unpack("<H", dados[-2:])[0]:
        raise PacoteInvalido("ota")
    _, _, _, node, seq, acao, versao, flags, _ = _OTA.unpack(dados)
    return node, seq, acao, versao_texto(versao), flags


def montar_info(info: Info) -> bytes:
    """Usado pelo simulador e pelos testes (no sistema real, quem monta é o nó)."""
    corpo = _INFO.pack(NET_ID, PROTO_VERSAO, MSG_INFO, info.node, info.seq & 0xFFFF,
                       info.evento, versao_bytes(info.fw), info.erro, 0)[:-2]
    return _selar(corpo)


def decodificar_info(dados: bytes) -> Info:
    if len(dados) != TAM_INFO:
        raise PacoteInvalido(f"tamanho {len(dados)} (INFO tem {TAM_INFO})")
    net, versao, tipo, node, seq, evento, fw, erro, crc = _INFO.unpack(dados)
    if net != NET_ID:
        raise PacoteInvalido(f"rede 0x{net:02X}")
    if versao != PROTO_VERSAO:
        raise PacoteInvalido(f"versao {versao} (esperada {PROTO_VERSAO})")
    if tipo != MSG_INFO:
        raise PacoteInvalido(f"tipo {tipo}")
    if crc != crc16(dados[:-2]):
        raise PacoteInvalido("CRC")
    return Info(node, seq, evento, versao_texto(fw), erro)


def montar_ack(node: int, seq: int) -> bytes:
    corpo = _ACK.pack(NET_ID, PROTO_VERSAO, MSG_ACK, node, seq & 0xFFFF, 0)[:-2]
    return _selar(corpo)


def decodificar_ack(dados: bytes):
    """-> (node, seq). Usado pelo simulador."""
    if len(dados) != TAM_ACK or dados[2] != MSG_ACK or crc16(dados[:-2]) != \
            struct.unpack("<H", dados[-2:])[0]:
        raise PacoteInvalido("ack")
    _, _, _, node, seq, _ = _ACK.unpack(dados)
    return node, seq
