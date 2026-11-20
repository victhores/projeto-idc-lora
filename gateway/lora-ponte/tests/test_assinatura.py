"""Assinatura dos quadros LoRa: só quem tem a chave entra (e o lora-ponte assina o que sai)."""

import pytest
from conftest import Relogio
from test_ponte import Ambiente, status_hex

from lora_ponte import protocolo as p
from lora_ponte import quadro
from lora_ponte.assinatura import (CHAVE_DEMO, TAM_ASSINATURA, Assinatura, AssinaturaInvalida,
                                   chave_do_texto)
from lora_ponte.rede import Rede
from lora_ponte.simulador import ModemVirtual

INTRUSA = Assinatura(bytes(16))


def test_ida_e_volta_devolve_o_pacote_de_sempre():
    st = p.montar_status(p.Status(0x1A2B, 7, 0, 1, 0, [10, None]))
    q = Assinatura().fechar(st)
    assert len(q) == len(st) + TAM_ASSINATURA
    assert q[0] == p.NET_ID                         # o modem ainda reconhece a rede...
    assert Assinatura().abrir(q) == st              # ...e o lora-ponte recebe o mesmo pacote


def test_chave_errada_ou_byte_mudado_e_recusado():
    cmd = p.montar_comando(0x1A2B, 1, 1, 1)
    with pytest.raises(AssinaturaInvalida):
        Assinatura().abrir(INTRUSA.fechar(cmd))
    q = bytearray(Assinatura().fechar(cmd))
    q[8] ^= 1                                       # valor do comando, com o CRC refeito
    q[-2:] = quadro.crc16(bytes(q[:-2])).to_bytes(2, "little")
    with pytest.raises(AssinaturaInvalida, match="assinatura"):
        Assinatura().abrir(bytes(q))
    with pytest.raises(AssinaturaInvalida):
        Assinatura().abrir(cmd)                     # firmware antigo, sem assinatura


def test_chave_do_texto():
    assert chave_do_texto(CHAVE_DEMO.hex()) == CHAVE_DEMO
    with pytest.raises(ValueError):
        chave_do_texto("abcd")


def test_ponte_ignora_quem_nao_tem_a_chave():
    a = Ambiente(n_canais=1)
    a.hb(0)
    falso = INTRUSA.fechar(p.montar_status(p.Status(0x1A2B, 1, p.MOT_MUDANCA_DI, 1, 0, [0, 0])))
    a.do_modem(0, "RX", 0, -40, 9, falso.hex().upper())
    assert a.canais[0].tx() == []                   # nem ACK
    assert not [s for s, _, _ in a.pub if s.startswith("node/")]
    assert a.ponte.rx_sem_assinatura == 1
    a.do_modem(0, "RX", 1, -60, 7, status_hex(seq=1))   # o nó de verdade continua entrando
    assert sorted(s for s, _, _ in a.pub if s.startswith("node/")) == ["node/1A2B/status", "node/1A2B/telemetry"]
    assert a.ponte.resumo_enlace()["rx_sem_assinatura"] == 1


def test_simulador_com_intruso():
    rel = Relogio()
    para_pi = []
    modem = ModemVirtual(para_pi.append, n_nos=1, semente=1, periodo_di_s=1e9, relogio=rel,
                         intruso=True)
    publicados = []
    rede = Rede(lambda s, d, r: publicados.append(s), lambda dados: None, relogio=rel)
    recusados = 0
    for _ in range(300):                            # 30 s
        rel.avancar(0.1)
        modem.passo()
        for linha in para_pi:
            campos = quadro.abrir(linha.rstrip())
            if campos and campos[0] == "RX":
                try:
                    rede.quadro_recebido(Assinatura().abrir(bytes.fromhex(campos[4])),
                                         int(campos[2]), int(campos[3]))
                except AssinaturaInvalida:
                    recusados += 1
        para_pi.clear()
    assert recusados >= 2                           # o intruso falou...
    assert modem.nos[0].id == 0x1111
    assert "node/1111/telemetry" in publicados      # ...e só o nó de verdade foi ouvido
    assert all(n == 0x1111 for n in rede.nos)
