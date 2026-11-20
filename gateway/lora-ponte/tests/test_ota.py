"""Atualização remota (OTA): pacotes, lógica da rede, pedido pelo MQTT, simulador e servidor."""

import hashlib
import json
import urllib.error
import urllib.request

import pytest
from conftest import Relogio

from lora_ponte import protocolo as p
from lora_ponte import quadro
from lora_ponte.assinatura import Assinatura
from lora_ponte.ota_servidor import criar_servidor, listar_versoes
from lora_ponte.ponte import Ponte
from lora_ponte.rede import OTA_INSTALAR_S, OTA_RESPOSTA_S, OTA_TENTATIVAS, Rede
from lora_ponte.simulador import ModemVirtual

ASSIN = Assinatura()

NODE = 0x1A2B


# ---------------------------------------------------------------------- pacotes
def test_pacotes_ota_e_info_ida_e_volta():
    d = p.montar_ota(NODE, 7, p.OTA_ATUALIZAR, "1.2.3", p.OTA_FLAG_FORCAR)
    assert len(d) == p.TAM_OTA == 14 and p.tipo_de(d) == p.MSG_OTA
    assert p.decodificar_ota(d) == (NODE, 7, p.OTA_ATUALIZAR, "1.2.3", p.OTA_FLAG_FORCAR)

    info = p.Info(NODE, 3, p.OTA_FALHOU, "1.0.0", -105)
    d = p.montar_info(info)
    assert len(d) == p.TAM_INFO == 15
    assert p.decodificar_info(d) == info

    ruim = bytearray(d)
    ruim[5] ^= 1
    with pytest.raises(p.PacoteInvalido):
        p.decodificar_info(bytes(ruim))


@pytest.mark.parametrize("texto", ["1.2", "1.2.3.4", "a.b.c", "1.2.256", "-1.0.0", ""])
def test_versao_invalida(texto):
    with pytest.raises(ValueError):
        p.versao_bytes(texto)


# ---------------------------------------------------------------------- rede
class Ambiente:
    def __init__(self):
        self.rel = Relogio()
        self.pub = []
        self.tx = []
        self.rede = Rede(lambda s, d, r: self.pub.append((s, d, r)), self.tx.append,
                         relogio=self.rel, sorteio=lambda: 0.0)

    def info(self, evento, fw="1.0.0", erro=0, seq=0):
        self.rede.quadro_recebido(p.montar_info(p.Info(NODE, seq, evento, fw, erro)), -60, 7)

    def estados(self):
        return [d for s, d, _ in self.pub if s == "node/1A2B/ota/estado"]

    def tx_ota(self):
        return [p.decodificar_ota(d) for d in self.tx if p.tipo_de(d) == p.MSG_OTA]


def test_ota_completa():
    a = Ambiente()
    a.rede.ota(NODE, "1.0.1", ota_id="x")
    assert a.tx_ota()[0][2:] == (p.OTA_ATUALIZAR, "1.0.1", 0)
    assert a.estados()[-1]["resultado"] == "pedido"

    a.info(p.OTA_INICIANDO)
    assert a.estados()[-1]["resultado"] == "baixando"
    a.rel.avancar(OTA_RESPOSTA_S * 5)
    a.rede.tick()
    assert len(a.tx_ota()) == 1                     # baixando: não repete o pedido

    a.info(p.OTA_NOVO_BOOT, fw="1.0.1")
    assert a.tx_ota()[-1][2:4] == (p.OTA_CONFIRMAR, "1.0.1")
    fim = a.estados()[-1]
    assert fim["resultado"] == "ok" and fim["id"] == "x" and fim["fw"] == "1.0.1"
    assert a.rede.otas == {}

    info = [d for s, d, r in a.pub if s == "node/1A2B/info"][-1]
    assert info["fw"] == "1.0.1" and info["evento"] == "ota_novo_boot"

    # A confirmação se perdeu: o nó repete o NOVO_BOOT e confirmamos de novo, sem novo "ok".
    n_estados = len(a.estados())
    a.info(p.OTA_NOVO_BOOT, fw="1.0.1", seq=1)
    assert a.tx_ota()[-1][2] == p.OTA_CONFIRMAR
    assert len(a.estados()) == n_estados


def test_ota_sem_resposta_repete_e_desiste():
    a = Ambiente()
    a.rede.ota(NODE, "1.0.1")
    for _ in range(OTA_TENTATIVAS):
        a.rel.avancar(OTA_RESPOSTA_S)
        a.rede.tick()
    assert len(a.tx_ota()) == OTA_TENTATIVAS
    assert a.estados()[-1]["resultado"] == "sem_resposta"


def test_ota_falhou_com_texto_do_erro():
    a = Ambiente()
    a.rede.ota(NODE, "1.0.1")
    a.info(p.OTA_INICIANDO)
    a.info(p.OTA_FALHOU, erro=2)
    fim = a.estados()[-1]
    assert fim["resultado"] == "falhou" and fim["erro"] == 2 and "Wi-Fi" in fim["erro_texto"]


