import json

from conftest import Relogio

from lora_ponte import protocolo as p
from lora_ponte import quadro
from lora_ponte.assinatura import Assinatura
from lora_ponte.canais import Canal
from lora_ponte.ponte import HB_TIMEOUT_S, Ponte


class CanalFalso(Canal):
    def __init__(self, nome):
        super().__init__()
        self.nome = nome
        self.escrito = []
        self.aberto = True

    def iniciar(self, fila):
        self._fila = fila

    def parar(self):
        pass

    def escrever(self, linha):
        self.escrito.append(linha)
        return True

    def tx(self):
        """Quadros $TX que a ponte mandou por este canal."""
        return [quadro.abrir(l) for l in self.escrito if l.startswith(b"$TX,")]


class Ambiente:
    def __init__(self, n_canais=2):
        self.rel = Relogio()
        self.pub = []
        self.canais = [CanalFalso(f"c{i}") for i in range(n_canais)]
        self.ponte = Ponte(self.canais, lambda s, d, r: self.pub.append((s, d, r)),
                           relogio=self.rel)
        self.ponte.iniciar()

    def do_modem(self, canal, *campos):
        self.ponte.tratar_evento(("linha", self.canais[canal], quadro.montar(*campos).rstrip()))

    def hb(self, canal):
        self.do_modem(canal, "HB", 10, 0, 0, 0, 0, 0, 0)

    def enlace(self):
        return [d for s, d, _ in self.pub if s == "gateway/enlace"][-1]


ASSIN = Assinatura()   # chave de demonstração, a mesma que a Ponte usa por padrão


def do_ar(tx_hex):
    """Quadro que a ponte mandou ao modem -> pacote de sempre (confere a assinatura)."""
    return ASSIN.abrir(bytes.fromhex(tx_hex))


def status_hex(seq=0, motivo=p.MOT_MUDANCA_DI, dout=0):
    return ASSIN.fechar(p.montar_status(p.Status(0x1A2B, seq, motivo, 1, dout, [0, 0]))).hex().upper()


def test_alarme_sem_heartbeat_e_volta():
    a = Ambiente(1)
    a.ponte.passo()
    assert a.enlace()["ok"] is False
    a.hb(0)
    a.ponte.passo()
    assert a.enlace()["ok"] is True and a.enlace()["canal_ativo"] == "c0"
    a.rel.avancar(HB_TIMEOUT_S + 0.1)
    a.ponte.passo()
    assert a.enlace()["ok"] is False


def test_rx_gera_ack_pelo_canal_preferido_e_descarta_copia():
    a = Ambiente(2)
    a.hb(0)
    a.hb(1)
    a.do_modem(0, "RX", 0, -60, 7, status_hex(seq=3))
    a.do_modem(1, "RX", 0, -60, 7, status_hex(seq=3))     # mesma recepção, pelo Wi-Fi
    tel = [d for s, d, _ in a.pub if s.endswith("telemetry")]
    assert len(tel) == 1
    txs = a.canais[0].tx()
    assert len(txs) == 1 and a.canais[1].tx() == []        # um ACK só, pelo 1º canal
    assert do_ar(txs[0][2]) == p.montar_ack(0x1A2B, 3)


def test_failover_para_o_segundo_canal():
    a = Ambiente(2)
    a.hb(0)
    a.hb(1)
    a.rel.avancar(HB_TIMEOUT_S + 0.1)
    a.hb(1)                                  # só o canal 1 continua vivo (cabo solto)
    a.do_modem(1, "RX", 5, -60, 7, status_hex(seq=1))
    assert a.canais[0].tx() == [] and len(a.canais[1].tx()) == 1
    a.ponte.passo()
    assert a.enlace()["canal_ativo"] == "c1"


def test_comando_mqtt_vai_ao_radio():
    a = Ambiente(1)
    a.hb(0)
    a.ponte.tratar_evento(("mqtt", "node/1A2B/cmd", json.dumps({"do": [1, None], "id": 5}).encode(),
                           False))
    a.ponte.tratar_evento(("mqtt", "node/1A2B/cmd/do/2", b"true", False))
    txs = a.canais[0].tx()
    assert len(txs) == 2
    assert p.decodificar_comando(do_ar(txs[0][2]))[2:] == (0b01, 0b01)
    assert p.decodificar_comando(do_ar(txs[1][2]))[2:] == (0b11, 0b11)  # mesclado
    a.do_modem(0, "RX", 1, -60, 7, status_hex(seq=1, motivo=3, dout=0b11))
    acks = [d for s, d, _ in a.pub if s == "node/1A2B/cmd/ack"]
    assert [x["resultado"] for x in acks] == ["ok"] and acks[0]["id"] == 5


def test_comando_invalido_responde_no_ack():
    a = Ambiente(1)
    a.ponte.tratar_evento(("mqtt", "node/1A2B/cmd", b"liga tudo", False))
    assert a.pub[-1][0] == "node/1A2B/cmd/ack" and a.pub[-1][1]["resultado"] == "invalido"


def test_boot_zera_dedup_e_heartbeat_ao_modem():
    a = Ambiente(1)
    a.hb(0)
    a.do_modem(0, "RX", 0, -60, 7, status_hex(seq=1, motivo=0))
    a.do_modem(0, "BOOT", 1, "modem-1.0", "42", 3)
    a.do_modem(0, "RX", 0, -60, 7, status_hex(seq=2, motivo=0))   # n=0 de novo, é outro quadro
    assert len([s for s, _, _ in a.pub if s.endswith("telemetry")]) == 2
    a.ponte.passo()
    assert any(l.startswith(b"$HB,") for l in a.canais[0].escrito)


def test_status_retido_do_broker():
    a = Ambiente(1)
    a.ponte.tratar_evento(("mqtt", "node/00AA/status", b'{"online": true}', True))
    assert 0x00AA in a.ponte.rede.nos
