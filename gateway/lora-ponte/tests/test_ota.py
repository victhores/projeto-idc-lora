"""OTA: pacotes, pasta de firmwares, servidor HTTP, rede (rede.py) e ponte (MQTT)."""

import hashlib
import json
import os
import select
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest
from conftest import Relogio

from lora_ponte import protocolo as p
from lora_ponte.ota import ErroFirmware, RepositorioFirmware, ServidorFirmware
from lora_ponte.rede import OTA_PRAZO_S, OTA_TENTATIVAS, Rede

NO = 0x1A2B


def imagem_falsa(tamanho=4096, chip=9, semente=0):
    """Bytes com o cabeçalho de app do ESP32-S3 (0xE9 ... chip_id nos bytes 12-13)."""
    corpo = bytearray(hashlib.sha256(bytes([semente])).digest() * (tamanho // 32 + 1))[:tamanho]
    corpo[0] = 0xE9
    corpo[12], corpo[13] = chip & 0xFF, chip >> 8
    return bytes(corpo)


@pytest.fixture
def pasta(tmp_path):
    (tmp_path / "no-1.2.0.bin").write_bytes(imagem_falsa())
    (tmp_path / "esp32-classico.bin").write_bytes(imagem_falsa(chip=0))
    (tmp_path / "firmware.elf.bin").write_bytes(b"\x7fELF" + bytes(4000))
    (tmp_path / "leiame.txt").write_text("não é firmware")
    return tmp_path


# ---------------------------------------------------------------- pacotes
def test_pacotes_ida_e_volta():
    sha = hashlib.sha256(b"x").digest()
    o = p.montar_ota(NO, 5, 300000, sha)
    assert len(o) == p.TAM_OTA == 45
    assert p.decodificar_ota(o) == (NO, 5, 300000, sha)

    i = p.decodificar_info(p.montar_info(NO, 9, p.INFO_OTA_NOVA, "1.2.0", sha))
    assert (i.node, i.seq, i.nome_evento, i.fw, i.sha) == (NO, 9, "ota_nova", "1.2.0", sha[:4])
    assert p.TAM_INFO == 18
    assert p.decodificar_ack(p.montar_ack(NO, 9, p.MSG_ACK_INFO), p.MSG_ACK_INFO) == (NO, 9)
    with pytest.raises(p.PacoteInvalido):
        p.decodificar_ack(p.montar_ack(NO, 9, p.MSG_ACK_INFO))   # não é ACK de STATUS


# ---------------------------------------------------------------- pasta e servidor
def test_repositorio_confere_os_arquivos(pasta):
    repo = RepositorioFirmware(str(pasta))
    assert [f["arquivo"] for f in repo.listar()] == \
        ["esp32-classico.bin", "firmware.elf.bin", "no-1.2.0.bin"]
    img = repo.preparar("no-1.2.0.bin")
    assert img.tamanho == 4096 and img.sha256 == hashlib.sha256(imagem_falsa()).digest()
    for ruim in ("../etc/passwd", "/etc/passwd.bin", "leiame.txt", "nao-existe.bin",
                 "esp32-classico.bin", "firmware.elf.bin", None, 3):
        with pytest.raises(ErroFirmware):
            repo.preparar(ruim)


def test_servidor_so_entrega_imagem_liberada(pasta):
    repo = RepositorioFirmware(str(pasta))
    srv = ServidorFirmware(repo, host="127.0.0.1", porta=0)
    srv.iniciar()
    try:
        img = repo.preparar("no-1.2.0.bin")
        url = f"http://127.0.0.1:{srv.porta}/fw/{img.sha_hex}.bin"
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url, timeout=5)          # ainda não liberada
        assert e.value.code == 404
        repo.liberar(img)
        with urllib.request.urlopen(url, timeout=5) as r:
            assert r.read() == imagem_falsa()
        for caminho in ("/no-1.2.0.bin", "/fw/../no-1.2.0.bin", "/fw/leiame.txt"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(f"http://127.0.0.1:{srv.porta}{caminho}", timeout=5)
        # Arquivo trocado depois de liberado: não é servido (o SHA-256 já foi para o nó).
        (pasta / "no-1.2.0.bin").write_bytes(imagem_falsa(semente=1))
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(url, timeout=5)
        assert e.value.code == 409
    finally:
        srv.parar()


# ---------------------------------------------------------------- rede
class Ambiente:
    def __init__(self):
        self.rel = Relogio()
        self.pub = []
        self.tx = []
        self.rede = Rede(lambda s, d, r: self.pub.append((s, d, r)), self.tx.append,
                         relogio=self.rel, sorteio=lambda: 0.0)
        self.sha = hashlib.sha256(b"imagem").digest()

    def info(self, evento, seq=100, fw="1.1.0", sha=None, erro=0):
        self.rede.quadro_recebido(
            p.montar_info(NO, seq, evento, fw, self.sha if sha is None else sha, erro), -60, 7)

    def estados(self):
        return [d["estado"] for s, d, _ in self.pub if s == f"node/{NO:04X}/ota/estado"]

    def otas_tx(self):
        return [t for t in self.tx if p.tipo_de(t) == p.MSG_OTA]


def test_info_publica_versao_e_e_confirmado():
    a = Ambiente()
    a.info(p.INFO_BOOT, seq=7, sha=bytes(4))
    a.info(p.INFO_BOOT, seq=7, sha=bytes(4))                # repetição: ACK de novo, sem publicar
    assert a.tx == [p.montar_ack(NO, 7, p.MSG_ACK_INFO)] * 2
    infos = [d for s, d, _ in a.pub if s == f"node/{NO:04X}/info"]
    assert len(infos) == 1 and infos[0]["fw"] == "1.1.0" and infos[0]["evento"] == "boot"
    assert infos[0]["ota_sha"] is None
    assert a.rede.nos[NO].fw == "1.1.0"


def test_versao_no_status_v12():
    """Requisito V12: depois da OTA, a versão nova aparece no status retido do nó."""
    a = Ambiente()
    a.rede.quadro_recebido(p.montar_status(p.Status(NO, 0, p.MOT_BOOT, 0, 0, [0, 0])), -60, 7)
    a.info(p.INFO_BOOT, seq=1, sha=bytes(4), fw="1.1.0")
    a.info(p.INFO_BOOT, seq=2, sha=bytes(4), fw="1.1.0")      # mesma versão: não republica
    a.info(p.INFO_OTA_NOVA, seq=3, fw="1.1.1")
    status = [(d, r) for s, d, r in a.pub if s == f"node/{NO:04X}/status"]
    assert [d.get("fw") for d, _ in status] == [None, "1.1.0", "1.1.1"]
    assert all(r for _, r in status) and all(d["online"] for d, _ in status)


def test_ota_completa():
    a = Ambiente()
    a.rede.ota(NO, a.sha, 300000, "no-1.2.0.bin", ota_id="x1")
    assert p.decodificar_ota(a.otas_tx()[0])[2:] == (300000, a.sha)
    a.info(p.INFO_OTA_ACEITA, seq=1)
    a.rel.avancar(30)
    a.rede.tick()
    assert len(a.otas_tx()) == 1                            # aceitou: para de repetir
    a.info(p.INFO_OTA_NOVA, seq=500, fw="1.2.0")
    assert a.estados() == ["enviando", "baixando", "concluida"]
    fim = [d for s, d, _ in a.pub if s.endswith("/ota/estado")][-1]
    assert fim["id"] == "x1" and fim["fw"] == "1.2.0" and fim["sha256"] == a.sha.hex()
    assert not a.rede.otas


def test_ota_aceita_perdida_ainda_conclui():
    a = Ambiente()
    a.rede.ota(NO, a.sha, 1000, "no.bin")
    for _ in range(20):
        a.rel.avancar(OTA_PRAZO_S / 40)
        a.rede.tick()
    assert len(a.otas_tx()) == OTA_TENTATIVAS               # parou de repetir, mas espera
    a.info(p.INFO_OTA_NOVA, fw="1.2.0")
    assert a.estados()[-1] == "concluida"


def test_ota_erro_do_no_e_info_de_outra_ota():
    a = Ambiente()
    a.rede.ota(NO, a.sha, 1000, "no.bin")
    a.info(p.INFO_OTA_ERRO, seq=1, sha=hashlib.sha256(b"outra").digest(), erro=6)
    assert a.estados() == ["enviando"]                      # não é desta OTA
    a.info(p.INFO_OTA_ERRO, seq=2, erro=6)
    fim = [d for s, d, _ in a.pub if s.endswith("/ota/estado")][-1]
    assert fim["estado"] == "erro" and fim["erro"] == "sha256"


def test_ota_sem_resposta_e_voltou():
    a = Ambiente()
    a.rede.ota(NO, a.sha, 1000, "no.bin")
    a.rel.avancar(OTA_PRAZO_S + 1)
    a.rede.tick()
    assert a.estados()[-1] == "sem_resposta"

    a.rede.ota(NO, a.sha, 1000, "no.bin")
    a.info(p.INFO_OTA_ACEITA, seq=1)
    a.info(p.INFO_OTA_VOLTOU, seq=2)
    assert a.estados()[-1] == "voltou"


def test_ota_nao_empilha_durante_download():
    a = Ambiente()
    a.rede.ota(NO, a.sha, 1000, "no.bin")
    a.info(p.INFO_OTA_ACEITA, seq=1)
    a.rede.ota(NO, hashlib.sha256(b"b").digest(), 1000, "b.bin", ota_id=2)
    assert a.estados()[-1] == "recusada" and len(a.otas_tx()) == 1


# ---------------------------------------------------------------- ponte (MQTT)
def test_pedido_mqtt_libera_e_recusa(pasta):
    from test_ponte import Ambiente as AmbPonte

    a = AmbPonte(1)
    repo = RepositorioFirmware(str(pasta))
    a.ponte.firmwares = repo
    a.hb(0)
    a.ponte.tratar_evento(("mqtt", f"node/{NO:04X}/ota",
                           json.dumps({"arquivo": "no-1.2.0.bin", "id": 3}).encode(), False))
    img = repo.preparar("no-1.2.0.bin")
    assert repo.liberada(img.sha_hex) == img
    tx = [bytes.fromhex(c[2]) for c in a.canais[0].tx()]
    assert p.decodificar_ota(tx[-1]) == (NO, 0, img.tamanho, img.sha256)

    a.ponte.tratar_evento(("mqtt", f"node/{NO:04X}/ota", b"leiame.txt", False))
    recusa = [d for s, d, _ in a.pub if s.endswith("/ota/estado")][-1]
    assert recusa["estado"] == "recusada" and "nome" in recusa["erro"]
    lista = [d for s, d, _ in a.pub if s == "gateway/ota/firmwares"][-1]
    assert "no-1.2.0.bin" in [f["arquivo"] for f in lista["arquivos"]]


# ---------------------------------------------------------------- envio pelo painel
def test_salvar_grava_e_confere(pasta):
    repo = RepositorioFirmware(str(pasta))
    nova = imagem_falsa(semente=7)
    img = repo.salvar("no-1.3.0.bin", nova)
    assert (pasta / "no-1.3.0.bin").read_bytes() == nova
    assert img.sha256 == hashlib.sha256(nova).digest()
    assert repo.preparar("no-1.3.0.bin") == img
    assert not list(pasta.glob("*.parcial"))
    assert repo.salvar("no-1.3.0.bin", nova) == img          # mandar de novo não é erro


@pytest.mark.parametrize("nome, dados, trecho", [
    ("../fora.bin", imagem_falsa(), "nome"),
    ("no-1.3.0.elf", imagem_falsa(), "nome"),
    ("no-1.3.0.bin", imagem_falsa(chip=0), "outro chip"),
    ("no-1.3.0.bin", b"\x7fELF" + bytes(4000), "não é uma imagem"),
    ("no-1.3.0.bin", imagem_falsa(tamanho=100), "tamanho"),
    ("no-1.2.0.bin", imagem_falsa(semente=9), "já existe"),  # mesmo nome, outro conteúdo
])
def test_salvar_recusa(pasta, nome, dados, trecho):
    repo = RepositorioFirmware(str(pasta))
    antes = sorted(p.name for p in pasta.iterdir())
    with pytest.raises(ErroFirmware, match=trecho):
        repo.salvar(nome, dados)
    assert sorted(p.name for p in pasta.iterdir()) == antes  # nada gravado


def test_envio_mqtt_grava_publica_resultado_e_lista(pasta):
    from test_ponte import Ambiente as AmbPonte

    a = AmbPonte(1)
    a.ponte.firmwares = RepositorioFirmware(str(pasta))
    nova = imagem_falsa(semente=5)
    a.ponte.tratar_evento(("mqtt", "gateway/ota/enviar/no-1.3.0.bin", nova, False))
    res = [d for s, d, r in a.pub if s == "gateway/ota/recebido"][-1]
    assert res["ok"] is True and res["arquivo"] == "no-1.3.0.bin"
    assert res["sha256"] == hashlib.sha256(nova).hexdigest()
    lista = [d for s, d, _ in a.pub if s == "gateway/ota/firmwares"][-1]
    assert "no-1.3.0.bin" in [f["arquivo"] for f in lista["arquivos"]]

    # o arquivo recebido já pode ser pedido para um nó
    a.ponte.tratar_evento(("mqtt", f"node/{NO:04X}/ota", b"no-1.3.0.bin", False))
    estados = [d for s, d, _ in a.pub if s.endswith("/ota/estado")]
    assert not estados or estados[-1]["estado"] != "recusada"


def test_envio_mqtt_recusado_e_retido_ignorado(pasta):
    from test_ponte import Ambiente as AmbPonte

    a = AmbPonte(1)
    a.ponte.firmwares = RepositorioFirmware(str(pasta))
    a.ponte.tratar_evento(("mqtt", "gateway/ota/enviar/leiame.bin", b"nada", False))
    res = [d for s, d, _ in a.pub if s == "gateway/ota/recebido"][-1]
    assert res["ok"] is False and res["erro"]
    assert not (pasta / "leiame.bin").exists()

    n = len(a.pub)
    a.ponte.tratar_evento(("mqtt", "gateway/ota/enviar/no-1.4.0.bin", imagem_falsa(), True))
    assert len(a.pub) == n and not (pasta / "no-1.4.0.bin").exists()

    # o resultado publicado pela ponte não volta como envio (tópico fora de enviar/+)
    a.ponte.tratar_evento(("mqtt", "gateway/ota/recebido", b"{}", False))
    assert len(a.pub) == n


# ---------------------------------------------------------------- gerenciamento pelo painel
def test_apagar_tira_da_pasta_e_para_de_servir(pasta):
    repo = RepositorioFirmware(str(pasta))
    img = repo.preparar("no-1.2.0.bin")
    repo.liberar(img)
    repo.apagar("no-1.2.0.bin")
    assert not (pasta / "no-1.2.0.bin").exists()
    assert repo.liberada(img.sha_hex) is None
    assert "no-1.2.0.bin" not in [f["arquivo"] for f in repo.listar()]


@pytest.mark.parametrize("nome, trecho", [
    ("../fora.bin", "inválido"),
    ("leiame.txt", "inválido"),
    ("no-9.9.9.bin", "não existe"),
])
def test_apagar_recusa(pasta, nome, trecho):
    repo = RepositorioFirmware(str(pasta))
    antes = sorted(p.name for p in pasta.iterdir())
    with pytest.raises(ErroFirmware, match=trecho):
        repo.apagar(nome)
    assert sorted(p.name for p in pasta.iterdir()) == antes


def test_apagar_mqtt_publica_resultado_e_lista(pasta):
    from test_ponte import Ambiente as AmbPonte

    a = AmbPonte(1)
    a.ponte.firmwares = RepositorioFirmware(str(pasta))
    a.ponte.tratar_evento(("mqtt", "gateway/ota/apagar/no-1.2.0.bin", b"", False))
    res = [d for s, d, _ in a.pub if s == "gateway/ota/apagado"][-1]
    assert res == {"arquivo": "no-1.2.0.bin", "ok": True, "ts": res["ts"]}
    lista = [d for s, d, _ in a.pub if s == "gateway/ota/firmwares"][-1]
    assert "no-1.2.0.bin" not in [f["arquivo"] for f in lista["arquivos"]]
    assert not (pasta / "no-1.2.0.bin").exists()

    # retido não apaga, e o resultado (fora de apagar/+) não volta como pedido
    (pasta / "no-1.4.0.bin").write_bytes(imagem_falsa())
    n = len(a.pub)
    a.ponte.tratar_evento(("mqtt", "gateway/ota/apagar/no-1.4.0.bin", b"", True))
    a.ponte.tratar_evento(("mqtt", "gateway/ota/apagado", b"{}", False))
    assert len(a.pub) == n and (pasta / "no-1.4.0.bin").exists()


def test_apagar_recusa_arquivo_em_ota(pasta):
    from test_ponte import Ambiente as AmbPonte

    a = AmbPonte(1)
    a.ponte.firmwares = RepositorioFirmware(str(pasta))
    a.hb(0)
    a.ponte.tratar_evento(("mqtt", f"node/{NO:04X}/ota", b"no-1.2.0.bin", False))
    a.ponte.tratar_evento(("mqtt", "gateway/ota/apagar/no-1.2.0.bin", b"", False))
    res = [d for s, d, _ in a.pub if s == "gateway/ota/apagado"][-1]
    assert res["ok"] is False and "andamento" in res["erro"]
    assert (pasta / "no-1.2.0.bin").exists()


# ---------------------------------------------------------------- ponta a ponta
@pytest.mark.skipif(sys.platform == "win32", reason="precisa de pty")
def test_ota_simulador_baixa_do_servidor(pasta):
    """Simulador (nó virtual baixando por HTTP de verdade) <-> serial <-> ponte."""
    pytest.importorskip("serial")
    import tty

    from lora_ponte.canais import CanalSerial
    from lora_ponte.ponte import Ponte
    from lora_ponte.simulador import ModemVirtual

    repo = RepositorioFirmware(str(pasta))
    srv = ServidorFirmware(repo, host="127.0.0.1", porta=0)
    srv.iniciar()
    mestre, escravo = os.openpty()
    tty.setraw(escravo)
    modem = ModemVirtual(lambda b: os.write(mestre, b), n_nos=1, semente=2,
                         periodo_di_s=1e9, ota_url=f"http://127.0.0.1:{srv.porta}",
                         ota_duracao_s=0.5)
    parar = threading.Event()

    def rodar_modem():
        while not parar.is_set():
            r, _, _ = select.select([mestre], [], [], 0.02)
            if r:
                modem.bytes_do_pi(os.read(mestre, 4096))
            modem.passo()

    publicados = []
    ponte = Ponte([CanalSerial(os.ttyname(escravo))], lambda s, d, r: publicados.append((s, d)),
                  firmwares=repo)
    threads = [threading.Thread(target=rodar_modem, daemon=True),
               threading.Thread(target=ponte.rodar, args=(parar,), daemon=True)]
    for t in threads:
        t.start()
    try:
        no = modem.nos[0]
        topico = f"node/{no.id:04X}"

        def esperar(cond, s):
            prazo = time.monotonic() + s
            while time.monotonic() < prazo and not cond():
                time.sleep(0.05)
            return cond()

        assert esperar(lambda: any(s == topico + "/info" for s, _ in publicados), 8)
        ponte.fila.put(("mqtt", topico + "/ota", b'{"arquivo": "no-1.2.0.bin", "id": "e2e"}',
                        False))
        assert esperar(lambda: any(s == topico + "/ota/estado" and d["estado"] == "concluida"
                                   for s, d in publicados), 15), publicados
        estados = [d["estado"] for s, d in publicados if s == topico + "/ota/estado"]
        assert estados == ["enviando", "baixando", "concluida"]
        info = [d for s, d in publicados if s == topico + "/info"][-1]
        assert info["fw"] == "1.1.1" and info["evento"] == "ota_nova"
    finally:
        parar.set()
        for t in threads:
            t.join(3)
        srv.parar()
        os.close(mestre)
        os.close(escravo)