def test_ota_ignorado_rollback_e_tempo_esgotado():
    a = Ambiente()
    a.rede.ota(NODE, "1.0.0")
    a.info(p.OTA_IGNORADO)
    assert a.estados()[-1]["resultado"] == "ignorado"

    a.rede.ota(NODE, "9.9.9")
    a.info(p.OTA_INICIANDO)
    a.info(p.OTA_ROLLBACK, fw="1.0.0")
    assert a.estados()[-1]["resultado"] == "rollback" and a.estados()[-1]["fw"] == "1.0.0"

    a.rede.ota(NODE, "1.0.2")
    a.info(p.OTA_INICIANDO)
    a.rel.avancar(OTA_INSTALAR_S)
    a.rede.tick()
    assert a.estados()[-1]["resultado"] == "tempo_esgotado"


def test_ota_invalida_e_ocupado():
    a = Ambiente()
    a.rede.ota(NODE, "1.0")
    assert a.estados()[-1]["resultado"] == "invalido" and a.tx == []
    a.rede.ota(NODE, "1.0.1")
    a.info(p.OTA_INICIANDO)
    a.rede.ota(NODE, "1.0.2")
    assert a.estados()[-1]["resultado"] == "ocupado"
    assert a.rede.otas[NODE].versao == "1.0.1"


def test_info_nao_mexe_na_contagem_do_status():
    a = Ambiente()
    a.rede.quadro_recebido(p.montar_status(p.Status(NODE, 5, 0, 0, 0, [1, 2])), -60, 7)
    a.info(p.INFO_PERIODICO, seq=40)
    a.rede.quadro_recebido(p.montar_status(p.Status(NODE, 6, 0, 0, 0, [1, 2])), -60, 7)
    tel = [d for s, d, _ in a.pub if s.endswith("/telemetry")]
    assert tel[-1]["perdidos"] == 0


# ---------------------------------------------------------------------- MQTT -> ponte
class CanalOk:
    nome = "c0"
    aberto = True

    def __init__(self):
        self.escrito = []

    def iniciar(self, fila):
        pass

    def parar(self):
        pass

    def escrever(self, linha):
        self.escrito.append(linha)
        return True


def _ponte():
    rel = Relogio()
    pub = []
    canal = CanalOk()
    ponte = Ponte([canal], lambda s, d, r: pub.append((s, d, r)), relogio=rel)
    ponte.tratar_evento(("linha", canal, quadro.montar("HB", 1, 0, 0, 0, 0, 0, 0).rstrip()))
    return ponte, canal, pub


def _tx_ota(canal):
    saida = []
    for linha in canal.escrito:
        campos = quadro.abrir(linha)
        if campos and campos[0] == "TX":
            dados = Assinatura().abrir(bytes.fromhex(campos[2]))
            if p.tipo_de(dados) == p.MSG_OTA:
                saida.append(p.decodificar_ota(dados))
    return saida


@pytest.mark.parametrize("payload,forcar", [
    (json.dumps({"versao": "1.0.1", "id": 9}).encode(), 0),
    (b"1.0.1", 0),
    (json.dumps({"versao": "1.0.1", "forcar": True}).encode(), p.OTA_FLAG_FORCAR),
])
def test_pedido_pelo_mqtt(payload, forcar):
    ponte, canal, _ = _ponte()
    ponte.tratar_evento(("mqtt", "node/1A2B/ota", payload, False))
    assert _tx_ota(canal) == [(NODE, 0, p.OTA_ATUALIZAR, "1.0.1", forcar)]


def test_pedido_retido_ou_invalido_nao_transmite():
    ponte, canal, pub = _ponte()
    ponte.tratar_evento(("mqtt", "node/1A2B/ota", b"1.0.1", True))
    ponte.tratar_evento(("mqtt", "node/1A2B/ota", b'{"forcar": true}', False))
    assert _tx_ota(canal) == []
    assert [d["resultado"] for s, d, _ in pub if s.endswith("/ota/estado")] == ["invalido"]


# ---------------------------------------------------------------------- simulador
def test_simulador_faz_a_ota_inteira():
    rel = Relogio()
    para_pi = []
    modem = ModemVirtual(para_pi.append, n_nos=1, semente=3, periodo_di_s=1e9, relogio=rel)
    pub = []
    rede = Rede(lambda s, d, r: pub.append((s, d)),
                lambda dados: modem.bytes_do_pi(
                    quadro.montar("TX", 1, ASSIN.fechar(dados).hex().upper())),
                relogio=rel, sorteio=lambda: 0.0)
    no = modem.nos[0]

    def rodar(segundos):
        for _ in range(int(segundos * 10)):
            rel.avancar(0.1)
            modem.passo()
            for linha in para_pi:
                campos = quadro.abrir(linha.rstrip())
                if campos and campos[0] == "RX":
                    rede.quadro_recebido(ASSIN.abrir(bytes.fromhex(campos[4])), int(campos[2]),
                                         int(campos[3]))
            para_pi.clear()
            rede.tick()

    rodar(4)                                         # BOOT + INFO_BOOT
    rede.ota(no.id, "2.0.0", ota_id=1)
    rodar(15)
    estados = [d["resultado"] for s, d in pub if s.endswith("/ota/estado")]
    assert estados[-1] == "ok", estados
    assert "baixando" in estados
    assert no.fw == "2.0.0" and not no.aguardando_confirmacao


