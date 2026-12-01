"""Simulador do modem LoRa com nós virtuais: testa o lora-ponte e o Node-RED sem placas.

Ele fala exatamente o enlace do modem real ($BOOT, $HB, $RX, $TXOK...) e cada nó virtual
segue as regras do firmware do nó: BOOT, heartbeat de 10 s ±1 s, mudança de DI repetida
até o ACK (1, 2, 4, 8, 10 s), resposta a comando de DO.

Por uma serial virtual (Linux / Raspberry Pi):

    python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 3
    LORA_CANAIS=serial:/tmp/lora-sim python -m lora_ponte

OTA: o nó virtual responde ao MSG_OTA e "reinicia" numa versão nova. Com ``--ota-url``
(ex.: http://127.0.0.1:8070) ele baixa de verdade do servidor do lora-ponte e confere o
SHA-256, como o nó real faz.

Por UDP (como o modem com Wi-Fi):

    LORA_CANAIS=udp:127.0.0.1:1700 python -m lora_ponte
    python -m lora_ponte.simulador --udp 127.0.0.1:1700 --nos 3
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import select
import socket
import threading
import time
import urllib.request
from typing import Callable, List, Optional

from . import protocolo as p
from . import quadro


def baixar_e_conferir(url_base: str, tamanho: int, sha256: bytes) -> int:
    """O que o nó real faz no download. Retorna o código de ErroOta."""
    try:
        with urllib.request.urlopen(f"{url_base}/fw/{sha256.hex()}.bin", timeout=15) as r:
            dados = r.read()
    except OSError:
        return 2                                            # OTA_ERRO_HTTP
    if len(dados) != tamanho:
        return 3                                            # OTA_ERRO_TAMANHO
    if hashlib.sha256(dados).digest() != sha256:
        return 6                                            # OTA_ERRO_SHA
    return 0


class NoVirtual:
    def __init__(self, node_id: int, enviar: Callable[[bytes], None], agora: float,
                 rnd: random.Random, periodo_di_s: float = 25.0,
                 ota_url: Optional[str] = None, ota_duracao_s: float = 3.0) -> None:
        self.id = node_id
        self._enviar = enviar
        self._rnd = rnd
        self.seq = 0
        self.di = rnd.randrange(16)
        self.dout = 0
        self.ai = [rnd.randrange(0, 10000), rnd.randrange(0, 10000)]
        self.periodo_di_s = periodo_di_s
        self.esperando_ack = False
        self.seq_ack_primeiro = 0
        self.espera_ack = 1.0
        self.prazo_ack = 0.0
        self.proximo_hb = agora + rnd.uniform(0, 3)       # atraso do BOOT
        self.proxima_di = agora + rnd.expovariate(1 / periodo_di_s)
        self.boot_pendente = True
        self.resposta_pendente = False
        # INFO e OTA
        self.fw = [1, 1, 0]
        self.ota_url = ota_url
        self.ota_duracao_s = ota_duracao_s
        self.seq_info = rnd.randrange(65536)
        self.info: Optional[tuple] = (p.INFO_BOOT, 0, b"\0" * 4)   # (evento, erro, sha4)
        self.info_seq = 0
        self.info_prazo = 0.0
        self.info_tentativas = 0
        self.ota_pedida: Optional[tuple] = None             # (tamanho, sha256)
        self.ota_fim: Optional[float] = None
        self.ota_resultado: Optional[int] = None
        self.ota_sha4 = b"\0" * 4

    def _status(self, motivo: int) -> None:
        st = p.Status(self.id, self.seq, motivo, self.di, self.dout, list(self.ai))
        self._enviar(p.montar_status(st))
        self.seq = (self.seq + 1) & 0xFFFF

    def _novo_info(self, evento: int, erro: int = 0, sha4: bytes = b"\0" * 4) -> None:
        self.info = (evento, erro, sha4[:4])
        self.info_seq = self.seq_info
        self.seq_info = (self.seq_info + 1) & 0xFFFF
        self.info_prazo = 0.0
        self.info_tentativas = 0

    def _enviar_info(self, agora: float) -> None:
        evento, erro, sha4 = self.info
        self._enviar(p.montar_info(self.id, self.info_seq, evento,
                                   ".".join(map(str, self.fw)), sha4, erro))
        self.info_tentativas += 1
        self.info_prazo = agora + min(2 ** self.info_tentativas, 10)
        if self.info_tentativas >= 6 and evento != p.INFO_OTA_NOVA:
            self.info = None

    def _passo_ota(self, agora: float) -> bool:
        if self.ota_pedida and self.ota_fim is None:        # aceitou: "liga o Wi-Fi"
            tamanho, sha = self.ota_pedida
            self.ota_sha4 = sha[:4]
            evento_aceita = p.montar_info(self.id, self.seq_info, p.INFO_OTA_ACEITA,
                                          ".".join(map(str, self.fw)), sha)
            self.seq_info = (self.seq_info + 1) & 0xFFFF
            self._enviar(evento_aceita)
            self.ota_fim = agora + self.ota_duracao_s
            if self.ota_url:
                def baixar():
                    self.ota_resultado = baixar_e_conferir(self.ota_url, tamanho, sha)
                threading.Thread(target=baixar, daemon=True).start()
            else:
                self.ota_resultado = 0
            return True
        if self.ota_fim is not None:                         # "baixando": rádio mudo
            if agora < self.ota_fim or self.ota_resultado is None:
                return True
            erro, self.ota_pedida, self.ota_fim = self.ota_resultado, None, None
            self.ota_resultado = None
            if erro:
                self._novo_info(p.INFO_OTA_ERRO, erro, self.ota_sha4)
                return False
            # "Reinicia" na imagem nova
            self.fw[2] += 1
            self.seq = 0
            self.esperando_ack = False
            self.boot_pendente = True
            self.proximo_hb = agora + self._rnd.uniform(0.5, 1.5)
            self.seq_info = self._rnd.randrange(65536)
            self._novo_info(p.INFO_OTA_NOVA, 0, self.ota_sha4)
            return True
        return False

    def passo(self, agora: float) -> None:
        if self._passo_ota(agora):
            return
        if self.boot_pendente:
            if agora < self.proximo_hb:
                return
            self.boot_pendente = False
            self._status(p.MOT_BOOT)
            self._prox_hb(agora)
            return
        if self.info and agora >= self.info_prazo:
            self._enviar_info(agora)
            return
        if self.resposta_pendente:
            self.resposta_pendente = False
            self._status(3)                                # resposta a comando
            self._prox_hb(agora)
            return
        if agora >= self.proxima_di:                       # alguém mexeu numa entrada
            self.proxima_di = agora + self._rnd.expovariate(1 / self.periodo_di_s)
            self.di ^= 1 << self._rnd.randrange(p.N_DI)
            self.esperando_ack = True
            self.seq_ack_primeiro = self.seq
            self.espera_ack = 1.0
            self._enviar_di(agora)
            return
        if self.esperando_ack and agora >= self.prazo_ack:  # ACK não veio: repete
            self.espera_ack = min(self.espera_ack * 2, 10.0)
            self._enviar_di(agora)
            return
        if agora >= self.proximo_hb:
            for i in range(p.N_AI):                         # AI passeia um pouco
                self.ai[i] = max(0, min(10000, self.ai[i] + self._rnd.randint(-80, 80)))
            self._status(0)
            self._prox_hb(agora)

    def _enviar_di(self, agora: float) -> None:
        self._status(p.MOT_MUDANCA_DI)
        self.prazo_ack = agora + self.espera_ack * (1 + self._rnd.random() / 4)
        self._prox_hb(agora)

    def _prox_hb(self, agora: float) -> None:
        self.proximo_hb = agora + self._rnd.uniform(9.0, 11.0)

    def recebeu(self, dados: bytes) -> None:
        tipo = p.tipo_de(dados)
        try:
            if tipo == p.MSG_ACK:
                node, seq = p.decodificar_ack(dados)
                ultimo = (self.seq - 1) & 0xFFFF
                if node == self.id and self.esperando_ack and \
                        (seq - self.seq_ack_primeiro) & 0xFFFF <= \
                        (ultimo - self.seq_ack_primeiro) & 0xFFFF:
                    self.esperando_ack = False
            elif tipo == p.MSG_ACK_INFO:
                node, seq = p.decodificar_ack(dados, p.MSG_ACK_INFO)
                if node == self.id and self.info and seq == self.info_seq:
                    self.info = None
            elif tipo == p.MSG_OTA:
                node, _, tamanho, sha = p.decodificar_ota(dados)
                if node == self.id and self.ota_fim is None and sha[:4] != self.ota_sha4:
                    self.ota_pedida = (tamanho, sha)
            elif tipo == p.MSG_COMANDO:
                node, _, mascara, valor = p.decodificar_comando(dados)
                if node == self.id:
                    mascara &= (1 << p.N_DO) - 1
                    self.dout = (self.dout & ~mascara) | (valor & mascara)
                    self.resposta_pendente = True
        except p.PacoteInvalido:
            pass


class ModemVirtual:
    """Faz o papel do Heltec do gateway: repassa os quadros dos nós virtuais ao Pi."""

    def __init__(self, escrever: Callable[[bytes], None], n_nos: int = 2,
                 perda: float = 0.0, semente: Optional[int] = None,
                 periodo_di_s: float = 25.0, relogio: Callable[[], float] = time.monotonic,
                 ota_url: Optional[str] = None, ota_duracao_s: float = 3.0):
        self._escrever = escrever
        self._relogio = relogio
        self._rnd = random.Random(semente)
        self.perda = perda
        self.n = 0
        self.inicio = relogio()
        self._ultimo_hb = -1e9
        self.rx_ok = self.tx_ok = 0
        self._buf = bytearray()
        agora = relogio()
        self.nos: List[NoVirtual] = [
            NoVirtual(0x1000 + 0x111 * (i + 1), self._do_no, agora, self._rnd, periodo_di_s,
                      ota_url, ota_duracao_s)
            for i in range(n_nos)]
        self._escrever(quadro.montar("BOOT", 1, "simulador", f"{p.NET_ID:02X}", 0))

    def _do_no(self, dados: bytes) -> None:
        if self._rnd.random() < self.perda:                  # pacote perdido no ar
            return
        rssi, snr = self._rnd.randint(-95, -50), self._rnd.randint(-3, 10)
        self._escrever(quadro.montar("RX", self.n, rssi, snr, dados.hex().upper()))
        self.n += 1
        self.rx_ok += 1

    def passo(self) -> None:
        agora = self._relogio()
        if agora - self._ultimo_hb >= 1.0:
            self._ultimo_hb = agora
            self._escrever(quadro.montar("HB", int(agora - self.inicio), self.rx_ok, 0,
                                         self.tx_ok, 0, 0, 0))
        for no in self.nos:
            no.passo(agora)

    def bytes_do_pi(self, dados: bytes) -> None:
        self._buf += dados
        while b"\n" in self._buf:
            i = self._buf.index(b"\n")
            linha = bytes(self._buf[:i])
            del self._buf[:i + 1]
            campos = quadro.abrir(linha)
            if not campos or campos[0] != "TX":
                continue
            ref, dados_tx = campos[1], bytes.fromhex(campos[2])
            self.tx_ok += 1
            self._escrever(quadro.montar("TXOK", ref))
            if self._rnd.random() >= self.perda:
                for no in self.nos:
                    no.recebeu(dados_tx)


def _rodar_pty(link: str, args) -> None:
    import tty

    mestre, escravo = os.openpty()
    tty.setraw(escravo)
    caminho = os.ttyname(escravo)
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(caminho, link)
    print(f"serial virtual: {link} -> {caminho}  (LORA_CANAIS=serial:{link})", flush=True)
    modem = ModemVirtual(lambda b: os.write(mestre, b), args.nos, args.perda, args.semente,
                         args.periodo_di, ota_url=args.ota_url)
    try:
        while True:
            r, _, _ = select.select([mestre], [], [], 0.05)
            if r:
                modem.bytes_do_pi(os.read(mestre, 4096))
            modem.passo()
    finally:
        os.remove(link)


def _rodar_udp(destino: str, args) -> None:
    host, _, porta = destino.rpartition(":")
    alvo = (host or "127.0.0.1", int(porta))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 0))
    print(f"enviando para udp {alvo[0]}:{alvo[1]}", flush=True)
    modem = ModemVirtual(lambda b: sock.sendto(b, alvo), args.nos, args.perda, args.semente,
                         args.periodo_di, ota_url=args.ota_url)
    while True:
        r, _, _ = select.select([sock], [], [], 0.05)
        if r:
            modem.bytes_do_pi(sock.recv(4096))
        modem.passo()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pty", metavar="LINK", help="cria uma serial virtual neste caminho")
    g.add_argument("--udp", metavar="IP:PORTA", help="manda para o lora-ponte por UDP")
    ap.add_argument("--nos", type=int, default=2, help="quantos nós virtuais (padrão 2)")
    ap.add_argument("--perda", type=float, default=0.0, help="fração de pacotes perdidos no ar")
    ap.add_argument("--periodo-di", type=float, default=25.0,
                    help="média de segundos entre mudanças de DI de cada nó")
    ap.add_argument("--semente", type=int, help="semente aleatória (repetível)")
    ap.add_argument("--ota-url", metavar="URL",
                    help="servidor de firmware do lora-ponte (ex.: http://127.0.0.1:8070); "
                         "sem ele, a OTA dos nós virtuais é só de faz de conta")
    args = ap.parse_args()
    try:
        if args.pty:
            _rodar_pty(args.pty, args)
        else:
            _rodar_udp(args.udp, args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
