"""Assinatura dos quadros LoRa (prova de conceito).

Espelho de ``firmware/no-gateway/lib/protocolo/assinatura.h`` (o teste
``tests/test_contrato_c.py`` compila o .h e compara os bytes).

Sem assinatura, qualquer rádio LoRa que conheça o protocolo (ele está no GitHub) consegue
mandar um STATUS se passando por um nó, ou um COMANDO que liga as saídas de um nó direto
pelo ar. Com ela, só quem tem a chave monta um quadro que o outro lado aceita.

Formato no ar (o modem do gateway não muda: ele só confere NET_ID no 1º byte e o CRC nos
2 últimos)::

    pacote de sempre, sem o CRC | assinatura (4 bytes) | CRC-16 de tudo antes

    assinatura = HMAC-SHA256(chave, pacote sem o CRC)[:4]

Dentro do lora-ponte nada muda: ``abrir`` devolve o pacote de sempre (com o CRC próprio
dele) e ``fechar`` faz o caminho inverso na hora de transmitir.

Limites, por ser prova de conceito:
- Uma chave para a rede toda (não uma por nó). Quem extrair a chave de um nó assina por todos.
- Não há proteção contra repetição: um quadro gravado no ar e retransmitido depois continua
  válido. O próximo passo seria um contador por nó dentro da parte assinada.
- 4 bytes de assinatura: 1 chance em 4 bilhões de acertar no chute, de sobra para LoRa,
  em que cada tentativa leva dezenas de milissegundos no ar.
"""

from __future__ import annotations

import hashlib
import hmac
import struct

from .quadro import crc16

TAM_ASSINATURA = 4

# Chave de demonstração: a MESMA de assinatura.h. Ela está no GitHub, então não protege nada
# de verdade. Troque pela sua em /etc/lora-ponte.env (LORA_CHAVE) e no include/chave_lora.h
# do firmware do nó.
CHAVE_DEMO = bytes.fromhex("49444320204c6f526120646f20677275")   # "IDC  LoRa do gru"


class AssinaturaInvalida(ValueError):
    pass


def calcular(chave: bytes, corpo: bytes) -> bytes:
    return hmac.new(chave, corpo, hashlib.sha256).digest()[:TAM_ASSINATURA]


def chave_do_texto(texto: str) -> bytes:
    """LORA_CHAVE: 32 dígitos hex (16 bytes)."""
    chave = bytes.fromhex(texto.strip())
    if len(chave) != 16:
        raise ValueError(f"LORA_CHAVE deve ter 32 dígitos hex (16 bytes), tem {len(chave)} bytes")
    return chave


class Assinatura:
    def __init__(self, chave: bytes = CHAVE_DEMO) -> None:
        self.chave = chave

    def fechar(self, pacote: bytes) -> bytes:
        """Pacote de sempre (corpo + CRC) -> quadro assinado para o ar."""
        corpo = pacote[:-2]
        q = corpo + calcular(self.chave, corpo)
        return q + struct.pack("<H", crc16(q))

    def abrir(self, q: bytes) -> bytes:
        """Quadro do ar -> pacote de sempre. AssinaturaInvalida se não foi a nossa chave."""
        if len(q) < 3 + 2 + TAM_ASSINATURA:
            raise AssinaturaInvalida(f"curto demais ({len(q)} bytes)")
        if struct.unpack("<H", q[-2:])[0] != crc16(q[:-2]):
            raise AssinaturaInvalida("CRC")
        corpo, tag = q[:-2 - TAM_ASSINATURA], q[-2 - TAM_ASSINATURA:-2]
        if not hmac.compare_digest(tag, calcular(self.chave, corpo)):
            raise AssinaturaInvalida("assinatura não confere")
        return corpo + struct.pack("<H", crc16(corpo))