# ---------------------------------------------------------------------- servidor HTTP
@pytest.fixture
def servidor(tmp_path):
    (tmp_path / "node-1.0.1.bin").write_bytes(b"\xe9" + b"x" * 5000)
    (tmp_path / "segredo.txt").write_text("não pode sair")
    srv = criar_servidor(str(tmp_path), 0, host="127.0.0.1")
    import threading
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", tmp_path
    srv.shutdown()
    srv.server_close()


def test_servidor_entrega_com_md5(servidor):
    base, pasta = servidor
    with urllib.request.urlopen(base + "/node-1.0.1.bin") as r:
        corpo = r.read()
        assert r.headers["x-MD5"] == hashlib.md5(corpo).hexdigest()
        assert int(r.headers["Content-Length"]) == len(corpo) == 5001
    with urllib.request.urlopen(base + "/") as r:
        assert json.load(r)["versoes"][0]["versao"] == "1.0.1"
    assert listar_versoes(str(pasta))[0]["bytes"] == 5001


@pytest.mark.parametrize("caminho", ["/node-9.9.9.bin", "/segredo.txt",
                                     "/../node-1.0.1.bin", "/%2e%2e/segredo.txt"])
def test_servidor_recusa(servidor, caminho):
    base, _ = servidor
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + caminho)
    assert e.value.code == 404


# ---------------------------------------------------------------------- OTA do modem do gateway
def _linhas(canal, tipo):
    return [quadro.abrir(l) for l in canal.escrito if l.startswith(b"$" + tipo.encode() + b",")]


def _do_modem(ponte, canal, *campos):
    ponte.tratar_evento(("linha", canal, quadro.montar(*campos).rstrip()))


def test_ota_do_modem_completa():
    ponte, canal, pub = _ponte()
    ponte.tratar_evento(("mqtt", "gateway/ota", b'{"versao": "1.2.0", "id": "g1"}', False))
    assert _linhas(canal, "OTA") == [["OTA", "1.2.0", "0"]]
    _do_modem(ponte, canal, "INFO", p.OTA_INICIANDO, "1.1.0", 0)
    _do_modem(ponte, canal, "BOOT", 1, "1.2.0", "42", 1)        # reiniciou na versão nova
    _do_modem(ponte, canal, "INFO", p.OTA_NOVO_BOOT, "1.2.0", 0)
    assert _linhas(canal, "OTAOK") == [["OTAOK", "1.2.0"]]
    estados = [d for s, d, r in pub if s == "gateway/ota/estado"]
    assert [e["resultado"] for e in estados] == ["pedido", "baixando", "ok"]
    assert estados[-1]["id"] == "g1" and ponte.modem["fw"] == "1.2.0"
    assert ponte.resumo_enlace()["modem"]["fw"] == "1.2.0"


def test_ota_do_modem_falha_e_sem_resposta():
    ponte, canal, pub = _ponte()
    ponte.tratar_evento(("mqtt", "gateway/ota", b"1.2.0", False))
    _do_modem(ponte, canal, "INFO", p.OTA_FALHOU, "1.1.0", 2)
    fim = [d for s, d, r in pub if s == "gateway/ota/estado"][-1]
    assert fim["resultado"] == "falhou" and "Wi-Fi" in fim["erro_texto"]

    ponte.tratar_evento(("mqtt", "gateway/ota", b"1.2.0", False))
    for _ in range(3):
        ponte._relogio.avancar(2.0)
        _do_modem(ponte, canal, "HB", 1, 0, 0, 0, 0, 0, 0)          # enlace continua vivo
        ponte.passo()
    assert len(_linhas(canal, "OTA")) == 4
    assert [d for s, d, r in pub if s == "gateway/ota/estado"][-1]["resultado"] == "sem_resposta"


def test_servidor_lista_node_e_gateway(tmp_path):
    (tmp_path / "gateway-1.1.0.bin").write_bytes(b"\xe9" * 10)
    (tmp_path / "node-1.0.0.bin").write_bytes(b"\xe9" * 10)
    assert [(v["alvo"], v["versao"]) for v in listar_versoes(str(tmp_path))] == \
        [("gateway", "1.1.0"), ("node", "1.0.0")]
