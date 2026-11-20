"""Simulador do modem LoRa com nós virtuais: testa o lora-ponte e o Node-RED sem placas.

Ele fala exatamente o enlace do modem real ($BOOT, $HB, $RX, $TXOK...) e cada nó virtual
segue as regras do firmware do nó: BOOT, heartbeat de 10 s ±1 s, mudança de DI repetida
até o ACK (1, 2, 4, 8, 10 s), resposta a comando de DO e atualização remota (OTA): responde
"iniciando", some por ~8 s como se estivesse baixando e volta com a versão nova, repetindo o
NOVO_BOOT até o gateway confirmar.

Por uma serial virtual (Linux / Raspberry Pi):

    python -m lora_ponte.simulador --pty /tmp/lora-sim --nos 3
    LORA_CANAIS=serial:/tmp/lora-sim python -m lora_ponte

Por UDP (como o modem com Wi-Fi):

    LORA_CANAIS=udp:127.0.0.1:1700 python -m lora_ponte
    python -m lora_ponte.simulador --udp 127.0.0.1:1700 --nos 3

Os nós virtuais assinam os quadros com a chave de demonstração (ou ``--chave``, a mesma do
LORA_CHAVE). ``--intruso`` acrescenta um rádio que se passa pelo nó 1111 com outra chave:
o lora-ponte tem que recusar tudo o que vier dele.
"""

from __future__ import annotations

import argparse
import os
import random
import select
import socket
import time
from typing import Callable, List, Optional

from . import protocolo as p
from . import quadro
from .assinatura import CHAVE_DEMO, Assinatura, AssinaturaInvalida, chave_do_texto


class NoVirtual:
    def __init__(self, node_id: int, enviar: Callable[[bytes], None], agora: float,
                 rnd: random.Random, periodo_di_s: float = 25.0) -> None:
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
        self.fw = "1.0.0"
        self.seq_info = 0
        self.info_pendente: Optional[int] = None
        self.ota_alvo: Optional[str] = None
        self.ota_volta = 0.0              # quando "termina o download e reinicia"
        self.aguardando_confirmacao = False
        self.proximo_novo_boot = 0.0

    def _status(self, motivo: int) -> None:
        st = p.Status(self.id, self.seq, motivo, self.di, self.dout, list(self.ai))
        self._enviar(p.montar_status(st))
        self.seq = (self.seq + 1) & 0xFFFF

    def _info(self, evento: int, erro: int = 0) -> None:
        self._enviar(p.montar_info(p.Info(self.id, self.seq_info, evento, self.fw, erro)))
        self.seq_info = (self.seq_info + 1) & 0xFFFF

    def passo(self, agora: float) -> None:
        if self.info_pendente is not None:
            evento, self.info_pendente = self.info_pendente, None
            self._info(evento)
            if evento == p.OTA_INICIANDO:
                self.ota_volta = agora + 8.0
            return
        if self.ota_alvo is not None:                      # "baixando": não fala nada
            if agora < self.ota_volta:
                return
            self.fw, self.ota_alvo = self.ota_alvo, None   # reiniciou na versão nova
            self.seq = self.seq_info = 0
            self.esperando_ack = False
            self.aguardando_confirmacao = True
            self.proximo_novo_boot = agora
            self._status(p.MOT_BOOT)
            self._prox_hb(agora)
            return
        if self.boot_pendente:
            if agora < self.proximo_hb:
                return
            self.boot_pendente = False
            self._status(p.MOT_BOOT)
            self.info_pendente = p.INFO_BOOT
            self._prox_hb(agora)
            return
        if self.aguardando_confirmacao and agora >= self.proximo_novo_boot:
            self._info(p.OTA_NOVO_BOOT)
            self.proximo_novo_boot = agora + 3.0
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
            elif tipo == p.MSG_OTA:
                node, _, acao, versao, flags = p.decodificar_ota(dados)
                if node != self.id:
                    return
                if acao == p.OTA_CONFIRMAR and versao == self.fw:
                    self.aguardando_confirmacao = False
                elif acao == p.OTA_ATUALIZAR and self.ota_alvo is None:
                    if versao == self.fw and not flags & p.OTA_FLAG_FORCAR:
                        self.info_pendente = p.OTA_IGNORADO
                    else:
                        self.ota_alvo = versao
                        self.ota_volta = float("inf")      # conta a partir do "iniciando"
                        self.info_pendente = p.OTA_INICIANDO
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
                 chave: bytes = CHAVE_DEMO, intruso: bool = False):
        self._escrever = escrever
        self._assinatura = Assinatura(chave)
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
            NoVirtual(0x1000 + 0x111 * (i + 1), self._do_no, agora, self._rnd, periodo_di_s)
            for i in range(n_nos)]
        # Intruso: mesmo id do 1º nó, mesmo protocolo, mas assina com uma chave que não é a da rede
        self._assinatura_intruso = Assinatura(bytes(16))
        self.intruso: Optional[NoVirtual] = (
            NoVirtual(0x1111, self._do_intruso, agora, self._rnd, 8.0) if intruso else None)
        self._escrever(quadro.montar("BOOT", 1, "simulador", f"{p.NET_ID:02X}", 0))

    def _do_no(self, dados: bytes, assinatura: Optional[Assinatura] = None) -> None:
        if self._rnd.random() < self.perda:                  # pacote perdido no ar
            return
        dados = (assinatura or self._assinatura).fechar(dados)
        rssi, snr = self._rnd.randint(-95, -50), self._rnd.randint(-3, 10)
        self._escrever(quadro.montar("RX", self.n, rssi, snr, dados.hex().upper()))
        self.n += 1
        self.rx_ok += 1

    def _do_intruso(self, dados: bytes) -> None:
        self._do_no(dados, self._assinatura_intruso)

    def passo(self) -> None:
        agora = self._relogio()
        if agora - self._ultimo_hb >= 1.0:
            self._ultimo_hb = agora
            self._escrever(quadro.montar("HB", int(agora - self.inicio), self.rx_ok, 0,
                                         self.tx_ok, 0, 0, 0))
        for no in self.nos:
            no.passo(agora)
        if self.intruso:
            self.intruso.passo(agora)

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
            try:
                dados_tx = self._assinatura.abrir(dados_tx)   # o nó real também recusa
            except AssinaturaInvalida:
                continue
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
                         args.periodo_di, chave=args.chave, intruso=args.intruso)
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
                         args.periodo_di, chave=args.chave, intruso=args.intruso)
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
    ap.add_argument("--chave", type=chave_do_texto, default=CHAVE_DEMO,
                    help="chave da assinatura (32 dígitos hex, a mesma do LORA_CHAVE)")
    ap.add_argument("--intruso", action="store_true",
                    help="acrescenta um rádio sem a chave que se passa pelo nó 1111")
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
