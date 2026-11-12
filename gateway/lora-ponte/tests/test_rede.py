from conftest import Relogio

from lora_ponte import protocolo as p
from lora_ponte.rede import CMD_TENTATIVAS, Rede


class Ambiente:
    def __init__(self):
        self.rel = Relogio()
        self.pub = []        # (subtopico, payload, retido)
        self.tx = []         # bytes
        self.rede = Rede(lambda s, d, r: self.pub.append((s, d, r)), self.tx.append,
                         relogio=self.rel, sorteio=lambda: 0.0)

    def status(self, node=0x1A2B, seq=0, motivo=0, di=0, dout=0, ai=(100, 200)):
        self.rede.quadro_recebido(p.montar_status(p.Status(node, seq, motivo, di, dout, list(ai))),
                                  -70, 8)

    def topicos(self):
        return [s for s, _, _ in self.pub]


def test_telemetria_e_online():
    a = Ambiente()
    a.status(seq=0, motivo=p.MOT_BOOT, di=0b0011, ai=(4950, None))
    assert a.topicos() == ["node/1A2B/status", "node/1A2B/telemetry"]
    assert a.pub[0][1]["online"] is True and a.pub[0][2] is True
    tel = a.pub[1][1]
    assert tel["node"] == "1A2B" and tel["motivo"] == "boot"
    assert tel["di"] == [1, 1, 0, 0] and tel["ai_mv"] == [4950, None]
    assert tel["rssi"] == -70 and tel["perdidos"] == 0
    assert a.tx == []                       # BOOT não pede ACK


def test_ack_da_mudanca_de_di_mesmo_duplicado():
    a = Ambiente()
    a.status(seq=5, motivo=p.MOT_MUDANCA_DI, di=1)
    a.status(seq=5, motivo=p.MOT_MUDANCA_DI, di=1)      # o ACK se perdeu: o nó repetiu
    assert a.tx == [p.montar_ack(0x1A2B, 5)] * 2
    assert a.topicos().count("node/1A2B/telemetry") == 1   # duplicado não é publicado
    assert a.rede.nos[0x1A2B].duplicados == 1


def test_perdidos_e_virada_do_seq():
    a = Ambiente()
    a.status(seq=65534)
    a.status(seq=1)                          # 65535 e 0 se perderam
    assert a.pub[-1][1]["perdidos"] == 2
    a.status(seq=0, motivo=p.MOT_BOOT)       # reinício não conta como perda
    assert a.pub[-1][1]["perdidos"] == 0


def test_offline_depois_de_33_s():
    a = Ambiente()
    a.status(seq=0)
    a.rel.avancar(32)
    a.rede.tick()
    assert a.topicos().count("node/1A2B/status") == 1
    a.rel.avancar(2)
    a.rede.tick()
    assert a.pub[-1] [0] == "node/1A2B/status" and a.pub[-1][1]["online"] is False
    a.status(seq=1)                          # voltou
    assert [d["online"] for s, d, _ in a.pub if s.endswith("/status")] == [True, False, True]


def test_no_retido_vira_offline_se_nao_falar():
    a = Ambiente()
    a.rede.no_retido(0x0042, True)
    a.rel.avancar(40)
    a.rede.tick()
    assert a.pub == [("node/0042/status", a.pub[0][1], True)]
    assert a.pub[0][1]["online"] is False


def test_comando_ok_pelo_dout():
    a = Ambiente()
    a.status(seq=0)
    a.rede.comando(0x1A2B, 0b01, 0b01, cmd_id="abc")
    assert p.decodificar_comando(a.tx[-1])[2:] == (0b01, 0b01)
    a.status(seq=1, motivo=3, dout=0b01)
    ack = [d for s, d, _ in a.pub if s == "node/1A2B/cmd/ack"]
    assert ack and ack[0]["resultado"] == "ok" and ack[0]["id"] == "abc"
    assert not a.rede.cmds


def test_comando_mesclado_e_falha_apos_3_tentativas():
    a = Ambiente()
    a.rede.comando(0x1A2B, 0b01, 0b01, cmd_id=1)
    a.rede.comando(0x1A2B, 0b10, 0b00, cmd_id=2)     # mescla com o pendente
    c = a.rede.cmds[0x1A2B]
    assert (c.mascara, c.valor) == (0b11, 0b01)
    for _ in range(10):
        a.rel.avancar(1.6)
        a.rede.tick()
    acks = [d for s, d, _ in a.pub if s.endswith("cmd/ack")]
    assert [x["id"] for x in acks] == [1, 2]
    assert all(x["resultado"] == "falhou" and x["tentativas"] == CMD_TENTATIVAS for x in acks)
    assert len(a.tx) == 1 + CMD_TENTATIVAS   # 1º envio, e o mesclado recomeçou a contagem


def test_comando_saida_inexistente():
    a = Ambiente()
    a.rede.comando(0x1A2B, 0b100, 0b100, cmd_id=9)
    assert a.tx == [] and a.pub[0][1]["resultado"] == "invalido"


def test_ignora_outros_tipos_e_corrompidos():
    a = Ambiente()
    a.rede.quadro_recebido(p.montar_ack(1, 1), -50, 5)      # ACK de outro gateway
    ruim = bytearray(p.montar_status(p.Status(1, 1, 0, 0, 0, [0, 0])))
    ruim[1] = 1                                             # nó com protocolo v1
    a.rede.quadro_recebido(bytes(ruim), -50, 5)
    assert a.pub == [] and a.rede.outros_tipos == 1 and a.rede.descartados == 1
