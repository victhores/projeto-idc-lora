"""Canais físicos até o modem: serial (UART dos pinos ou USB) e UDP (Wi-Fi).

Cada canal roda numa thread própria, só lê bytes, separa as linhas e as coloca na fila do
serviço. Toda a lógica fica na thread principal (ponte.py), então não há estado
compartilhado entre threads além da fila.

Eventos colocados na fila:
    ("linha", canal, bytes)     uma linha recebida (ainda sem conferir o CRC)
    ("canal", canal, bool)      o canal abriu (True) ou caiu (False)
"""

from __future__ import annotations

import logging
import queue
import socket
import threading
from typing import Optional, Tuple

from .quadro import MAX_LINHA

log = logging.getLogger(__name__)


class Canal:
    nome = "?"

    def __init__(self) -> None:
        self.aberto = False
        self._fila: Optional[queue.Queue] = None
        self._parar = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._buf = bytearray()

    def iniciar(self, fila: queue.Queue) -> None:
        self._fila = fila
        self._thread = threading.Thread(target=self._rodar, name=self.nome, daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=2)

    def escrever(self, linha: bytes) -> bool:
        raise NotImplementedError

    # -- usado pelas subclasses
    def _mudou(self, aberto: bool) -> None:
        if aberto != self.aberto:
            self.aberto = aberto
            self._fila.put(("canal", self, aberto))

    def _bytes_recebidos(self, dados: bytes) -> None:
        self._buf += dados
        while True:
            i = self._buf.find(b"\n")
            if i < 0:
                break
            linha = bytes(self._buf[:i])
            del self._buf[:i + 1]
            if linha:
                self._fila.put(("linha", self, linha))
        if len(self._buf) > MAX_LINHA:      # lixo sem '\n' (mau contato, baud errado)
            self._buf.clear()

    def _rodar(self) -> None:
        raise NotImplementedError

    def __repr__(self) -> str:
        return self.nome


class CanalSerial(Canal):
    """UART do Pi (/dev/serial0, GPIO14/15) ou USB do Heltec (/dev/ttyUSB0)."""

    def __init__(self, porta: str, baud: int = 115200) -> None:
        super().__init__()
        self.porta = porta
        self.baud = baud
        self.nome = f"serial:{porta}"
        self._ser = None
        self._lock = threading.Lock()

    def _abrir(self):
        import serial  # pyserial

        ser = serial.Serial()
        ser.port = self.porta
        ser.baudrate = self.baud
        ser.timeout = 0.2
        ser.write_timeout = 0.5
        # Na USB, DTR/RTS ligam no EN/GPIO0 do ESP32 (é o que reinicia a placa ao gravar).
        # Deixando os dois desligados, abrir a porta não segura o modem em reset.
        ser.dtr = False
        ser.rts = False
        ser.open()
        return ser

    def _rodar(self) -> None:
        espera = 1.0
        while not self._parar.is_set():
            try:
                ser = self._abrir()
            except Exception as e:  # porta não existe, sem permissão, cabo solto...
                log.debug("%s: não abriu (%s)", self.nome, e)
                self._parar.wait(espera)
                espera = min(espera * 2, 5.0)
                continue
            log.info("%s aberto", self.nome)
            with self._lock:
                self._ser = ser
            self._buf.clear()
            self._mudou(True)
            espera = 1.0
            try:
                while not self._parar.is_set():
                    dados = ser.read(ser.in_waiting or 1)
                    if dados:
                        self._bytes_recebidos(dados)
            except Exception as e:  # USB arrancada, erro de E/S
                log.warning("%s caiu: %s", self.nome, e)
            with self._lock:
                self._ser = None
            try:
                ser.close()
            except Exception:
                pass
            self._mudou(False)
            self._parar.wait(espera)

    def escrever(self, linha: bytes) -> bool:
        with self._lock:
            if self._ser is None:
                return False
            try:
                self._ser.write(linha)
                return True
            except Exception as e:
                log.warning("%s: falha ao escrever (%s)", self.nome, e)
                return False


class CanalUdp(Canal):
    """Modem com Wi-Fi (ambiente gateway_wifi). O modem manda para o IP do Pi; o Pi responde
    para o endereço de onde veio o último datagrama."""

    def __init__(self, host: str = "0.0.0.0", porta: int = 1700) -> None:
        super().__init__()
        self.host = host
        self.porta = porta
        self.nome = f"udp:{host}:{porta}"
        self._sock: Optional[socket.socket] = None
        self._modem: Optional[Tuple[str, int]] = None

    def _rodar(self) -> None:
        while not self._parar.is_set():
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((self.host, self.porta))
                sock.settimeout(0.5)
            except OSError as e:
                log.error("%s: não abriu (%s)", self.nome, e)
                self._parar.wait(5)
                continue
            self._sock = sock
            log.info("%s escutando", self.nome)
            # Um socket UDP está sempre "aberto"; quem diz se há modem do outro lado é o
            # heartbeat ($HB), avaliado na ponte.
            self._mudou(True)
            while not self._parar.is_set():
                try:
                    dados, origem = sock.recvfrom(2048)
                except socket.timeout:
                    continue
                except OSError as e:
                    log.warning("%s: %s", self.nome, e)
                    break
                self._modem = origem
                self._bytes_recebidos(dados if dados.endswith(b"\n") else dados + b"\n")
            self._sock = None
            sock.close()
            self._mudou(False)

    def escrever(self, linha: bytes) -> bool:
        if self._sock is None or self._modem is None:
            return False
        try:
            self._sock.sendto(linha, self._modem)
            return True
        except OSError as e:
            log.warning("%s: falha ao enviar (%s)", self.nome, e)
            return False


def criar_canal(texto: str, baud: int = 115200) -> Canal:
    """'serial:/dev/serial0'  |  'serial:/dev/ttyUSB0'  |  'udp:0.0.0.0:1700'"""
    tipo, _, resto = texto.strip().partition(":")
    if tipo == "serial" and resto:
        return CanalSerial(resto, baud)
    if tipo == "udp":
        host, _, porta = resto.rpartition(":")
        return CanalUdp(host or "0.0.0.0", int(porta or 1700))
    raise ValueError(f"canal inválido: {texto!r} (use serial:<porta> ou udp:<ip>:<porta>)")

